"""Pre-computes the vocal-synth statistics into statistic_cache (worker job `vocaloid-stats`, daily).

The queries are in vocarank/vocaloid_stats.py, shared with the API's fallback.
"""
from api.database import SessionLocal
from vocarank.db import save_json_cache
from vocarank.log import log_message
from vocarank.vocaloid_stats import BUILDERS


def calculate_all():
    db = SessionLocal()
    log_message("INFO", "Starting vocaloid statistics aggregation...")
    try:
        for name, build in BUILDERS.items():
            log_message("INFO", f"Computing: {name}")
            data = build(db)
            save_json_cache(db, "statistic_cache", f"vocaloid_stats:{name}", data)
            log_message("INFO", f"  → {len(data)} rows stored.")
        log_message("SUCCESS", "Vocaloid statistics cache committed to statistic_cache table.")
    except Exception as e:
        log_message("ERROR", f"Critical error during aggregation: {e}")
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    calculate_all()
