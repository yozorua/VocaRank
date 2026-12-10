from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from sqlalchemy import text
from ..database import get_db
from ..cache import cache_lock, stats_cache
from ..models import SiteView, StatisticCache
from datetime import datetime
import pytz
import json
import threading

router = APIRouter(
    prefix="/statistics",
    tags=["statistics"],
)

# In-memory application cache specifically for these heavy analytical queries
# Expires after an hour (it was a plain dict: new stats appeared only after an API restart).
STATS_CACHE = stats_cache
# Prevents multiple threads from running the same heavy computation simultaneously
_site_stats_lock = threading.Lock()


# ─────────────────────────────────────────────
#  Page-view helpers
# ─────────────────────────────────────────────

@router.get("/page-views/{page_name}")
def get_page_views(page_name: str, db: Session = Depends(get_db)):
    count = db.query(SiteView).filter(SiteView.page_name == page_name).count()
    return {"page_name": page_name, "view_count": count}

@router.post("/page-views/{page_name}")
def increment_page_views(page_name: str, request: Request, db: Session = Depends(get_db)):
    # Proxy forwarded IP or direct client IP
    ip = request.headers.get("X-Forwarded-For", request.client.host if request.client else "127.0.0.1")
    ip = ip.split(",")[0].strip()
    
    view = SiteView(page_name=page_name, ip_address=ip, created_at=datetime.now(pytz.utc).isoformat())
    db.add(view)
    db.commit()
    
    count = db.query(SiteView).filter(SiteView.page_name == page_name).count()
    return {"page_name": page_name, "view_count": count}


# ─────────────────────────────────────────────
#  Site stats (homepage strip)
# ─────────────────────────────────────────────

@router.get("/site-stats")
def get_site_stats(db: Session = Depends(get_db)):
    """
    Returns filtered vocaloid song count and producer count.
    - vocaloid_songs: Original/Remix/Remaster/Cover songs that have a vocalist (Vocaloid/UTAU/etc.)
    - vocaloid_producers: Producers/Circles who have at least one qualifying vocaloid song.
    Used by the homepage stat strip.
    """
    with cache_lock:
        if "site-stats" in STATS_CACHE:
            return STATS_CACHE["site-stats"]

    with _site_stats_lock:
        # Re-check after acquiring the computation lock — another thread may have just populated it
        with cache_lock:
            if "site-stats" in STATS_CACHE:
                return STATS_CACHE["site-stats"]

        from sqlalchemy import text as sql_text

        SYNTH_IN = "('Vocaloid','UTAU','CeVIO','SynthesizerV','NEUTRINO','VoiSona','OtherVoiceSynthesizer')"
        TYPE_IN  = "('Original','Remix','Remaster','Cover')"
        PROD_IN  = "('Producer','Circle','OtherGroup')"

        vocaloid_songs = db.execute(sql_text(f"""
            SELECT COUNT(DISTINCT s.id) FROM songs s
            WHERE s.song_type IN {TYPE_IN}
              AND EXISTS (
                SELECT 1 FROM song_artists sa
                JOIN artists a ON sa.artist_id = a.id
                WHERE sa.song_id = s.id AND a.artist_type IN {SYNTH_IN}
              )
        """)).scalar() or 0

        vocaloid_producers = db.execute(sql_text(f"""
            SELECT COUNT(DISTINCT a.id) FROM artists a
            WHERE a.artist_type IN {PROD_IN}
              AND EXISTS (
                SELECT 1 FROM song_artists sa
                JOIN songs s ON sa.song_id = s.id
                WHERE sa.artist_id = a.id
                  AND s.song_type IN {TYPE_IN}
                  AND EXISTS (
                    SELECT 1 FROM song_artists sa2
                    JOIN artists a2 ON sa2.artist_id = a2.id
                    WHERE sa2.song_id = s.id AND a2.artist_type IN {SYNTH_IN}
                  )
              )
        """)).scalar() or 0

        result = {
            "vocaloid_songs": int(vocaloid_songs),
            "vocaloid_producers": int(vocaloid_producers),
        }

        with cache_lock:
            STATS_CACHE["site-stats"] = result

    return result


# ─────────────────────────────────────────────
#  Internal helper: read from statistic_cache
# ─────────────────────────────────────────────

def _load_statistic_cache(db: Session, cache_key: str):
    """
    Returns the parsed JSON list from statistic_cache, or None if not present yet.
    This is the primary fast-path — no heavy SQL needed when cache exists.
    """
    row = db.query(StatisticCache).filter(StatisticCache.cache_key == cache_key).first()
    if row:
        return json.loads(row.data)
    return None


# ─────────────────────────────────────────────
#  Vocaloid statistics endpoints
# ─────────────────────────────────────────────

@router.get("/vocaloids/over-time")
def get_vocaloids_over_time(db: Session = Depends(get_db)):
    """
    Returns the count of valid vocaloid songs grouped by their publish month (YYYY-MM).
    Reads from statistic_cache (pre-computed by calculate_vocaloid_stats_cache.py).
    Falls back to live SQL if no cache entry exists yet.
    """
    # 1. In-memory cache (fastest)
    with cache_lock:
        if "over-time-monthly" in STATS_CACHE:
            return STATS_CACHE["over-time-monthly"]

    # 2. DB cache (pre-computed, avoids heavy scan)
    cached = _load_statistic_cache(db, "vocaloid_stats:over-time")
    if cached is not None:
        with cache_lock:
            STATS_CACHE["over-time-monthly"] = cached
        return cached

    # 3. Fallback: live SQL (first boot before script has run)
    sql = """
        SELECT CASE WHEN LENGTH(s.publish_date) >= 7 THEN SUBSTR(s.publish_date, 1, 7) ELSE SUBSTR(s.publish_date, 1, 4) || '-01' END AS month,
               COUNT(DISTINCT s.id) AS count
        FROM songs s
        JOIN song_artists sa ON s.id = sa.song_id
        JOIN artists a ON sa.artist_id = a.id
        WHERE s.publish_date IS NOT NULL
          AND LENGTH(s.publish_date) >= 4
          AND s.song_type IN ('Original', 'Remaster', 'Remix', 'Cover')
          AND a.artist_type IN ('Vocaloid', 'UTAU', 'CeVIO', 'SynthesizerV', 'NEUTRINO', 'VoiSona', 'OtherVoiceSynthesizer')
        GROUP BY month
        ORDER BY month ASC
    """
    rows = db.execute(text(sql)).fetchall()
    result = [{"date": r[0], "count": r[1]} for r in rows if r[0] >= "2000-01"]

    with cache_lock:
        STATS_CACHE["over-time-monthly"] = result

    return result


@router.get("/vocaloids/engine-over-time")
def get_vocaloids_engine_over_time(db: Session = Depends(get_db)):
    """
    Returns the distribution of engine usage grouped by publish month (YYYY-MM).
    Reads from statistic_cache (pre-computed by calculate_vocaloid_stats_cache.py).
    Falls back to live SQL if no cache entry exists yet.
    """
    with cache_lock:
        if "engine-over-time-monthly" in STATS_CACHE:
            return STATS_CACHE["engine-over-time-monthly"]

    cached = _load_statistic_cache(db, "vocaloid_stats:engine-over-time")
    if cached is not None:
        with cache_lock:
            STATS_CACHE["engine-over-time-monthly"] = cached
        return cached

    sql = """
        SELECT CASE WHEN LENGTH(s.publish_date) >= 7 THEN SUBSTR(s.publish_date, 1, 7) ELSE SUBSTR(s.publish_date, 1, 4) || '-01' END AS month,
               CASE a.artist_type WHEN 'NEUTRINO' THEN 'Neutrino' ELSE a.artist_type END AS engine,
               COUNT(DISTINCT s.id) AS count
        FROM songs s
        JOIN song_artists sa ON s.id = sa.song_id
        JOIN artists a ON sa.artist_id = a.id
        WHERE s.publish_date IS NOT NULL
          AND LENGTH(s.publish_date) >= 4
          AND s.song_type IN ('Original', 'Remaster', 'Remix', 'Cover')
          AND a.artist_type IN ('Vocaloid', 'UTAU', 'CeVIO', 'SynthesizerV', 'NEUTRINO', 'VoiSona', 'OtherVoiceSynthesizer')
        GROUP BY month, engine
        ORDER BY month ASC
    """
    rows = db.execute(text(sql)).fetchall()
    
    data_map = {}
    for row in rows:
        dl, engine, cnt = row[0], row[1], row[2]
        if dl not in data_map:
            data_map[dl] = {"date": dl, "Vocaloid": 0, "UTAU": 0, "SynthesizerV": 0, "CeVIO": 0, "VoiSona": 0, "OtherVoiceSynthesizer": 0, "Neutrino": 0}
        data_map[dl][engine] = cnt
        
    result = list(data_map.values())
    result.sort(key=lambda x: x["date"])
    result = [r for r in result if r["date"] >= "2000-01"]

    with cache_lock:
        STATS_CACHE["engine-over-time-monthly"] = result

    return result


@router.get("/vocaloids/view-ratio-by-range")
def get_vocaloids_view_ratio_by_range(db: Session = Depends(get_db)):
    """
    Returns YouTube/NicoNico ratio stats (mean, median, count) grouped by total views range.
    Reads from statistic_cache (pre-computed by calculate_vocaloid_stats_cache.py).
    """
    with cache_lock:
        if "view-ratio-by-range" in STATS_CACHE:
            return STATS_CACHE["view-ratio-by-range"]

    cached = _load_statistic_cache(db, "vocaloid_stats:view-ratio-by-range")
    if cached is not None:
        with cache_lock:
            STATS_CACHE["view-ratio-by-range"] = cached
        return cached

    return []


@router.get("/vocaloids/distribution")
def get_vocaloids_distribution(db: Session = Depends(get_db)):
    """
    Returns the sum distributions of specific voicebank engines.
    Reads from statistic_cache (pre-computed by calculate_vocaloid_stats_cache.py).
    Falls back to live SQL if no cache entry exists yet.
    """
    with cache_lock:
        if "distribution" in STATS_CACHE:
            return STATS_CACHE["distribution"]

    cached = _load_statistic_cache(db, "vocaloid_stats:distribution")
    if cached is not None:
        with cache_lock:
            STATS_CACHE["distribution"] = cached
        return cached

    sql = """
        SELECT CASE a.artist_type WHEN 'NEUTRINO' THEN 'Neutrino' ELSE a.artist_type END AS type,
               COUNT(DISTINCT s.id) AS count
        FROM songs s
        JOIN song_artists sa ON s.id = sa.song_id
        JOIN artists a ON sa.artist_id = a.id
        WHERE s.song_type IN ('Original', 'Remaster', 'Remix', 'Cover')
          AND a.artist_type IN ('Vocaloid', 'UTAU', 'CeVIO', 'SynthesizerV', 'NEUTRINO', 'VoiSona', 'OtherVoiceSynthesizer')
        GROUP BY type
        ORDER BY count DESC
    """
    rows = db.execute(text(sql)).fetchall()
    metrics = [{"name": r[0], "value": r[1]} for r in rows]

    with cache_lock:
        STATS_CACHE["distribution"] = metrics

    return metrics
