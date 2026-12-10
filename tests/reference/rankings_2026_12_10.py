"""
FROZEN reference copy of the ranking logic as of 2026-12-10 (before the re-architecture).

Do not edit or "fix" this file. Tests run it next to the live code on the same data and require
identical results, so any refactor (new schema, shared domain module, new queries) is proven to
produce the same rankings. Copied from api/routers/rankings.py, scripts/calculate_rankings_cache.py
and api/utils.py. Only the parts that decide WHICH songs rank, in WHAT order, with WHICH numbers and
WHICH primary video are kept; presentation fields (names, artist strings) are not compared.

Once Phase 2 removes the old columns this file reads (pv_data, TEXT dates), it will stop working;
by then the new code must already have been verified against it.
"""
import datetime
import json

from sqlalchemy import bindparam, text

SYNTH_TYPES = (
    'Vocaloid', 'UTAU', 'CeVIO', 'SynthesizerV', 'NEUTRINO',
    'AIVOICE', 'VOICEVOX', 'NewType', 'Voiceroid', 'ACEVirtualSinger',
    'VoiSona', 'OtherVoiceSynthesizer'
)
RANKING_SYNTH_TYPES = tuple(t for t in SYNTH_TYPES if t != 'OtherVoiceSynthesizer')


def extract_pvs(pv_data_json):
    yt_id, yt_id_fallback, nico_id, niconico_thumb_url = None, None, None, None
    try:
        if not pv_data_json:
            return None, None, None
        pvs = json.loads(pv_data_json)
        if isinstance(pvs, list):
            for pv in pvs:
                service = pv.get('service')
                if service == 'Youtube':
                    is_topic = (pv.get('author') or '').endswith('- Topic')
                    if is_topic:
                        if not yt_id_fallback:
                            yt_id_fallback = pv.get('pvId')
                    elif not yt_id:
                        yt_id = pv.get('pvId')
                elif service == 'NicoNicoDouga' and not nico_id:
                    nico_id = pv.get('pvId')
                    niconico_thumb_url = pv.get('thumbUrl')
    except Exception:
        pass
    return yt_id or yt_id_fallback, nico_id, niconico_thumb_url


def _song_type_filter(song_type, params):
    if not song_type:
        return ""
    types = [t.strip() for t in song_type.split(',')]
    if len(types) == 1:
        params["single_song_type"] = types[0]
        return " AND s.song_type = :single_song_type"
    params["song_types"] = types
    return " AND s.song_type IN :song_types"


def _vocaloid_filter(vocaloid_only, params):
    if not vocaloid_only:
        return ""
    params["synth_types"] = list(RANKING_SYNTH_TYPES)
    return """ AND EXISTS (
        SELECT 1 FROM song_artists sa
        JOIN artists a ON sa.artist_id = a.id
        WHERE sa.song_id = s.id AND a.artist_type IN :synth_types
    )"""


def _bind(sql_str, params, expanding=('song_types', 'synth_types', 'exclusive_synth_types', 'exclusive_allowed_ids')):
    sql = text(sql_str)
    for name in expanding:
        if name in params:
            sql = sql.bindparams(bindparam(name, expanding=True))
    return sql


def _record(row_id, inc_total, inc_yt, inc_nico, views_yt, views_nico, total, pv_data, song_type, publish_date):
    yt_id, nico_id, nico_thumb = extract_pvs(pv_data)
    return {
        'id': row_id, 'increment_total': inc_total, 'increment_youtube': inc_yt, 'increment_niconico': inc_nico,
        'views_youtube': views_yt, 'views_niconico': views_nico, 'total_views': total,
        'youtube_id': yt_id, 'niconico_id': nico_id, 'niconico_thumb_url': nico_thumb,
        'song_type': song_type, 'publish_date': publish_date,
    }


def gain_ranking(db, days_ago, limit, song_type, vocaloid_only, sort_by):
    max_date = db.execute(text("SELECT MAX(date) FROM daily_snapshots")).fetchone()
    if not max_date or not max_date[0]:
        return []
    current_date_str = max_date[0]
    target_date_str = (datetime.datetime.strptime(current_date_str, "%Y-%m-%d")
                       - datetime.timedelta(days=days_ago)).strftime("%Y-%m-%d")
    order_clause = {
        'youtube': "increment_youtube DESC", 'niconico': "increment_niconico DESC",
        'increment_youtube': "increment_youtube DESC", 'increment_niconico': "increment_niconico DESC",
        'total': "total_views DESC",
    }.get(sort_by, "increment_total DESC")

    query_str = """
        SELECT
            s.id,
            CASE WHEN past.song_id IS NULL THEN (today.youtube_views + today.niconico_views)
                 ELSE (today.youtube_views + today.niconico_views) - (past.youtube_views + past.niconico_views)
            END as increment_total,
            CASE WHEN past.song_id IS NULL THEN today.youtube_views
                 ELSE (today.youtube_views - past.youtube_views) END as increment_youtube,
            CASE WHEN past.song_id IS NULL THEN today.niconico_views
                 ELSE (today.niconico_views - past.niconico_views) END as increment_niconico,
            today.youtube_views, today.niconico_views,
            (today.youtube_views + today.niconico_views) as total_views,
            s.pv_data, s.song_type, s.publish_date
        FROM daily_snapshots today
        LEFT JOIN daily_snapshots past ON today.song_id = past.song_id AND past.date = :target_date
        JOIN songs s ON s.id = today.song_id
        WHERE today.date = :current_date
        AND s.excluded_from_ranking = FALSE
        AND (past.song_id IS NOT NULL OR DATE(s.publish_date) >= DATE(:target_date))
        AND NOT (
            past.song_id IS NOT NULL
            AND (past.youtube_views + past.niconico_views) = 0
            AND (today.youtube_views + today.niconico_views) > 0
            AND DATE(s.publish_date) < DATE(:target_date)
        )
    """
    params = {"current_date": current_date_str, "target_date": target_date_str, "limit": limit}
    query_str += _song_type_filter(song_type, params)
    query_str += _vocaloid_filter(vocaloid_only, params)
    query_str += f" ORDER BY {order_clause} LIMIT :limit"
    rows = db.execute(_bind(query_str, params), params).fetchall()
    return [_record(*row) for row in rows]


def total_ranking(db, limit, song_type, vocaloid_only, sort_by):
    order_clause = {'youtube': 's.youtube_views DESC', 'niconico': 's.niconico_views DESC'}.get(
        sort_by, "(s.youtube_views + s.niconico_views) DESC")
    query_str = """
        SELECT s.id, (s.youtube_views + s.niconico_views) as total_views,
               s.youtube_views, s.niconico_views, s.pv_data, s.song_type, s.publish_date
        FROM songs s WHERE s.excluded_from_ranking = FALSE
    """
    params = {"limit": limit}
    query_str += _song_type_filter(song_type, params)
    query_str += _vocaloid_filter(vocaloid_only, params)
    query_str += f" ORDER BY {order_clause} LIMIT :limit"
    rows = db.execute(_bind(query_str, params), params).fetchall()
    return [_record(r[0], 0, 0, 0, r[2], r[3], r[1], r[4], r[5], r[6]) for r in rows]


def custom_ranking(db, limit=100, song_type='Original,Remaster,Remix,Cover', vocaloid_only=True,
                   publish_date_start=None, publish_date_end=None, views_min=None, views_max=None,
                   artist_ids=None, artist_exclusive=False, sort_by='total'):
    order_clause = {'youtube': 's.youtube_views DESC', 'niconico': 's.niconico_views DESC'}.get(
        sort_by, "(s.youtube_views + s.niconico_views) DESC")
    query_str = """
        SELECT s.id, (s.youtube_views + s.niconico_views) as total_views,
               s.youtube_views, s.niconico_views, s.pv_data, s.song_type, s.publish_date
        FROM songs s WHERE s.excluded_from_ranking = FALSE
    """
    params = {"limit": limit}
    query_str += _song_type_filter(song_type, params)
    query_str += _vocaloid_filter(vocaloid_only, params)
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
        ids = [int(x.strip()) for x in artist_ids.split(',') if x.strip().isdigit()]
        for idx, a_id in enumerate(ids):
            query_str += f""" AND EXISTS (
                SELECT 1 FROM song_artists sa{idx}
                WHERE sa{idx}.song_id = s.id AND sa{idx}.artist_id = :req_artist_{idx}
            )"""
            params[f"req_artist_{idx}"] = a_id
        if ids and artist_exclusive:
            query_str += """ AND NOT EXISTS (
                SELECT 1 FROM song_artists sa_ex
                JOIN artists a_ex ON sa_ex.artist_id = a_ex.id
                WHERE sa_ex.song_id = s.id
                  AND a_ex.artist_type IN :exclusive_synth_types
                  AND a_ex.id NOT IN :exclusive_allowed_ids
            )"""
            params["exclusive_synth_types"] = list(RANKING_SYNTH_TYPES)
            params["exclusive_allowed_ids"] = tuple(ids)
    query_str += f" ORDER BY {order_clause} LIMIT :limit"
    rows = db.execute(_bind(query_str, params), params).fetchall()
    return [_record(r[0], 0, 0, 0, r[2], r[3], r[1], r[4], r[5], r[6]) for r in rows]
