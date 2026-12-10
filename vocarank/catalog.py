"""Derived catalog columns on songs, kept in sync with song_artists and artists."""
import time
from typing import Callable, Optional

from vocarank.synth import RANKING_SYNTH_TYPES

# True when the song has an artist whose type is in RANKING_SYNTH_TYPES.
_FLAG_EXPR = """EXISTS (SELECT 1 FROM song_artists sa JOIN artists a ON a.id = sa.artist_id
                       WHERE sa.song_id = s.id AND a.artist_type = ANY(%(types)s))"""


def refresh_synth_vocalist_flags(conn, batch: int = 20000, sleep: float = 0.0,
                                 log: Optional[Callable[[str], None]] = None) -> int:
    """Recompute songs.has_synth_vocalist for every song, in id ranges of `batch`, one short
    transaction each. Only rows whose value changes are written. Returns the number changed.
    Call after anything that changes song_artists or artists.artist_type (the dump import)."""
    cur = conn.cursor()
    cur.execute("SELECT coalesce(max(id), 0) FROM songs")
    max_id = cur.fetchone()[0]
    conn.commit()
    changed, start = 0, 0
    while start <= max_id:
        for attempt in range(10):
            try:
                cur.execute("SET LOCAL lock_timeout = '5s'")
                cur.execute(f"""
                    UPDATE songs s SET has_synth_vocalist = {_FLAG_EXPR}
                    WHERE s.id >= %(lo)s AND s.id < %(hi)s
                      AND s.has_synth_vocalist IS DISTINCT FROM {_FLAG_EXPR}
                """, {'types': list(RANKING_SYNTH_TYPES), 'lo': start, 'hi': start + batch})
                changed += cur.rowcount
                conn.commit()
                break
            except Exception as e:   # a lock held by fetch_views: wait and retry this range
                conn.rollback()
                if attempt == 9:
                    raise
                if log:
                    log(f"has_synth_vocalist: ids {start}..{start + batch} busy ({e}); retrying")
                time.sleep(10)
        start += batch
        if sleep:
            time.sleep(sleep)
    if log:
        log(f"has_synth_vocalist: {changed} songs changed")
    return changed


def refresh_synth_vocalist_flags_for(conn, song_ids) -> int:
    """Recompute songs.has_synth_vocalist for the given songs only (after an incremental sync)."""
    song_ids = sorted(set(song_ids))
    if not song_ids:
        return 0
    with conn.cursor() as cur:
        cur.execute(f"""
            UPDATE songs s SET has_synth_vocalist = {_FLAG_EXPR}
            WHERE s.id = ANY(%(ids)s) AND s.has_synth_vocalist IS DISTINCT FROM {_FLAG_EXPR}
        """, {'types': list(RANKING_SYNTH_TYPES), 'ids': song_ids})
        changed = cur.rowcount
    conn.commit()
    return changed
