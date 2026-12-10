from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from sqlalchemy import text
from ..database import get_db
from ..cache import cache_lock, stats_cache
from ..models import SiteView, StatisticCache
from vocarank import vocaloid_stats
from vocarank.synth import STATS_ENGINE_TYPES
from datetime import datetime
import pytz
import json
import threading

router = APIRouter(
    prefix="/statistics",
    tags=["statistics"],
)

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
        if "site-stats" in stats_cache:
            return stats_cache["site-stats"]

    with _site_stats_lock:
        # Re-check after acquiring the computation lock — another thread may have just populated it
        with cache_lock:
            if "site-stats" in stats_cache:
                return stats_cache["site-stats"]

        SYNTH_IN = "(" + ",".join(f"'{t}'" for t in STATS_ENGINE_TYPES) + ")"
        TYPE_IN  = "('Original','Remix','Remaster','Cover')"
        PROD_IN  = "('Producer','Circle','OtherGroup')"

        vocaloid_songs = db.execute(text(f"""
            SELECT COUNT(DISTINCT s.id) FROM songs s
            WHERE s.song_type IN {TYPE_IN}
              AND EXISTS (
                SELECT 1 FROM song_artists sa
                JOIN artists a ON sa.artist_id = a.id
                WHERE sa.song_id = s.id AND a.artist_type IN {SYNTH_IN}
              )
        """)).scalar() or 0

        vocaloid_producers = db.execute(text(f"""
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
            stats_cache["site-stats"] = result

    return result


# ─────────────────────────────────────────────
#  Vocaloid statistics endpoints
# ─────────────────────────────────────────────

def vocaloid_stat(db: Session, name: str):
    """vocaloid_stats:<name> from statistic_cache (written daily by the vocaloid-stats job),
    computed here if the job hasn't run yet; kept in memory for an hour."""
    key = f"vocaloid_stats:{name}"
    with cache_lock:
        if key in stats_cache:
            return stats_cache[key]
    row = db.query(StatisticCache).filter(StatisticCache.cache_key == key).first()
    data = json.loads(row.data) if row else vocaloid_stats.BUILDERS[name](db)
    with cache_lock:
        stats_cache[key] = data
    return data


@router.get("/vocaloids/over-time")
def get_vocaloids_over_time(db: Session = Depends(get_db)):
    """Vocal-synth songs per publish month (YYYY-MM)."""
    return vocaloid_stat(db, "over-time")


@router.get("/vocaloids/engine-over-time")
def get_vocaloids_engine_over_time(db: Session = Depends(get_db)):
    """Songs per engine per publish month."""
    return vocaloid_stat(db, "engine-over-time")


@router.get("/vocaloids/view-ratio-by-range")
def get_vocaloids_view_ratio_by_range(db: Session = Depends(get_db)):
    """YouTube/NicoNico view ratio (mean, median, quartiles, count) per total-views range."""
    return vocaloid_stat(db, "view-ratio-by-range")


@router.get("/vocaloids/distribution")
def get_vocaloids_distribution(db: Session = Depends(get_db)):
    """Songs per engine."""
    return vocaloid_stat(db, "distribution")
