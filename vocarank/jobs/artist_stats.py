"""Recompute artist_stats (each artist's total song views and song count). Worker job artist-stats.

    python3 -m vocarank.jobs.artist_stats

Same totals the artist search used to compute per request: SUM(youtube_views + niconico_views)
over every song linked in song_artists (0 for an artist without songs). Only rows whose
values change are written.
"""
import time

from scripts.core import get_db_connection, log_message


def refresh_artist_stats(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout = '10min'")
        cur.execute("""
            INSERT INTO artist_stats (artist_id, total_views, song_count, updated_at)
            SELECT a.id, COALESCE(SUM(s.youtube_views + s.niconico_views), 0), COUNT(s.id), now()
            FROM artists a
            LEFT JOIN song_artists sa ON sa.artist_id = a.id
            LEFT JOIN songs s ON s.id = sa.song_id
            GROUP BY a.id
            ON CONFLICT (artist_id) DO UPDATE SET
                total_views = EXCLUDED.total_views, song_count = EXCLUDED.song_count, updated_at = now()
            WHERE (artist_stats.total_views, artist_stats.song_count)
                  IS DISTINCT FROM (EXCLUDED.total_views, EXCLUDED.song_count)
        """)
        changed = cur.rowcount
    conn.commit()
    return changed


def main():
    conn = get_db_connection()
    started = time.monotonic()
    try:
        changed = refresh_artist_stats(conn)
        log_message("SUCCESS", f"artist_stats: {changed} artists updated in {time.monotonic() - started:.1f} s")
    finally:
        conn.close()


if __name__ == '__main__':
    main()
