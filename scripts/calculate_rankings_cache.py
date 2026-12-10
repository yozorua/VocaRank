"""Pre-computes the common rankings into ranking_cache (worker job `rankings`, hourly).

The queries are in vocarank/rankings.py, shared with the API, which reads these entries
under the same keys: json.dumps((mode, sort_by, 100, song_type, vocaloid_only)).
"""
import json

from api.database import SessionLocal
from vocarank.db import save_json_cache
from vocarank.log import log_message
from vocarank.rankings import gain_ranking, total_ranking


def save_cache(db, key_tuple: tuple, data: list):
    save_json_cache(db, "ranking_cache", json.dumps(key_tuple), data)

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
            d_res = gain_ranking(db, 1, sort_by=sort_opt, **params)
            save_cache(db, ('daily', sort_opt, limit, song_type, vocaloid_only), d_res)
            
            log_message("INFO", f"Aggregating Weekly [{sort_opt}]")
            w_res = gain_ranking(db, 7, sort_by=sort_opt, **params)
            save_cache(db, ('weekly', sort_opt, limit, song_type, vocaloid_only), w_res)
            
            log_message("INFO", f"Aggregating Monthly [{sort_opt}]")
            m_res = gain_ranking(db, 30, sort_by=sort_opt, **params)
            save_cache(db, ('monthly', sort_opt, limit, song_type, vocaloid_only), m_res)
            
        for t_sort_opt in ["total", "youtube", "niconico"]:
            log_message("INFO", f"Aggregating All-Time Total [{t_sort_opt}]")
            t_res = total_ranking(db, limit=limit, song_type=song_type, vocaloid_only=vocaloid_only, sort_by=t_sort_opt)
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
