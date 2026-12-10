from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload, defer
from sqlalchemy import text
from ..database import get_db
from .. import models, schemas
from ..utils import niconico_thumbs, get_artists_for_songs
from vocarank.view_history import build_history
from typing import List, Optional

router = APIRouter(
    prefix="/songs",
    tags=["songs"],
)

@router.get("/search", response_model=List[schemas.SongRanking])
def search_songs(
    query: Optional[str] = Query(None, description="Search keyword for song title"),
    limit: int = 20,
    song_type: Optional[str] = Query(None, description="Filter by song type (e.g. Original)"),
    vocaloid_only: bool = Query(True, description="Filter for SynthV/Vocaloid songs only"),
    sort_by: str = Query('total_views', enum=['total_views', 'publish_date'], description="Sort by metric"),
    vocalist_ids: Optional[str] = Query(None, description="Comma-separated vocalist artist IDs to require"),
    vocalist_exclusive: bool = Query(False, description="If true, songs must have ONLY the specified vocalists (no other synth vocalists)"),
    publish_date_start: Optional[str] = Query(None, description="Start publish date (YYYY-MM-DD)"),
    publish_date_end: Optional[str] = Query(None, description="End publish date (YYYY-MM-DD)"),
    db: Session = Depends(get_db)
):
    """
    Search songs by name (English, Japanese, or Romaji).
    Returns rich metadata similar to rankings.
    Supports advanced filters: vocalist filtering (inclusive or exclusive), date range, song type.
    """
    
    from ..utils import SYNTH_TYPES

    from sqlalchemy import bindparam

    # Base Query
    sql_query = """
        SELECT 
            s.id,
            s.name_english, s.name_japanese, s.name_romaji,
            (s.youtube_views + s.niconico_views) as total_views,
            s.youtube_views,
            s.niconico_views,
            s.primary_youtube_id,
            s.primary_niconico_id,
            s.song_type,
            s.publish_date
        FROM songs s
        WHERE 1=1
    """
    
    params: dict = {"limit": limit}

    if query:
        sql_query += """ AND (
            s.name_english ILIKE :keyword OR 
            s.name_japanese ILIKE :keyword OR 
            s.name_romaji ILIKE :keyword
        )"""
        params["keyword"] = f"%{query}%"

        # If query is purely numeric, also match by song ID
        try:
            song_id_val = int(query)
            sql_query = sql_query.replace(
                "AND (",
                "AND (s.id = :song_id OR "
            )
            params["song_id"] = song_id_val
        except ValueError:
            pass
    
    if song_type:
        sql_query += " AND s.song_type = :song_type"
        params["song_type"] = song_type

    if vocaloid_only:
        sql_query += """ AND EXISTS (
            SELECT 1 FROM song_artists sa 
            JOIN artists a ON sa.artist_id = a.id 
            WHERE sa.song_id = s.id AND a.artist_type IN :synth_types
        )"""
        params["synth_types"] = list(SYNTH_TYPES)

    # Parse vocalist IDs
    vocalist_id_list: list[int] = []
    if vocalist_ids:
        vocalist_id_list = [int(x.strip()) for x in vocalist_ids.split(',') if x.strip().isdigit()]

    if vocalist_id_list:
        # Each vocalist must be present on the song
        for idx, v_id in enumerate(vocalist_id_list):
            sql_query += f""" AND EXISTS (
                SELECT 1 FROM song_artists sav{idx}
                JOIN artists av{idx} ON sav{idx}.artist_id = av{idx}.id
                WHERE sav{idx}.song_id = s.id AND sav{idx}.artist_id = :req_vocalist_{idx}
            )"""
            params[f"req_vocalist_{idx}"] = v_id

        if vocalist_exclusive:
            # No other synth vocalists besides the specified IDs may appear
            sql_query += """ AND NOT EXISTS (
                SELECT 1 FROM song_artists saex
                JOIN artists aex ON saex.artist_id = aex.id
                WHERE saex.song_id = s.id
                  AND aex.artist_type IN :synth_types_excl
                  AND saex.artist_id NOT IN :excl_vocalist_ids
            )"""
            params["synth_types_excl"] = list(SYNTH_TYPES)
            params["excl_vocalist_ids"] = vocalist_id_list

    if publish_date_start:
        sql_query += " AND DATE(s.publish_date) >= DATE(:publish_date_start)"
        params["publish_date_start"] = publish_date_start

    if publish_date_end:
        sql_query += " AND DATE(s.publish_date) <= DATE(:publish_date_end)"
        params["publish_date_end"] = publish_date_end

    if sort_by == 'total_views':
        sql_query += " ORDER BY total_views DESC"
    elif sort_by == 'publish_date':
        sql_query += " ORDER BY s.publish_date DESC"
            
    sql_query += " LIMIT :limit"
    
    sql = text(sql_query)
    
    if "synth_types" in params:
        sql = sql.bindparams(bindparam('synth_types', expanding=True))
    if "synth_types_excl" in params:
        sql = sql.bindparams(bindparam('synth_types_excl', expanding=True))
    if "excl_vocalist_ids" in params:
        sql = sql.bindparams(bindparam('excl_vocalist_ids', expanding=True))
        
    results = db.execute(sql, params).fetchall()
    
    song_ids = [row[0] for row in results]
    artists_map = get_artists_for_songs(db, song_ids)
    thumbs = niconico_thumbs(db, [(row[0], row[8]) for row in results])
    
    response = []
    for row in results:
        sid = row[0]
        yt_id, nico_id, nico_thumb = row[7], row[8], thumbs.get(sid)
        
        am = artists_map.get(sid, {'producers': [], 'vocalists': []})
        
        producers = am.get('producers', [])
        vocalists = am.get('vocalists', [])
        
        artist_string = " · ".join([p['name'] for p in producers]) if producers else "Unknown"
        vocaloid_string = " · ".join([v['name'] for v in vocalists]) if vocalists else "Unknown"
        
        response.append(schemas.SongRanking(
            id=sid,
            name_english=row[1],
            name_japanese=row[2],
            name_romaji=row[3],
            total_views=row[4],
            increment_total=0,
            increment_youtube=0,
            increment_niconico=0,
            views_youtube=row[5],
            views_niconico=row[6],
            youtube_id=yt_id,
            niconico_id=nico_id,
            niconico_thumb_url=nico_thumb,
            song_type=row[9],
            publish_date=row[10],
            artist_string=artist_string,
            vocaloid_string=vocaloid_string,
            artists=producers,
            vocalists=vocalists
        ))
        
    return response


@router.get("/batch", response_model=List[schemas.SongRanking])
def get_songs_batch(
    ids: str = Query(..., description="Comma-separated song IDs (max 50)"),
    db: Session = Depends(get_db),
):
    """Fetch multiple songs by ID in one request — used by the player shared-queue feature."""
    from sqlalchemy import bindparam

    id_list = [int(x) for x in ids.split(',') if x.strip().isdigit()][:50]
    if not id_list:
        return []

    sql = text("""
        SELECT
            s.id,
            s.name_english, s.name_japanese, s.name_romaji,
            (s.youtube_views + s.niconico_views) AS total_views,
            s.youtube_views,
            s.niconico_views,
            s.primary_youtube_id,
            s.primary_niconico_id,
            s.song_type,
            s.publish_date
        FROM songs s
        WHERE s.id IN :song_ids
    """).bindparams(bindparam('song_ids', expanding=True))

    rows = db.execute(sql, {'song_ids': id_list}).fetchall()
    # Preserve the caller's requested order
    row_map = {row[0]: row for row in rows}
    ordered = [row_map[i] for i in id_list if i in row_map]

    artists_map = get_artists_for_songs(db, [r[0] for r in ordered])
    thumbs = niconico_thumbs(db, [(r[0], r[8]) for r in ordered])

    response = []
    for row in ordered:
        sid = row[0]
        yt_id, nico_id, nico_thumb = row[7], row[8], thumbs.get(sid)
        am = artists_map.get(sid, {'producers': [], 'vocalists': []})
        producers = am.get('producers', [])
        vocalists = am.get('vocalists', [])
        response.append(schemas.SongRanking(
            id=sid,
            name_english=row[1], name_japanese=row[2], name_romaji=row[3],
            total_views=row[4], views_youtube=row[5], views_niconico=row[6],
            youtube_id=yt_id, niconico_id=nico_id, niconico_thumb_url=nico_thumb,
            song_type=row[9], publish_date=row[10],
            artist_string=" · ".join([p['name'] for p in producers]) if producers else "Unknown",
            vocaloid_string=" · ".join([v['name'] for v in vocalists]) if vocalists else "Unknown",
            artists=producers, vocalists=vocalists,
        ))
    return response


@router.get("/{song_id}", response_model=schemas.SongDetail)
def get_song(song_id: int, db: Session = Depends(get_db)):
    """
    Get detailed information for a specific song.
    """
    # The legacy JSON columns can be megabytes per song: never load them here.
    song = db.query(models.Song).options(
        joinedload(models.Song.introduction_editor),
        defer(models.Song.pv_data), defer(models.Song.youtube_history), defer(models.Song.niconico_history),
    ).filter(models.Song.id == song_id).first()
    if not song:
        raise HTTPException(status_code=404, detail="Song not found")

    # Enrich with artist data
    artist_map = get_artists_for_songs(db, [song_id])
    am = artist_map.get(song_id, {'producers': [], 'vocalists': [], 'other_vocalists': []})

    producers = am.get('producers', [])
    vocalists = am.get('vocalists', [])
    other_vocalists = am.get('other_vocalists', [])
    
    artist_string = ", ".join([p['name'] for p in producers]) if producers else "Unknown"
    vocaloid_string = ", ".join([v['name'] for v in vocalists]) if vocalists else "Unknown"
    
    yt_id, nico_id = song.primary_youtube_id, song.primary_niconico_id
    nico_thumb = niconico_thumbs(db, [(song.id, nico_id)]).get(song.id)
    history = build_history(
        db.execute(text("SELECT service, day, sample_secs, views FROM view_samples WHERE song_id = :id"),
                   {"id": song_id}).fetchall(),
        db.execute(text("SELECT day, youtube_views, niconico_views FROM view_snapshots WHERE song_id = :id"),
                   {"id": song_id}).fetchall(),
    )

    original_song_data = None
    if song.original_song_id:
        original = db.query(models.Song).options(
            defer(models.Song.pv_data), defer(models.Song.youtube_history), defer(models.Song.niconico_history),
        ).filter(models.Song.id == song.original_song_id).first()
        if original:
            original_song_data = schemas.SongList(
                id=original.id,
                name_english=original.name_english,
                name_japanese=original.name_japanese,
                name_romaji=original.name_romaji,
                publish_date=original.publish_date,
                song_type=original.song_type,
                youtube_views=original.youtube_views,
                niconico_views=original.niconico_views
            )

    from sqlalchemy import func
    counts = db.query(models.SongVote.vote_type, func.count(models.SongVote.id)).filter_by(song_id=song_id).group_by(models.SongVote.vote_type).all()
    mood_votes = {"joyful": 0, "depressed": 0, "love": 0, "chaos": 0, "chill": 0, "emotional": 0}
    for vt, c in counts:
        if vt in mood_votes:
            mood_votes[vt] = c

    return schemas.SongDetail(
        id=song.id,
        name_english=song.name_english,
        name_japanese=song.name_japanese,
        name_romaji=song.name_romaji,
        publish_date=song.publish_date,
        song_type=song.song_type,
        length_seconds=song.length_seconds,
        original_song_id=song.original_song_id,
        original_song=original_song_data,
        views_youtube=song.youtube_views,
        views_niconico=song.niconico_views,
        total_views=song.youtube_views + song.niconico_views,
        artist_string=artist_string,
        vocaloid_string=vocaloid_string,
        artists=producers,
        vocalists=vocalists,
        other_vocalists=other_vocalists,
        youtube_id=yt_id,
        niconico_id=nico_id,
        niconico_thumb_url=nico_thumb,
        youtube_history=history['Youtube'],
        niconico_history=history['NicoNicoDouga'],
        mood_votes=mood_votes,
        introduction=song.introduction,
        introduction_en=song.introduction_en,
        introduction_ja=song.introduction_ja,
        introduction_editor=schemas.IntroductionEditorOut(
            id=song.introduction_editor.id,
            name=song.introduction_editor.name,
            picture_url=song.introduction_editor.picture_url,
        ) if song.introduction_editor else None,
        introduction_updated_at=song.introduction_updated_at,
    )

# --- Introduction ---

from .auth import get_current_user, get_editor_user

@router.patch("/{song_id}/introduction")
def update_song_introduction(
    song_id: int,
    body: schemas.IntroductionUpdate,
    db: Session = Depends(get_db),
    editor: models.User = Depends(get_editor_user)
):
    song = db.query(models.Song).filter(models.Song.id == song_id).first()
    if not song:
        raise HTTPException(status_code=404, detail="Song not found")
    song.introduction = body.introduction or None
    song.introduction_en = body.introduction_en or None
    song.introduction_ja = body.introduction_ja or None
    song.introduction_editor_id = editor.id
    song.introduction_updated_at = datetime.now(pytz.utc).isoformat()
    db.commit()
    return {"ok": True}

# --- Comments ---
from datetime import datetime
import pytz

@router.get("/{song_id}/comments", response_model=List[schemas.SongCommentOut])
def get_song_comments(song_id: int, db: Session = Depends(get_db)):
    """Fetch all comments for a specific song."""
    comments = db.query(models.SongComment).options(
        joinedload(models.SongComment.user)
    ).filter(models.SongComment.song_id == song_id).order_by(models.SongComment.created_at.desc()).all()
    
    return [schemas.SongCommentOut(
        id=c.id,
        song_id=c.song_id,
        user_id=c.user_id,
        content=c.content,
        created_at=c.created_at,
        updated_at=c.updated_at,
        user=schemas.CommentUser(
            id=c.user.id,
            name=c.user.name,
            picture_url=c.user.picture_url
        )
    ) for c in comments]

@router.post("/{song_id}/comments", response_model=schemas.SongCommentOut)
def create_song_comment(
    song_id: int, 
    comment: schemas.SongCommentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Post a new comment on a song."""
    # Verify song exists
    song = db.query(models.Song).filter(models.Song.id == song_id).first()
    if not song:
        raise HTTPException(status_code=404, detail="Song not found")

    new_comment = models.SongComment(
        song_id=song_id,
        user_id=current_user.id,
        content=comment.content,
        created_at=datetime.now(pytz.utc).isoformat()
    )
    db.add(new_comment)
    db.commit()
    db.refresh(new_comment)
    
    # Reload with user relationship
    db.refresh(current_user)

    return schemas.SongCommentOut(
        id=new_comment.id,
        song_id=new_comment.song_id,
        user_id=new_comment.user_id,
        content=new_comment.content,
        created_at=new_comment.created_at,
        updated_at=new_comment.updated_at,
        user=schemas.CommentUser(
            id=current_user.id,
            name=current_user.name,
            picture_url=current_user.picture_url
        )
    )

@router.delete("/{song_id}/comments/{comment_id}", status_code=204)
def delete_song_comment(
    song_id: int,
    comment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Delete a user's own comment."""
    comment = db.query(models.SongComment).filter(
        models.SongComment.id == comment_id,
        models.SongComment.song_id == song_id
    ).first()
    
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
        
    if comment.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to delete this comment")
        
    db.delete(comment)
    db.commit()
    return None
