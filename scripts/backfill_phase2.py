"""Phase 2 backfill: copy songs.pv_data / *_history into song_pvs, view_samples and the new songs columns.

Usage (from the repo root):
    python3 -m scripts.backfill_phase2                  # copy, resuming from the last checkpoint
    python3 -m scripts.backfill_phase2 --verify         # compare every song's old and new data
    python3 -m scripts.backfill_phase2 --ids 1,2,3      # only these songs
    python3 -m scripts.backfill_phase2 --first-days     # add each history's first day if missing
    python3 -m scripts.backfill_phase2 --snapshots      # copy daily_snapshots into view_snapshots, day by day
    python3 -m scripts.backfill_phase2 --verify-snapshots   # compare both tables row by row, recopy bad days

Safe to run while the site and the jobs run:
  * Each batch is one short transaction. It locks its songs rows (FOR UPDATE SKIP LOCKED), so
    a song that fetch_views is writing right now is skipped and retried at the end; while the
    batch holds a song, fetch_views waits for it (well under a second).
  * Each song is rebuilt completely from its JSON, so running it twice gives the same result,
    and points that fetch_views already mirrored are not duplicated.
  * Progress is saved in sync_state ('phase2_backfill'); Ctrl-C and rerun to continue.
"""
import argparse
import json
import signal
import time
from datetime import datetime, timezone

from psycopg2.extras import execute_values

from vocarank.db import get_db_connection
from vocarank.log import log_message
from vocarank.pvs import select_primary, song_pv_rows, write_song_pvs
from vocarank.view_history import history_rows, load_snapshots, replace_song_history, split_ts

CHECKPOINT_KEY = 'phase2_backfill'
stop_requested = False


def _on_signal(signum, frame):
    global stop_requested
    stop_requested = True
    log_message("INFO", "Stop requested: finishing the current batch.")


def json_list(text):
    try:
        value = json.loads(text) if text else []
    except ValueError:
        return []
    return value if isinstance(value, list) else []


def last_point_ts(*histories):
    """Latest timestamp among the legacy history arrays (the last time views were fetched)."""
    latest = None
    for text in histories:
        for point in json_list(text)[-1:]:
            if isinstance(point, dict) and isinstance(point.get('date'), str):
                try:
                    ts = datetime.fromisoformat(point['date'])
                except ValueError:
                    continue
                ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
                latest = ts if latest is None or ts > latest else latest
    return latest


def copy_batch(conn, ids, stats):
    """Rebuild the new structures for ids. Returns the ids that were skipped because they were locked."""
    cur = conn.cursor()
    cur.execute("SET LOCAL lock_timeout = '5s'")
    cur.execute("""
        SELECT id, pv_data, youtube_history, niconico_history FROM songs
        WHERE id = ANY(%s) ORDER BY id FOR UPDATE SKIP LOCKED
    """, (ids,))
    rows = cur.fetchall()
    got = [r[0] for r in rows]

    snapshots = load_snapshots(cur, got) if got else {}
    pv_songs, sample_rows, song_cols = [], [], []
    for sid, pv_data, yt_hist, nico_hist in rows:
        pvs = json_list(pv_data)
        pv_songs.append((sid, pvs))
        for service, hist in (('Youtube', yt_hist), ('NicoNicoDouga', nico_hist)):
            hrows, skipped, redundant = history_rows(sid, service, hist, snapshots.get((sid, service)))
            sample_rows += hrows
            stats['points'] += sum(len(r[3]) for r in hrows)
            stats['points_skipped'] += skipped
            stats['days_in_snapshots'] += redundant
        yt_id, nico_id = select_primary(pvs)
        song_cols.append((sid, yt_id, nico_id, last_point_ts(yt_hist, nico_hist)))

    if got:
        stats['pv_rows'] += write_song_pvs(cur, pv_songs)
        replace_song_history(cur, sample_rows, got)
        stats['sample_rows'] += len(sample_rows)
        # Only rows whose values change are rewritten (a rerun rewrites nothing).
        execute_values(cur, """
            UPDATE songs s SET primary_youtube_id = v.yt, primary_niconico_id = v.nico,
                               views_fetched_at = COALESCE(s.views_fetched_at, v.fetched)
            FROM (VALUES %s) AS v(id, yt, nico, fetched)
            WHERE s.id = v.id
              AND (s.primary_youtube_id IS DISTINCT FROM v.yt
                   OR s.primary_niconico_id IS DISTINCT FROM v.nico
                   OR (s.views_fetched_at IS NULL AND v.fetched IS NOT NULL))
        """, song_cols, template="(%s, %s, %s, %s::timestamptz)", page_size=1000)
    stats['songs'] += len(got)
    return sorted(set(ids) - set(got))


def save_checkpoint(conn, last_id):
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO sync_state (key, value, updated_at) VALUES (%s, %s, now())
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
        """, (CHECKPOINT_KEY, json.dumps({'last_id': last_id})))


def load_checkpoint(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT value FROM sync_state WHERE key = %s", (CHECKPOINT_KEY,))
        row = cur.fetchone()
    return (row[0] or {}).get('last_id', 0) if row else 0


def run_copy(conn, args):
    stats = dict(songs=0, pv_rows=0, sample_rows=0, points=0, points_skipped=0, days_in_snapshots=0, batches=0)
    retry = []
    started = time.time()

    def do(ids):
        try:
            skipped = copy_batch(conn, ids, stats)
            conn.commit()
            return skipped
        except Exception as e:
            conn.rollback()
            log_message("WARNING", f"Batch {ids[0]}..{ids[-1]} failed ({e}); will retry")
            return ids

    if args.ids:
        retry = do(args.ids)
    else:
        last_id = 0 if args.restart else load_checkpoint(conn)
        if last_id:
            log_message("INFO", f"Resuming after song id {last_id}")
        cur = conn.cursor()
        while not stop_requested:
            cur.execute("SELECT id FROM songs WHERE id > %s ORDER BY id LIMIT %s", (last_id, args.batch))
            ids = [r[0] for r in cur.fetchall()]
            conn.commit()
            if not ids or (args.limit and stats['songs'] >= args.limit):
                break
            retry += do(ids)
            last_id = ids[-1]
            save_checkpoint(conn, last_id)
            conn.commit()
            stats['batches'] += 1
            if stats['batches'] % 20 == 0:
                rate = stats['songs'] / max(time.time() - started, 1)
                log_message("INFO", f"up to id {last_id}: {stats['songs']} songs, {stats['pv_rows']} PV rows, "
                                    f"{stats['points']} points in {stats['sample_rows']} rows "
                                    f"({rate:.0f} songs/s), {len(retry)} to retry")
            time.sleep(args.sleep)

    for attempt in range(10):
        if not retry or stop_requested:
            break
        time.sleep(30 if attempt else 5)
        log_message("INFO", f"Retrying {len(retry)} songs that were busy (attempt {attempt + 1})")
        pending, retry = retry, []
        for i in range(0, len(pending), args.batch):
            retry += do(pending[i:i + args.batch])

    log_message("SUCCESS" if not retry else "WARNING",
                f"Backfill: {stats['songs']} songs, {stats['pv_rows']} PV rows, {stats['points']} points "
                f"in {stats['sample_rows']} view_samples rows, {stats['days_in_snapshots']} single-point days left to "
                f"daily_snapshots, {stats['points_skipped']} unparseable points skipped, "
                f"{len(retry)} songs still to retry{': ' + str(retry[:20]) if retry else ''}, "
                f"{time.time() - started:.0f} s")


# ---------------------------------------------------------------------------- first days

def run_first_days(conn, args):
    """Insert the first day of every (song, service) history that view_samples lacks
    (the first backfill left out single-point days equal to the snapshot, first days included).
    Only inserts (ON CONFLICT DO NOTHING), so no row locks on songs are needed."""
    cur = conn.cursor()
    last_id, total, added, started = 0, 0, 0, time.time()
    while not stop_requested:
        cur.execute("SELECT id, youtube_history, niconico_history FROM songs WHERE id > %s ORDER BY id LIMIT %s",
                    (last_id, args.batch))
        rows = cur.fetchall()
        if not rows:
            break
        last_id = rows[-1][0]
        first_rows = []
        for sid, yt_hist, nico_hist in rows:
            for service, hist in (('Youtube', yt_hist), ('NicoNicoDouga', nico_hist)):
                hrows, _, _ = history_rows(sid, service, hist)   # no snapshots: every day
                if hrows:
                    first_rows.append(min(hrows, key=lambda r: r[2]))
        if first_rows:
            execute_values(cur, """
                INSERT INTO view_samples (song_id, service, day, sample_secs, views) VALUES %s
                ON CONFLICT (song_id, service, day) DO NOTHING
            """, first_rows, template="(%s, %s, %s, %s::integer[], %s::bigint[])", page_size=1000)
            added += cur.rowcount
        conn.commit()
        total += len(rows)
        if total % 50000 < args.batch:
            log_message("INFO", f"first days: up to id {last_id}, {total} songs, {added} rows added "
                                f"({total / max(time.time() - started, 1):.0f} songs/s)")
        time.sleep(args.sleep)
    log_message("SUCCESS", f"First days: {total} songs checked, {added} first-day rows added, "
                           f"{time.time() - started:.0f} s")


# ---------------------------------------------------------------------------- snapshots

SNAPSHOT_CHECKPOINT = 'phase2_snapshots'


def snapshot_days(cur):
    cur.execute("SELECT DISTINCT date FROM daily_snapshots ORDER BY date")
    return [r[0] for r in cur.fetchall()]


def copy_snapshot_day(cur, day: str) -> int:
    """Make view_snapshots for `day` equal to daily_snapshots (the source of truth): upsert every
    row, then delete rows that daily_snapshots doesn't have. One short transaction per day."""
    cur.execute("SET LOCAL lock_timeout = '5s'")
    cur.execute("""
        INSERT INTO view_snapshots (day, song_id, youtube_views, niconico_views)
        SELECT date::date, song_id, youtube_views, niconico_views FROM daily_snapshots WHERE date = %s
        ON CONFLICT (day, song_id) DO UPDATE SET
            youtube_views = EXCLUDED.youtube_views, niconico_views = EXCLUDED.niconico_views
        WHERE (view_snapshots.youtube_views, view_snapshots.niconico_views)
              IS DISTINCT FROM (EXCLUDED.youtube_views, EXCLUDED.niconico_views)
    """, (day,))
    written = cur.rowcount
    cur.execute("""
        DELETE FROM view_snapshots v WHERE v.day = %s::date
          AND NOT EXISTS (SELECT 1 FROM daily_snapshots d WHERE d.date = %s AND d.song_id = v.song_id)
    """, (day, day))
    return written + cur.rowcount


def run_copy_snapshots(conn, args):
    cur = conn.cursor()
    days = snapshot_days(cur)
    conn.commit()
    if not args.restart:
        cur.execute("SELECT value FROM sync_state WHERE key = %s", (SNAPSHOT_CHECKPOINT,))
        row = cur.fetchone()
        done = (row[0] or {}).get('last_day') if row else None
        conn.commit()
        if done:
            days = [d for d in days if d > done]
            log_message("INFO", f"Resuming after {done}")
    started, total = time.time(), 0
    for day in days:
        if stop_requested:
            break
        for attempt in range(5):
            try:
                total += copy_snapshot_day(cur, day)
                cur.execute("""
                    INSERT INTO sync_state (key, value, updated_at) VALUES (%s, %s, now())
                    ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
                """, (SNAPSHOT_CHECKPOINT, json.dumps({'last_day': day})))
                conn.commit()
                break
            except Exception as e:
                conn.rollback()
                log_message("WARNING", f"{day}: {e}; retrying in 30 s")
                time.sleep(30)
        else:
            log_message("ERROR", f"{day}: gave up after 5 attempts; stopping")
            return
        log_message("INFO", f"{day} copied ({total} rows written so far, {time.time() - started:.0f} s)")
        time.sleep(args.sleep)
    log_message("SUCCESS", f"view_snapshots copy: {len(days)} days, {total} rows written, {time.time() - started:.0f} s")


def run_verify_snapshots(conn, args):
    """Row-by-row comparison per day; a day that differs is recopied and checked again."""
    cur = conn.cursor()
    days = snapshot_days(cur)
    conn.commit()
    bad_days, fixed, started = [], 0, time.time()
    for day in days:
        if stop_requested:
            break
        for attempt in range(2):
            cur.execute("""
                SELECT count(*) FROM (
                    (SELECT song_id, youtube_views, niconico_views FROM daily_snapshots WHERE date = %s
                     EXCEPT ALL
                     SELECT song_id, youtube_views, niconico_views FROM view_snapshots WHERE day = %s::date)
                    UNION ALL
                    (SELECT song_id, youtube_views, niconico_views FROM view_snapshots WHERE day = %s::date
                     EXCEPT ALL
                     SELECT song_id, youtube_views, niconico_views FROM daily_snapshots WHERE date = %s)
                ) diff
            """, (day, day, day, day))
            diff = cur.fetchone()[0]
            conn.commit()
            if not diff:
                break
            if attempt == 0:
                log_message("WARNING", f"{day}: {diff} rows differ; recopying")
                copy_snapshot_day(cur, day)
                conn.commit()
                fixed += 1
        if diff:
            bad_days.append((day, diff))
    log_message("SUCCESS" if not bad_days else "WARNING",
                f"view_snapshots verify: {len(days)} days compared, {fixed} recopied, "
                f"{len(bad_days)} still different {bad_days[:10]}, {time.time() - started:.0f} s")


# ---------------------------------------------------------------------------- verify

def verify_songs(cur, ids):
    """Mismatch descriptions for ids, comparing the legacy JSON with the new structures."""
    cur.execute("""SELECT id, pv_data, youtube_history, niconico_history, primary_youtube_id, primary_niconico_id
                   FROM songs WHERE id = ANY(%s)""", (ids,))
    songs = cur.fetchall()
    cur.execute("""SELECT song_id, service, pv_id, position, pv_type, name, author, published_at, thumb_url, url,
                          views, is_disabled, source
                   FROM song_pvs WHERE song_id = ANY(%s) ORDER BY song_id, position""", (ids,))
    pv_rows = {}
    for r in cur.fetchall():
        pv_rows.setdefault(r[0], []).append(tuple(r))
    snapshots = load_snapshots(cur, ids)
    cur.execute("""SELECT song_id, service, day, sample_secs, views FROM view_samples
                   WHERE song_id = ANY(%s) ORDER BY song_id, service, day""", (ids,))
    samples = {}
    for sid, service, day, secs, views in cur.fetchall():
        samples.setdefault((sid, service), []).extend((day, s, v) for s, v in zip(secs, views))

    problems = []
    for sid, pv_data, yt_hist, nico_hist, p_yt, p_nico in songs:
        pvs = json_list(pv_data)
        if select_primary(pvs) != (p_yt, p_nico):
            problems.append((sid, 'primary', select_primary(pvs), (p_yt, p_nico)))
        expected = song_pv_rows(sid, pvs)
        actual = pv_rows.get(sid, [])
        if [r[:12] for r in expected] != [r[:12] for r in actual]:
            problems.append((sid, 'song_pvs', len(expected), len(actual)))
        for service, hist in (('Youtube', yt_hist), ('NicoNicoDouga', nico_hist)):
            # Independent re-derivation: every parseable point, minus single-point days equal to the snapshot.
            by_day = {}
            for point in json_list(hist):
                parts = split_ts(point.get('date')) if isinstance(point, dict) else None
                if parts and isinstance(point.get('views'), int) and not isinstance(point.get('views'), bool):
                    by_day.setdefault(parts[0], []).append((parts[0], parts[1], point['views']))
            snap = snapshots.get((sid, service), {})
            first = min(by_day) if by_day else None
            want = [pt for day in sorted(by_day) for pt in by_day[day]
                    if day == first or not (len(by_day[day]) == 1 and snap.get(day) == by_day[day][0][2])]
            got = samples.get((sid, service), [])
            # Rows come back ordered by day; points within a day keep their order.
            if want != got:
                problems.append((sid, f'view_samples:{service}', len(want), len(got)))
    return problems


def run_verify(conn, args):
    # Autocommit with keyset pages: no transaction stays open (a long one would block vacuum).
    conn.set_session(readonly=True, autocommit=True)
    cur = conn.cursor()
    total, problems, started, last_id = 0, [], time.time(), 0
    pending = list(args.ids or [])
    while not stop_requested:
        if args.ids:
            ids, pending = pending[:args.batch], pending[args.batch:]
        else:
            cur.execute("SELECT id FROM songs WHERE id > %s ORDER BY id LIMIT %s", (last_id, args.batch))
            ids = [r[0] for r in cur.fetchall()]
        if not ids:
            break
        last_id = ids[-1]
        found = verify_songs(cur, ids)
        if found:
            # A job may have written between our reads: check those songs again before counting them.
            time.sleep(1)
            found = verify_songs(cur, sorted({p[0] for p in found}))
        problems += found
        total += len(ids)
        if total % 50000 < args.batch:
            log_message("INFO", f"verified {total} songs, {len(problems)} mismatches "
                                f"({total / max(time.time() - started, 1):.0f} songs/s)")
    kinds = {}
    for p in problems:
        kinds[p[1]] = kinds.get(p[1], 0) + 1
    log_message("SUCCESS" if not problems else "WARNING",
                f"Verified {total} songs: {len(problems)} mismatches {kinds}. Examples: {problems[:10]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--verify', action='store_true', help='compare old and new data instead of copying')
    parser.add_argument('--first-days', action='store_true', help='only add missing first days of each history')
    parser.add_argument('--snapshots', action='store_true', help='copy daily_snapshots into view_snapshots')
    parser.add_argument('--verify-snapshots', action='store_true', help='compare daily_snapshots and view_snapshots')
    parser.add_argument('--ids', type=lambda s: [int(x) for x in s.split(',') if x], help='only these song ids')
    parser.add_argument('--batch', type=int, default=500, help='songs per transaction (default 500)')
    parser.add_argument('--sleep', type=float, default=0.2, help='pause between batches in seconds')
    parser.add_argument('--limit', type=int, help='stop after about this many songs')
    parser.add_argument('--restart', action='store_true', help='ignore the checkpoint and start from the first song')
    args = parser.parse_args()

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)
    conn = get_db_connection()
    try:
        if args.verify:
            run_verify(conn, args)
        elif args.first_days:
            run_first_days(conn, args)
        elif args.snapshots:
            run_copy_snapshots(conn, args)
        elif args.verify_snapshots:
            run_verify_snapshots(conn, args)
        else:
            run_copy(conn, args)
    finally:
        conn.close()


if __name__ == '__main__':
    main()
