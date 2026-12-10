"""Daily/weekly/monthly gain rankings and the all-time total ranking: the one implementation.

Used by the API (api/routers/rankings.py, for combinations that are not pre-computed) and by the
cache job (scripts/calculate_rankings_cache.py). They used to be two copies that had already
drifted apart (artist names joined with ", " in one and " · " in the other). Results are dicts in
the SongRanking shape; artist names are joined with " · ".
Checked against the frozen 2026-12-10 reference by tests/test_rankings_reference.py.
"""
import datetime

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from vocarank.song_rows import ranking_rows


# Gain rankings sort by an increment; the frontend's short names are aliases.
GAIN_SORT_KEYS = {'increment_total': 'increment_total', 'increment_youtube': 'increment_youtube',
                  'increment_niconico': 'increment_niconico',
                  'total': 'increment_total', 'youtube': 'increment_youtube', 'niconico': 'increment_niconico'}


def gain_sort_key(sort_by: str) -> str:
    """The increment a gain ranking sorts by (and the key the cache job stores it under)."""
    return GAIN_SORT_KEYS.get(sort_by, 'increment_total')


def gain_ranking(db: Session, days_ago: int, limit: int, song_type: str, vocaloid_only: bool, sort_by: str) -> list:
    max_date_res = db.execute(text("SELECT MAX(day) FROM view_snapshots")).fetchone()
    if not max_date_res or not max_date_res[0]:
        return []
    
    current_date = max_date_res[0]                      # a date (view_snapshots.day)
    target_date = current_date - datetime.timedelta(days=days_ago)
    
    order_clause = f"{gain_sort_key(sort_by)} DESC"
    
    query_str = """
        SELECT 
            s.id,
            s.name_english, s.name_japanese, s.name_romaji,
            CASE 
                WHEN past.song_id IS NULL THEN (today.youtube_views + today.niconico_views) 
                ELSE (today.youtube_views + today.niconico_views) - (past.youtube_views + past.niconico_views)
                     - COALESCE(adj.youtube, 0) - COALESCE(adj.niconico, 0)
            END as increment_total,
            CASE 
                WHEN past.song_id IS NULL THEN today.youtube_views
                ELSE (today.youtube_views - past.youtube_views) - COALESCE(adj.youtube, 0)
            END as increment_youtube,
            CASE 
                WHEN past.song_id IS NULL THEN today.niconico_views
                ELSE (today.niconico_views - past.niconico_views) - COALESCE(adj.niconico, 0)
            END as increment_niconico,
            today.youtube_views,
            today.niconico_views,
            (today.youtube_views + today.niconico_views) as total_views,
            s.primary_youtube_id,
            s.primary_niconico_id,
            s.song_type,
            s.publish_date
        FROM view_snapshots today
        LEFT JOIN view_snapshots past ON today.song_id = past.song_id AND past.day = :target_date
        -- primary-PV switches between the two snapshot days (migration 0011)
        LEFT JOIN (
            SELECT song_id,
                   SUM(delta) FILTER (WHERE service = 'Youtube')::bigint AS youtube,
                   SUM(delta) FILTER (WHERE service = 'NicoNicoDouga')::bigint AS niconico
            FROM view_adjustments
            WHERE day > :target_date AND day <= :current_date
            GROUP BY song_id
        ) adj ON adj.song_id = today.song_id
        JOIN songs s ON s.id = today.song_id
        WHERE today.day = :current_date
        AND s.excluded_from_ranking = FALSE
        AND (past.song_id IS NOT NULL OR DATE(s.publish_date) >= DATE(:target_date))
        AND NOT (
            past.song_id IS NOT NULL
            AND (past.youtube_views + past.niconico_views) = 0
            AND (today.youtube_views + today.niconico_views) > 0
            AND DATE(s.publish_date) < DATE(:target_date)
        )
    """
    
    params = {"current_date": current_date, "target_date": target_date, "limit": limit, "days_ago": days_ago}
    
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

    query_str += f" ORDER BY {order_clause} LIMIT :limit"
    sql = text(query_str)
    
    if "song_types" in params:
        sql = sql.bindparams(bindparam('song_types', expanding=True))
        
    results = db.execute(sql, params).fetchall()
    
    return ranking_rows(db, results)

def total_ranking(db: Session, limit: int, song_type: str, vocaloid_only: bool, sort_by: str) -> list:
    order_clause = "(s.youtube_views + s.niconico_views) DESC"
    if sort_by == 'youtube':
        order_clause = "s.youtube_views DESC"
    elif sort_by == 'niconico':
        order_clause = "s.niconico_views DESC"
    
    query_str = """
        SELECT 
            s.id, s.name_english, s.name_japanese, s.name_romaji,
            (s.youtube_views + s.niconico_views) as total_views,
            s.youtube_views, s.niconico_views, s.primary_youtube_id, s.primary_niconico_id,
            s.song_type, s.publish_date
        FROM songs s WHERE s.excluded_from_ranking = FALSE
    """
    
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

    query_str += f" ORDER BY {order_clause} LIMIT :limit"
    sql = text(query_str)
    
    if "song_types" in params:
        sql = sql.bindparams(bindparam('song_types', expanding=True))
        
    result = db.execute(sql, params).fetchall()
    
    return ranking_rows(db, result)
