from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session
from sqlalchemy import text
from ..database import get_db
from .. import schemas
from vocarank.song_rows import ranking_rows
from vocarank.synth import RANKING_SYNTH_TYPES
from vocarank.rankings import gain_ranking, gain_sort_key, total_ranking
from ..models import RankingCache
from ..cache import custom_ranking_cache, cache_lock
from typing import List, Optional
import json

router = APIRouter(
    prefix="/rankings",
    tags=["rankings"],
)

def get_gain_ranking(
    db: Session, 
    days_ago: int, 
    limit: int,
    song_type: str,
    vocaloid_only: bool,
    sort_by: str
) -> List[schemas.SongRanking]:
    return [schemas.SongRanking(**row) for row in gain_ranking(db, days_ago, limit, song_type, vocaloid_only, sort_by)]

# Common parameters dependency
def common_params(
    limit: int = 10,
    song_type: str = Query('Original,Remaster,Remix', description="Song type filter (comma-separated)"),
    vocaloid_only: bool = Query(True, description="Filter for SynthV/Vocaloid songs only"),
    sort_by: str = Query('increment_total', enum=['increment_total', 'increment_youtube', 'increment_niconico', 'total', 'youtube', 'niconico'], description="Sort by metric")
):
    return {"limit": limit, "song_type": song_type, "vocaloid_only": vocaloid_only, "sort_by": sort_by}


GAIN_DAYS = {'daily': 1, 'weekly': 7, 'monthly': 30}
CACHE_HEADERS = "public, max-age=3600, stale-while-revalidate=300"


def cached_ranking(db: Session, response: Response, key: tuple, limit: int):
    """The pre-computed top 100 from ranking_cache (scripts/calculate_rankings_cache.py), or None."""
    if limit > 100:
        return None
    cached = db.query(RankingCache).filter(RankingCache.cache_key == json.dumps(key)).first()
    if not cached:
        return None
    response.headers["Cache-Control"] = CACHE_HEADERS
    return json.loads(cached.data)[:limit]


def gain_endpoint(mode: str, response: Response, params: dict, db: Session):
    sort_key = gain_sort_key(params['sort_by'])   # the live query sorts by the key the cache uses
    cached = cached_ranking(db, response, (mode, sort_key, 100, params['song_type'], params['vocaloid_only']),
                            params['limit'])
    if cached is not None:
        return cached
    return get_gain_ranking(db, GAIN_DAYS[mode], **{**params, 'sort_by': sort_key})


@router.get("/daily", response_model=List[schemas.SongRanking])
def get_daily_ranking(response: Response, params: dict = Depends(common_params), db: Session = Depends(get_db)):
    return gain_endpoint('daily', response, params, db)


@router.get("/weekly", response_model=List[schemas.SongRanking])
def get_weekly_ranking(response: Response, params: dict = Depends(common_params), db: Session = Depends(get_db)):
    return gain_endpoint('weekly', response, params, db)


@router.get("/monthly", response_model=List[schemas.SongRanking])
def get_monthly_ranking(response: Response, params: dict = Depends(common_params), db: Session = Depends(get_db)):
    return gain_endpoint('monthly', response, params, db)


@router.get("/total", response_model=List[schemas.SongRanking])
def get_total_ranking(
    response: Response,
    limit: int = 10, 
    song_type: str = Query('Original,Remaster,Remix', description="Song type filter (comma-separated)"),
    vocaloid_only: bool = Query(True, description="Filter for SynthV/Vocaloid songs only"),
    sort_by: str = Query('total', enum=['total', 'youtube', 'niconico'], description="Sort by metric"),
    db: Session = Depends(get_db)
):
    cached = cached_ranking(db, response, ('total', sort_by, 100, song_type, vocaloid_only), limit)
    if cached is not None:
        return cached
        
    return [schemas.SongRanking(**row) for row in total_ranking(db, limit, song_type, vocaloid_only, sort_by)]

@router.get("/custom", response_model=List[schemas.SongRanking])
def get_custom_ranking(
    limit: int = 100,
    song_type: str = Query('Original,Remaster,Remix,Cover', description="Song type filter (comma-separated)"),
    vocaloid_only: bool = Query(True, description="Filter for SynthV/Vocaloid songs only"),
    publish_date_start: Optional[str] = Query(None, description="Start date for publish_date (YYYY-MM-DD)"),
    publish_date_end: Optional[str] = Query(None, description="End date for publish_date (YYYY-MM-DD)"),
    views_min: Optional[int] = Query(None, description="Minimum total views"),
    views_max: Optional[int] = Query(None, description="Maximum total views"),
    artist_ids: Optional[str] = Query(None, description="Comma-separated required artist IDs"),
    artist_exclusive: bool = Query(False, description="If true, allows no other synth vocalists than the ones provided in artist_ids"),
    sort_by: str = Query('total', description="Sort by: total, youtube, or niconico"),
    db: Session = Depends(get_db)
):
    cache_key = (limit, song_type, vocaloid_only, publish_date_start, publish_date_end,
                 views_min, views_max, artist_ids, artist_exclusive, sort_by)
    with cache_lock:
        cached = custom_ranking_cache.get(cache_key)
        if cached is not None:
            return cached

    sort_map = {
        'youtube': 's.youtube_views DESC',
        'niconico': 's.niconico_views DESC',
    }
    order_clause = sort_map.get(sort_by, "(s.youtube_views + s.niconico_views) DESC")
    
    query_str = """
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
        WHERE s.excluded_from_ranking = FALSE
    """

    from sqlalchemy import bindparam

    params = {"limit": limit}

    if song_type:
        types = [t.strip() for t in song_type.split(',')]
        if len(types) == 1:
            query_str += " AND s.song_type = :single_song_type"
            params["single_song_type"] = types[0]
        else:
            query_str += " AND s.song_type IN :song_types"
            params["song_types"] = types

    if vocaloid_only:
        # Precomputed EXISTS(song_artists JOIN artists, type in RANKING_SYNTH_TYPES): see migration 0005
        query_str += " AND s.has_synth_vocalist"

    if publish_date_start:
        query_str += " AND s.publish_date >= :publish_date_start"
        params["publish_date_start"] = publish_date_start

    if publish_date_end:
        query_str += " AND s.publish_date <= :publish_date_end"
        params["publish_date_end"] = publish_date_end
        
    if views_min is not None:
        query_str += " AND (s.youtube_views + s.niconico_views) >= :views_min"
        params["views_min"] = views_min
        
    if views_max is not None:
        query_str += " AND (s.youtube_views + s.niconico_views) <= :views_max"
        params["views_max"] = views_max
        
    if artist_ids:
        artist_id_list = [int(x.strip()) for x in artist_ids.split(',') if x.strip().isdigit()]
        if artist_id_list:
            for idx, a_id in enumerate(artist_id_list):
                query_str += f""" AND EXISTS (
                    SELECT 1 FROM song_artists sa{idx}
                    WHERE sa{idx}.song_id = s.id AND sa{idx}.artist_id = :req_artist_{idx}
                )"""
                params[f"req_artist_{idx}"] = a_id
                
            if artist_exclusive:
                query_str += """ AND NOT EXISTS (
                    SELECT 1 FROM song_artists sa_ex
                    JOIN artists a_ex ON sa_ex.artist_id = a_ex.id
                    WHERE sa_ex.song_id = s.id 
                      AND a_ex.artist_type IN :exclusive_synth_types
                      AND a_ex.id NOT IN :exclusive_allowed_ids
                )"""
                params["exclusive_synth_types"] = list(RANKING_SYNTH_TYPES)
                params["exclusive_allowed_ids"] = tuple(artist_id_list)

    query_str += f" ORDER BY {order_clause} LIMIT :limit"
    
    sql = text(query_str)
    
    if "song_types" in params:
        sql = sql.bindparams(bindparam('song_types', expanding=True))
    if "exclusive_synth_types" in params:
        sql = sql.bindparams(bindparam('exclusive_synth_types', expanding=True))
    if "exclusive_allowed_ids" in params:
        sql = sql.bindparams(bindparam('exclusive_allowed_ids', expanding=True))
        
    result = db.execute(sql, params).fetchall()

    response = ranking_rows(db, result)

    with cache_lock:
        custom_ranking_cache[cache_key] = response

    return response
