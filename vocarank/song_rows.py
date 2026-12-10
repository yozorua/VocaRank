"""Song rows for the API: credited artists, NicoNico thumbnails, and the SongRanking shape.

Shared by the rankings (vocarank/rankings.py) and every API endpoint that lists songs the way the
rankings do (search, batch, artist songs, favorites, custom ranking).
"""
from typing import Dict, List, Optional

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from vocarank.synth import SYNTH_TYPES


def niconico_thumbs(db: Session, songs) -> Dict[int, Optional[str]]:
    """{song_id: thumb_url} of each song's primary NicoNico PV, from song_pvs.
    songs: iterable of (song_id, primary_niconico_id). The primary NicoNico PV is the
    first one in the song's PV list, so this is the thumbUrl the API used to read from pv_data."""
    wanted = {sid: nico for sid, nico in songs if nico}
    if not wanted:
        return {}
    rows = db.execute(text("""
        SELECT song_id, pv_id, thumb_url FROM song_pvs
        WHERE song_id = ANY(:ids) AND service = 'NicoNicoDouga'
    """), {"ids": list(wanted)}).fetchall()
    return {sid: thumb for sid, pv_id, thumb in rows if wanted.get(sid) == pv_id}


def get_artists_for_songs(db: Session, song_ids: List[int]) -> Dict[int, Dict[str, List[Dict]]]:
    """
    Fetches artist details grouped by role (Producer vs Vocalist) for songs.
    Returns: {song_id: {'producers': [ArtistTiny], 'vocalists': [ArtistTiny], 'other_vocalists': [ArtistTiny]}}
    """
    if not song_ids:
        return {}
        
    
    # We fetch id, name, artist_type, and picture_url_thumb
    sql = text("""
        SELECT sa.song_id, a.id, a.name_default, a.artist_type, a.picture_url_thumb
        FROM song_artists sa 
        JOIN artists a ON sa.artist_id = a.id 
        WHERE sa.song_id IN :song_ids
    """).bindparams(bindparam('song_ids', expanding=True))
    
    results = db.execute(sql, {'song_ids': song_ids}).fetchall()
    
    artist_map = {}
    
    # helper to check known vocaltypes
    def is_vocalist(atype):
        return atype in SYNTH_TYPES
        
    for sid, aid, name, atype, thumb in results:
        if sid not in artist_map:
            artist_map[sid] = {'producers': [], 'vocalists': [], 'other_vocalists': [], 'others': []}

        artist_obj = {'id': aid, 'name': name, 'artist_type': atype, 'picture_url_thumb': thumb}

        if atype in ('Producer', 'Circle', 'OtherGroup'):
            artist_map[sid]['producers'].append(artist_obj)
        elif is_vocalist(atype):
            artist_map[sid]['vocalists'].append(artist_obj)
        elif atype == 'OtherVocalist':
            artist_map[sid]['other_vocalists'].append(artist_obj)
        else:
            artist_map[sid]['others'].append(artist_obj)

    # Post-process: If no producers, try to use 'others' (e.g. Animator, Illustrator, etc.)
    # This prevents "Unknown" when we have some artist info but strict type matching failed
    final_map = {}
    for sid, data in artist_map.items():
        producers = data['producers']
        vocalists = data['vocalists']
        other_vocalists = data['other_vocalists']

        if not producers and data['others']:
             # Use others as fallback for producers
             producers = data['others']

        final_map[sid] = {'producers': producers, 'vocalists': vocalists, 'other_vocalists': other_vocalists}
             
    return final_map


def _join_names(artists: List[dict]) -> str:
    return " · ".join(a['name'] for a in artists) if artists else "Unknown"


def ranking_rows(db: Session, rows) -> List[dict]:
    """SongRanking-shaped dicts for song rows (SQLAlchemy rows or mappings) that have the columns
    id, name_english, name_japanese, name_romaji, total_views, youtube_views, niconico_views,
    primary_youtube_id, primary_niconico_id, song_type, publish_date, and optionally the
    increment_total / increment_youtube / increment_niconico of a gain ranking (0 otherwise)."""
    rows = [getattr(r, '_mapping', r) for r in rows]
    artists_map = get_artists_for_songs(db, [r['id'] for r in rows])
    thumbs = niconico_thumbs(db, [(r['id'], r['primary_niconico_id']) for r in rows])
    out = []
    for r in rows:
        credits = artists_map.get(r['id'], {})
        producers, vocalists = credits.get('producers', []), credits.get('vocalists', [])
        out.append({
            "id": r['id'], "name_english": r['name_english'], "name_japanese": r['name_japanese'],
            "name_romaji": r['name_romaji'],
            "increment_total": r.get('increment_total', 0), "increment_youtube": r.get('increment_youtube', 0),
            "increment_niconico": r.get('increment_niconico', 0),
            "views_youtube": r['youtube_views'], "views_niconico": r['niconico_views'], "total_views": r['total_views'],
            "youtube_id": r['primary_youtube_id'], "niconico_id": r['primary_niconico_id'],
            "niconico_thumb_url": thumbs.get(r['id']),
            "song_type": r['song_type'], "publish_date": r['publish_date'],
            "artist_string": _join_names(producers), "vocaloid_string": _join_names(vocalists),
            "artists": producers, "vocalists": vocalists,
        })
    return out
