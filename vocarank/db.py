"""Database helpers shared by the jobs (psycopg2 connection, cache tables, timestamps)."""
import datetime
import json

import psycopg2
from sqlalchemy import text

from vocarank import config

# Tables holding pre-computed JSON results, each keyed by a unique cache_key.
JSON_CACHE_TABLES = ("ranking_cache", "statistic_cache")


def get_db_connection() -> psycopg2.extensions.connection:
    return psycopg2.connect(config.DATABASE_URL)


def utc_now_iso() -> str:
    """The current UTC time in ISO 8601, for the text timestamp columns."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def save_json_cache(db, table: str, cache_key: str, data) -> None:
    """Store data (as JSON) under cache_key in ranking_cache or statistic_cache, and commit."""
    if table not in JSON_CACHE_TABLES:
        raise ValueError(f"not a JSON cache table: {table}")
    db.execute(text(f"""
        INSERT INTO {table} (cache_key, data, updated_at) VALUES (:key, :data, now())
        ON CONFLICT (cache_key) DO UPDATE SET data = EXCLUDED.data, updated_at = EXCLUDED.updated_at
    """), {"key": cache_key, "data": json.dumps(data)})
    db.commit()
