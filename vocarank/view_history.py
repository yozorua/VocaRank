"""Intraday view history in view_samples (decision D1, layout B).

One row per (song_id, service, UTC day); the day's points are parallel arrays
sample_secs (seconds since 00:00 UTC) and views. During Phase 2 the jobs still write
songs.youtube_history / niconico_history and mirror each new point here.

Days with a single point are not kept when view_snapshots holds the same value for that
song and day (about 99% of them: songs that only the daily `views all` run fetches). Such a
row would cost ~100 bytes to repeat one number, and they made up ~90% of the table
(measured 2026-12-10). The chart rebuilds those days from view_snapshots, so no view count
is lost; only the time of day of that one fetch is. `prune_single_point_days` applies the
same rule to days written by the jobs, once the day is over.

The first day of each (song, service) history is always kept: it marks where the history
starts, so `build_history` fills in from view_snapshots only after it (before it, a song's
snapshots exist but it had no history, often with 0 views).
"""
import json
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Iterable, List, Optional, Tuple

from psycopg2.extras import execute_values

SERVICES = ('Youtube', 'NicoNicoDouga')


def split_ts(ts: str) -> Optional[Tuple[date, int]]:
    """ISO timestamp -> (UTC day, seconds since 00:00 UTC). None if it can't be parsed."""
    try:
        dt = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None
    dt = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return dt.date(), dt.hour * 3600 + dt.minute * 60 + dt.second


def append_samples(cur, points: Iterable[Tuple[int, str, str, int]]) -> int:
    """Append points (song_id, service, iso_ts, views). Returns the number appended."""
    grouped = defaultdict(lambda: ([], []))
    for song_id, service, ts, views in points:
        parts = split_ts(ts)
        if parts is None or views is None:
            continue
        secs, vals = grouped[(song_id, service, parts[0])]
        secs.append(parts[1])
        vals.append(int(views))
    if not grouped:
        return 0
    rows = [(sid, svc, day, secs, vals) for (sid, svc, day), (secs, vals) in grouped.items()]
    execute_values(cur, """
        INSERT INTO view_samples (song_id, service, day, sample_secs, views) VALUES %s
        ON CONFLICT (song_id, service, day) DO UPDATE SET
            sample_secs = view_samples.sample_secs || EXCLUDED.sample_secs,
            views       = view_samples.views || EXCLUDED.views
    """, rows, template="(%s, %s, %s, %s::integer[], %s::bigint[])", page_size=1000)
    return sum(len(r[3]) for r in rows)


SNAPSHOT_COLUMN = {'Youtube': 'youtube_views', 'NicoNicoDouga': 'niconico_views'}


def history_rows(song_id: int, service: str, history_json: Optional[str],
                 snapshots: Optional[dict] = None) -> Tuple[List[tuple], int, int]:
    """view_samples rows for one legacy history array, in its original order.
    snapshots: {day: views} from view_snapshots for this song and service; a single-point
    day equal to its snapshot is left out. Returns (rows, unparseable_points, days_left_to_snapshots)."""
    try:
        history = json.loads(history_json) if history_json else []
    except ValueError:
        return [], 0, 0
    if not isinstance(history, list):
        return [], 0, 0
    by_day, skipped = {}, 0
    for point in history:
        parts = split_ts(point.get('date')) if isinstance(point, dict) else None
        views = point.get('views') if isinstance(point, dict) else None
        if parts is None or not isinstance(views, int) or isinstance(views, bool):
            skipped += 1
            continue
        secs, vals = by_day.setdefault(parts[0], ([], []))
        secs.append(parts[1])
        vals.append(views)
    snapshots = snapshots or {}
    rows, redundant = [], 0
    first_day = min(by_day) if by_day else None
    for day, (secs, vals) in by_day.items():
        if day != first_day and len(vals) == 1 and snapshots.get(day) == vals[0]:
            redundant += 1
            continue
        rows.append((song_id, service, day, secs, vals))
    return rows, skipped, redundant


def load_snapshots(cur, song_ids: List[int]) -> dict:
    """{(song_id, service): {day: views}} from view_snapshots."""
    cur.execute("""SELECT song_id, day, youtube_views, niconico_views FROM view_snapshots
                   WHERE song_id = ANY(%s)""", (song_ids,))
    out = defaultdict(dict)
    for sid, day, yt, nico in cur.fetchall():
        day = date.fromisoformat(day) if isinstance(day, str) else day
        out[(sid, 'Youtube')][day] = yt
        out[(sid, 'NicoNicoDouga')][day] = nico
    return out


def prune_single_point_days(cur, day: date) -> int:
    """Delete the view_samples rows of `day` that hold one point equal to that day's snapshot,
    unless the row is the first day of that song's history."""
    total = 0
    for service, column in SNAPSHOT_COLUMN.items():
        cur.execute(f"""
            DELETE FROM view_samples v USING view_snapshots d
            WHERE v.day = %s AND v.service = %s AND cardinality(v.views) = 1
              AND d.day = %s AND d.song_id = v.song_id AND d.{column} = v.views[1]
              AND EXISTS (SELECT 1 FROM view_samples e
                          WHERE e.song_id = v.song_id AND e.service = v.service AND e.day < v.day)
        """, (day, service, day))
        total += cur.rowcount
    return total


def replace_song_history(cur, rows: List[tuple], song_ids: List[int]):
    """Replace all view_samples rows of song_ids with rows (from history_rows)."""
    cur.execute("DELETE FROM view_samples WHERE song_id = ANY(%s)", (song_ids,))
    if rows:
        execute_values(cur, "INSERT INTO view_samples (song_id, service, day, sample_secs, views) VALUES %s",
                       rows, template="(%s, %s, %s, %s::integer[], %s::bigint[])", page_size=1000)


def build_history(samples, snapshots) -> dict:
    """Chart history per service, in the legacy shape {'Youtube': [{'date', 'views'}, ...], ...}.

    samples:   view_samples rows of one song: (service, day, sample_secs, views)
    snapshots: view_snapshots rows of the same song: (day, youtube_views, niconico_views)

    A service's history starts at its first view_samples day. After that, a day without a
    view_samples row takes its view_snapshots value (stamped 00:00 UTC): those are the
    single-point days that were not stored because the snapshot holds the same number.
    """
    out = {}
    snap_by_day = {}
    for d, yt, nico in snapshots:
        d = date.fromisoformat(d) if isinstance(d, str) else d
        snap_by_day[d] = {'Youtube': yt, 'NicoNicoDouga': nico}
    for service in SERVICES:
        rows = sorted((r for r in samples if r[0] == service), key=lambda r: r[1])
        if not rows:
            out[service] = []
            continue
        sampled_days = {r[1] for r in rows}
        points = []
        for _, day, secs, views in rows:
            base = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
            for s, v in zip(secs, views):
                points.append((base.timestamp() + s, v))
        first = rows[0][1]
        for d, vals in snap_by_day.items():
            if d > first and d not in sampled_days and vals[service] is not None:
                points.append((datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp(), vals[service]))
        points.sort(key=lambda p: p[0])
        out[service] = [{'date': datetime.fromtimestamp(t, timezone.utc).isoformat(), 'views': v}
                        for t, v in points]
    return out
