import datetime
import json
from sqlalchemy.orm import Session
import pytz

from api.database import SessionLocal
from api.models import RankingCache
from vocarank.rankings import gain_ranking, total_ranking
from .core import log_message

# The ranking queries live in vocarank/rankings.py (shared with the API).
get_gain_ranking = gain_ranking
get_total_ranking = total_ranking


def save_cache(db: Session, key_tuple: tuple, data: list):
    key_str = json.dumps(key_tuple)
    data_str = json.dumps(data)
    now_str = datetime.datetime.now(pytz.utc).isoformat()
    
    existing = db.query(RankingCache).filter(RankingCache.cache_key == key_str).first()
    if existing:
        existing.data = data_str
        existing.updated_at = now_str
    else:
        new_cache = RankingCache(cache_key=key_str, data=data_str, updated_at=now_str)
        db.add(new_cache)
    db.commit()

def calculate_all():
    db = SessionLocal()
    log_message("INFO", "Starting background ranking aggregation...")
    
    try:
        limit = 100
        song_type = "Original,Remaster,Remix"
        vocaloid_only = True
        
        params = {"limit": limit, "song_type": song_type, "vocaloid_only": vocaloid_only}
        
        for sort_opt in ["increment_total", "increment_youtube", "increment_niconico"]:
            log_message("INFO", f"Aggregating Daily [{sort_opt}]")
            d_res = get_gain_ranking(db, 1, sort_by=sort_opt, **params)
            save_cache(db, ('daily', sort_opt, limit, song_type, vocaloid_only), d_res)
            
            log_message("INFO", f"Aggregating Weekly [{sort_opt}]")
            w_res = get_gain_ranking(db, 7, sort_by=sort_opt, **params)
            save_cache(db, ('weekly', sort_opt, limit, song_type, vocaloid_only), w_res)
            
            log_message("INFO", f"Aggregating Monthly [{sort_opt}]")
            m_res = get_gain_ranking(db, 30, sort_by=sort_opt, **params)
            save_cache(db, ('monthly', sort_opt, limit, song_type, vocaloid_only), m_res)
            
        for t_sort_opt in ["total", "youtube", "niconico"]:
            log_message("INFO", f"Aggregating All-Time Total [{t_sort_opt}]")
            t_res = get_total_ranking(db, limit=limit, song_type=song_type, vocaloid_only=vocaloid_only, sort_by=t_sort_opt)
            save_cache(db, ('total', t_sort_opt, limit, song_type, vocaloid_only), t_res)
            
        log_message("SUCCESS", "Aggregation complete! Results seamlessly committed to Database Cache.")
    except Exception as e:
        log_message("ERROR", f"Critical error during generation: {e}")
        db.rollback()
        raise   # exit non-zero, so the worker records the run as failed
    finally:
        db.close()

if __name__ == "__main__":
    calculate_all()
