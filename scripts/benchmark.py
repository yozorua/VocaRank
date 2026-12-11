"""
VocaRank performance benchmark: a repeatable baseline to compare before and after each
re-architecture phase (results in docs/perf/, summary in docs/perf-baseline-2026-12.md).

Measures:
  api      response time per endpoint (cold first request + N warm requests), response size
  web      Next.js page time-to-first-byte and full load time
  load     throughput and p95 under concurrency 1 / 5 / 10 for a few key endpoints
  db       uncached ranking computation using the real ranking code, plus EXPLAIN (ANALYZE, BUFFERS)
  jobs     historical background job durations from logs/cron.log
  storage  table, TOAST and index sizes

Usage (from repo root):
  python3 -m scripts.benchmark --label baseline-1
  python3 -m scripts.benchmark --label after-phase2 --sections api,web,db

Results are written to docs/perf/<label>.json. Test ids are fixed below so every run
hits exactly the same data.
"""
import argparse
import concurrent.futures
import datetime
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import time

import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)

# Fixed test data (chosen 2026-12-10). Keep these stable across runs.
POPULAR_SONG = 785624     # most YouTube views; ~790 KB pv_data, ~400 KB youtube_history
SMALL_SONG = 360          # ~5k views
BIG_PRODUCER = 121888     # producer with the most songs (~3.4k)
BIG_VOCALIST = 1          # Hatsune Miku (~259k songs)
PLAYLIST = 132            # largest public playlist (374 songs)
LIVE_SLUG = 'mikupa'
SEARCH_TERM = 'miku'

RANK_PARAMS = "limit=100&vocaloid_only=true"


def api_endpoints():
    two_weeks = (datetime.date.today() - datetime.timedelta(days=14)).isoformat()
    today = datetime.date.today().isoformat()
    trending = (f"song_type=Original,Remaster,Remix&vocaloid_only=true"
                f"&publish_date_start={two_weeks}&publish_date_end={today}&sort_by=total")
    # (name, path, note). A path containing {i} gets a unique value per request,
    # which defeats the API's in-process cache and so measures the real query cost.
    return [
        ("rankings_daily", f"/rankings/daily?{RANK_PARAMS}&sort_by=increment_total", "home page; DB cache"),
        ("rankings_weekly", f"/rankings/weekly?{RANK_PARAMS}&sort_by=increment_total", "DB cache"),
        ("rankings_monthly", f"/rankings/monthly?{RANK_PARAMS}&sort_by=increment_total", "DB cache"),
        ("rankings_total", f"/rankings/total?{RANK_PARAMS}&sort_by=total", "DB cache"),
        ("trending_custom_cached", f"/rankings/custom?limit=50&{trending}", "trending page; 1h in-process cache"),
        ("trending_custom_uncached", f"/rankings/custom?limit={{i}}&{trending}", "real query cost"),
        ("custom_artist_uncached", f"/rankings/custom?limit={{i}}&song_type=Original&vocaloid_only=true&artist_ids={BIG_PRODUCER}&sort_by=total", "real query cost"),
        ("song_popular", f"/songs/{POPULAR_SONG}", "large history"),
        ("song_small", f"/songs/{SMALL_SONG}", ""),
        ("song_comments", f"/songs/{POPULAR_SONG}/comments", ""),
        ("song_search", f"/songs/search?query={SEARCH_TERM}", ""),
        ("artist_search", f"/artists/search?query={SEARCH_TERM}", ""),
        ("artist_producer", f"/artists/{BIG_PRODUCER}", ""),
        ("artist_producer_songs", f"/artists/{BIG_PRODUCER}/songs?limit=100&sort_by=total_views", "as the artist page calls it"),
        ("artist_producer_song_dates", f"/artists/{BIG_PRODUCER}/song-dates", "1h in-process cache"),
        ("artist_vocalist", f"/artists/{BIG_VOCALIST}", "~259k songs"),
        ("artist_vocalist_songs", f"/artists/{BIG_VOCALIST}/songs?limit=100&sort_by=total_views", "~259k songs; as the artist page calls it"),
        ("artist_vocalist_page3", f"/artists/{BIG_VOCALIST}/songs?limit=300&sort_by=total_views", "after 2x load more"),
        ("site_stats", "/statistics/site-stats", ""),
        ("vocaloid_over_time", "/statistics/vocaloids/over-time", ""),
        ("vocaloid_distribution", "/statistics/vocaloids/distribution", ""),
        ("playlists_list", "/playlists", ""),
        ("playlist_big", f"/playlists/{PLAYLIST}", ""),
        ("official_live", f"/official-lives/{LIVE_SLUG}", ""),
    ]


WEB_PAGES = [
    ("home", "/en"),
    ("ranking", "/en/ranking"),
    ("trending", "/en/trending"),
    ("song_popular", f"/en/song/{POPULAR_SONG}"),
    ("song_small", f"/en/song/{SMALL_SONG}"),
    ("artist_producer", f"/en/artist/{BIG_PRODUCER}"),
    ("search", f"/en/search?q={SEARCH_TERM}"),
    ("statistic_vocaloid", "/en/statistic/vocaloid"),
    ("playlists", "/en/playlist"),
    ("playlist_big", f"/en/playlist/{PLAYLIST}"),
]


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def summarize(times_ms):
    return {
        'n': len(times_ms),
        'median_ms': round(statistics.median(times_ms), 1) if times_ms else None,
        'p95_ms': round(pct(times_ms, 95), 1) if times_ms else None,
        'max_ms': round(max(times_ms), 1) if times_ms else None,
    }


def timed_get(session, url, timeout=60):
    """Returns (status, ttfb_ms, total_ms, bytes). A timeout is reported as status 'timeout'."""
    t0 = time.perf_counter()
    try:
        r = session.get(url, timeout=timeout, stream=True)
        ttfb = (time.perf_counter() - t0) * 1000
        body = r.content
    except requests.exceptions.RequestException as e:
        elapsed = (time.perf_counter() - t0) * 1000
        return ('timeout' if isinstance(e, requests.exceptions.Timeout) else 'error'), elapsed, elapsed, 0
    total = (time.perf_counter() - t0) * 1000
    return r.status_code, ttfb, total, len(body)


def bench_api(base, repeats):
    out = {}
    s = requests.Session()
    s.headers['User-Agent'] = 'VocaRank-benchmark'
    for name, path, note in api_endpoints():
        times, sizes, statuses = [], [], set()
        cold = None
        n = repeats
        for i in range(repeats + 1):
            if i > n:
                break
            url = base + path.replace('{i}', str(30 + i))
            status, _, total, size = timed_get(s, url)
            statuses.add(status)
            if i == 0:
                cold = round(total, 1)
                if total > 10000:
                    n = 2  # very slow endpoint: don't hammer it
            else:
                times.append(total)
                sizes.append(size)
        out[name] = {'path': path, 'note': note, 'cold_ms': cold, **summarize(times),
                     'bytes': int(statistics.median(sizes)) if sizes else None, 'status': sorted(map(str, statuses))}
        print(f"  api  {name:28} cold {cold:>8.1f}  median {out[name]['median_ms']:>8.1f}  "
              f"p95 {out[name]['p95_ms']:>8.1f} ms  {out[name]['bytes'] or 0:>9,} B  {sorted(map(str, statuses))}")
    return out


def bench_web(base, repeats):
    out = {}
    s = requests.Session()
    s.headers['User-Agent'] = 'VocaRank-benchmark'
    for name, path in WEB_PAGES:
        ttfbs, totals, sizes, statuses = [], [], [], set()
        cold = None
        for i in range(repeats + 1):
            status, ttfb, total, size = timed_get(s, base + path)
            statuses.add(status)
            if i == 0:
                cold = {'ttfb_ms': round(ttfb, 1), 'total_ms': round(total, 1)}
            else:
                ttfbs.append(ttfb)
                totals.append(total)
                sizes.append(size)
        out[name] = {'path': path, 'cold': cold, 'ttfb': summarize(ttfbs), 'total': summarize(totals),
                     'bytes': int(statistics.median(sizes)), 'status': sorted(map(str, statuses))}
        print(f"  web  {name:28} cold {cold['total_ms']:>8.1f}  ttfb median {out[name]['ttfb']['median_ms']:>8.1f}  "
              f"total median {out[name]['total']['median_ms']:>8.1f} p95 {out[name]['total']['p95_ms']:>8.1f} ms  "
              f"{out[name]['bytes']:>9,} B  {sorted(map(str, statuses))}")
    return out


def bench_load(api_base, web_base, requests_per_level=60):
    targets = [
        ("api_rankings_daily", api_base + f"/rankings/daily?{RANK_PARAMS}&sort_by=increment_total"),
        ("api_song_popular", api_base + f"/songs/{POPULAR_SONG}"),
        ("web_home", web_base + "/en"),
        ("web_song_popular", web_base + f"/en/song/{POPULAR_SONG}"),
    ]
    out = {}
    for name, url in targets:
        out[name] = {}
        for conc in (1, 5, 10):
            def one(_):
                with requests.Session() as s:
                    return timed_get(s, url)
            t0 = time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=conc) as ex:
                results = list(ex.map(one, range(requests_per_level)))
            wall = time.perf_counter() - t0
            times = [r[2] for r in results]
            errors = sum(1 for r in results if r[0] != 200)
            out[name][str(conc)] = {**summarize(times), 'req_per_s': round(requests_per_level / wall, 1), 'errors': errors}
            print(f"  load {name:22} c={conc:<3} {out[name][str(conc)]['req_per_s']:>7.1f} req/s  "
                  f"median {out[name][str(conc)]['median_ms']:>8.1f}  p95 {out[name][str(conc)]['p95_ms']:>8.1f} ms  errors {errors}")
    return out


def bench_db(runs=3):
    from sqlalchemy import event
    from api.database import SessionLocal, engine
    from scripts.calculate_rankings_cache import get_gain_ranking, get_total_ranking

    params = {"limit": 100, "song_type": "Original,Remaster,Remix", "vocaloid_only": True}
    cases = [
        ("gain_daily", lambda db: get_gain_ranking(db, 1, sort_by="increment_total", **params)),
        ("gain_weekly", lambda db: get_gain_ranking(db, 7, sort_by="increment_total", **params)),
        ("gain_monthly", lambda db: get_gain_ranking(db, 30, sort_by="increment_total", **params)),
        ("total", lambda db: get_total_ranking(db, sort_by="total", **params)),
    ]
    captured = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        captured.append((statement, parameters))

    out = {}
    db = SessionLocal()
    try:
        db.execute(__import__('sqlalchemy').text("SET TRANSACTION READ ONLY"))
        for name, fn in cases:
            times = []
            for _ in range(runs):
                captured.clear()
                event.listen(engine, "before_cursor_execute", capture)
                t0 = time.perf_counter()
                fn(db)
                times.append((time.perf_counter() - t0) * 1000)
                event.remove(engine, "before_cursor_execute", capture)
            # The main ranking query is the longest SELECT captured.
            main = max((c for c in captured if c[0].lstrip().upper().startswith('SELECT')),
                       key=lambda c: len(c[0]), default=None)
            plan = None
            if main:
                raw = db.connection().connection.cursor()
                raw.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + main[0], main[1])
                p = raw.fetchone()[0][0]
                top = p['Plan']
                plan = {
                    'execution_ms': round(p.get('Execution Time', 0), 1),
                    'planning_ms': round(p.get('Planning Time', 0), 1),
                    'shared_hit_blocks': top.get('Shared Hit Blocks'),
                    'shared_read_blocks': top.get('Shared Read Blocks'),
                    'temp_written_blocks': top.get('Temp Written Blocks'),
                }
            out[name] = {**summarize(times), 'queries': len(captured), 'main_query_plan': plan}
            print(f"  db   {name:28} median {out[name]['median_ms']:>8.1f} ms  (main query exec "
                  f"{plan['execution_ms'] if plan else '?'} ms, read {plan['shared_read_blocks'] if plan else '?'} blocks, "
                  f"hit {plan['shared_hit_blocks'] if plan else '?'})")
    finally:
        db.rollback()
        db.close()
    return out


def bench_jobs(days=30):
    log = os.path.join(ROOT, 'logs', 'cron.log')
    if not os.path.exists(log):
        return {}
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    lines = subprocess.run(['grep', '-a', '| END]', log], capture_output=True, text=True).stdout.splitlines()
    pat = re.compile(r"^\[(\S+) [^|]*\| END\] (\S+)( --mode \S+| --songs| --newest-songs| --artists)?.*?Exit Code: (\d+)\) - Time Elapsed: (\d+)h (\d+)m (\d+)s")
    jobs = {}
    for line in lines:
        m = pat.match(line)
        if not m or m.group(1) < cutoff:
            continue
        job = os.path.basename(m.group(2)) + (m.group(3) or '')
        secs = int(m.group(5)) * 3600 + int(m.group(6)) * 60 + int(m.group(7))
        jobs.setdefault(job, []).append((secs, m.group(4)))
    out = {}
    for job, runs in sorted(jobs.items()):
        ok = [s for s, code in runs if code == '0']
        out[job] = {'runs': len(runs), 'failed': sum(1 for _, c in runs if c != '0'),
                    'median_s': int(statistics.median(ok)) if ok else None, 'max_s': max(ok) if ok else None}
        print(f"  job  {job:40} runs {len(runs):>4}  failed {out[job]['failed']:>3}  "
              f"median {out[job]['median_s']} s  max {out[job]['max_s']} s")
    return out


def bench_storage():
    from sqlalchemy import text
    from api.database import SessionLocal
    db = SessionLocal()
    try:
        rows = db.execute(text("""
            SELECT c.relname,
                   pg_total_relation_size(c.oid) AS total,
                   pg_relation_size(c.oid) AS heap,
                   COALESCE(pg_total_relation_size(NULLIF(c.reltoastrelid, 0)), 0) AS toast,
                   pg_indexes_size(c.oid) AS indexes,
                   s.n_live_tup
            FROM pg_class c JOIN pg_stat_user_tables s ON s.relid = c.oid
            ORDER BY pg_total_relation_size(c.oid) DESC
        """)).fetchall()
        dbsize = db.execute(text("SELECT pg_database_size(current_database())")).scalar()
    finally:
        db.close()
    out = {'database_bytes': dbsize, 'tables': {}}
    for r in rows:
        out['tables'][r[0]] = {'total': r[1], 'heap': r[2], 'toast': r[3], 'indexes': r[4], 'live_rows': r[5]}
    print(f"  storage database {dbsize / 1e9:.1f} GB")
    for name, t in list(out['tables'].items())[:6]:
        print(f"  storage {name:24} total {t['total'] / 1e9:6.2f} GB  heap {t['heap'] / 1e9:6.2f}  "
              f"toast {t['toast'] / 1e9:6.2f}  indexes {t['indexes'] / 1e9:6.2f}  rows {t['live_rows']:,}")
    return out


def main():
    parser = argparse.ArgumentParser(description="VocaRank performance benchmark")
    parser.add_argument('--label', required=True)
    parser.add_argument('--api', default='http://127.0.0.1:8000')
    parser.add_argument('--web', default='http://127.0.0.1:3000')
    parser.add_argument('--repeats', type=int, default=20)
    parser.add_argument('--sections', default='storage,jobs,db,api,web,load')
    args = parser.parse_args()

    running = subprocess.run(['pgrep', '-af', 'scripts.fetch_views|scripts.calculate_|scripts.import_dump'],
                             capture_output=True, text=True).stdout.strip()
    result = {
        'label': args.label,
        'started_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'host': {'cpus': os.cpu_count(), 'platform': platform.platform(),
                 'mem_gb': round(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1e9, 1)},
        'concurrent_jobs': running.splitlines(),
        'repeats': args.repeats,
    }
    if running:
        print(f"NOTE: background jobs running during this benchmark:\n{running}\n")

    sections = args.sections.split(',')
    runners = {
        'storage': bench_storage,
        'jobs': bench_jobs,
        'db': bench_db,
        'api': lambda: bench_api(args.api, args.repeats),
        'web': lambda: bench_web(args.web, max(5, args.repeats // 2)),
        'load': lambda: bench_load(args.api, args.web),
    }
    for sec in sections:
        print(f"[{sec}]")
        t0 = time.perf_counter()
        result[sec] = runners[sec]()
        print(f"  ({time.perf_counter() - t0:.0f} s)")

    result['finished_at'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    out_dir = os.path.join(ROOT, 'docs', 'perf')
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{args.label}.json")
    with open(path, 'w') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(f"Saved {path}")


if __name__ == '__main__':
    main()
