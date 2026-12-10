# Performance Baseline: December 2026

Measured 2026-12-10 between 02:40 and 02:52 (Taiwan time), before any re-architecture work and with no background jobs running.
Raw numbers: `docs/perf/baseline-2026-12-10a.json`. Re-run with `python3 -m scripts.benchmark --label <name>`.

Host: 32 CPUs, 62 GB RAM. API: uvicorn, 1 worker. Web: `next start`. Database: PostgreSQL 16 on the same VM.

> **Noise warning:** single-run numbers vary. Between two runs the same night, cached ranking endpoints measured
> 10–56 ms in one and 77–182 ms in the other, and one `artist_search` request hit the 60 s timeout. Compare medians
> across several runs, and repeat the baseline on another day before drawing conclusions about small differences.

## Headline numbers

| What | Today | Notes |
|---|---|---|
| Song page, popular song (API) | **386 ms**, 382 KB response | History arrays sent in full |
| Song page, popular song (web page) | **362 ms**, **1.18 MB** HTML | |
| Song page throughput | **~5 requests/s, at any concurrency** | At 10 concurrent users: 2 s median. The single API process is CPU-bound |
| Big playlist (374 songs) | **5.7 s** API, **5.8 s** page | Slowest page on the site |
| Playlist list | 1.0 s API | |
| Song search / artist search | **0.84 s / 1.1 s** (one artist search timed out at 60 s) | Web search page: 1.1 s |
| Artist songs, Hatsune Miku (`limit=100` / `300`) | **2.2 s / 5.4 s** | "Load more" re-fetches from the start, so each click is slower |
| Artist songs without `limit` | **> 120 s** (timed out) | Unbounded endpoint: anyone can trigger it |
| Cached rankings (daily/weekly/monthly/total) | 77–182 ms | ~110 requests/s; fine |
| Home, ranking, trending pages | 15–35 ms | Served from the Next.js cache; fine |

## Ranking computation (uncached, real ranking code)

| Ranking | Total time | Main query | Data touched |
|---|---|---|---|
| Daily | **4.6 s** | 4.9 s | **3.9M blocks** (all from memory) |
| Weekly | 1.9 s | 0.49 s | 27k blocks |
| Monthly | 1.9 s | 0.49 s | 36k blocks |
| All-time total | 2.2 s | **2.4 ms** | 2k blocks |

- The daily query touches about 100× more data than weekly or monthly. Its query plan is worth investigating; it's a likely quick win.
- For the all-time ranking, nearly all of the 2.2 s happens outside the main query, in follow-up lookups and Python processing.
- Visitors don't feel these costs today, because rankings are cached. The hourly cache job pays them.

## Background jobs (last 30 days, successful runs)

| Job | Median | Max |
|---|---|---|
| `views all` | **3 h 25 min** | 3 h 37 min |
| `views popular` (hourly) | **33 min** | **62 min** (overlaps the next run) |
| `rankings` | 26 s | 26 min |
| `vocaloid-stats` | 10 s | 16 min |

About 120 failed runs per hourly job, mostly during the Dec 4–9 database outage.

## Storage

| Table | Total | Data | TOAST | Indexes |
|---|---|---|---|---|
| `daily_snapshots` | 38.4 GB | 16.3 GB | — | **22.2 GB** |
| `songs` | **23.8 GB** | 0.4 GB | 23.4 GB | 0.05 GB |
| Database | 62.8 GB | | | |

`songs` was 17 GB right after the 2026-12-10 `VACUUM FULL` and grew about 6 GB during the next hourly `popular` run.
Each run rewrites about 33 GB of uncompressed JSON: per-PV history (about 549 KB per popular song) plus the song-level history arrays.

## Findings fed into the plan

1. **Song page:** responses carry the whole view history (hundreds of KB). Phase 2 (`view_samples`) plus sending only what the chart needs.
2. **API throughput is capped at about 5 song pages per second** by one CPU-bound Python process. Smaller payloads fix most of it; more uvicorn workers need a shared cache first (in-process caches today).
3. **Playlists (5.7 s) and search (about 1 s)** are new targets, not yet in the plan. Likely causes: per-song lookups and unindexed text search. Investigate in Phase 2/5.
4. **Unbounded `/artists/{id}/songs`:** add a maximum `limit` and real pagination (offset or cursor) so "load more" fetches only the next page.
5. **Daily ranking (checked 03:55):** not a query problem. There is no `daily_snapshots` row for 2026-12-08 (database outage Dec 4–9), so every song has "no yesterday" and the query checks all 968k songs, keeping only the 14 published since Dec 8. **The live daily ranking shows just 14 songs** until the Dec 10 snapshot exists (after the 08:01 `views all` run). Proposed fix (needs a decision, since it changes ranking behavior): compare against the nearest earlier snapshot when the exact day is missing.
6. **`daily_snapshots` indexes (22 GB) are larger than its data (16 GB):** Phase 2 index cleanup.

## After removing per-PV history (2026-12-10, 03:42)

Same benchmark, after the per-PV `history` arrays were removed from `pv_data` (archived to
`database/archive/`) and `VACUUM FULL` ran. Raw numbers: `docs/perf/after-pvstrip-2026-12-10.json`.

| What | Baseline | After | Change |
|---|---|---|---|
| Big playlist (API / page) | 5.7 s / 5.8 s | **1.18 s / 1.25 s** | ~4.8× faster |
| Playlist list (API) | 1.04 s | **45 ms** | ~23× faster |
| Hatsune Miku artist songs, `limit=100` / `300` | 2.2 s / 5.4 s | **0.55 s / 0.71 s** | 4–8× faster |
| All-time ranking computation | 2.2 s | **0.46 s** | ~4.8× faster |
| Weekly / monthly ranking computation | 1.9 s | **0.50 s** | ~3.8× faster |
| Daily ranking computation | 4.6 s | 4.7 s | unchanged: caused by the missing Dec 8 snapshot, see finding 5 |
| Song search | 0.84 s | 0.57 s | |
| Artist search | 1.1 s | 1.2 s | unchanged (text search) |
| Song page, popular song (API) | 204–386 ms | 192 ms | within noise; still 382 KB of song-level history |
| Song page throughput | ~5 req/s | ~5 req/s | unchanged: song-level history (D1) is the bottleneck |
| `songs` table | 23.8 GB | **9.1 GB** | |
| Database | 62.8 GB | **48.1 GB** | |

Why: every endpoint that lists songs loaded and parsed each song's full `pv_data` just to find the
main video. With per-PV history gone, that's about 0.5 KB per song instead of up to 790 KB.

The two baseline runs differed by up to 3× on small cached endpoints, so only changes well beyond
that (all rows marked faster above) should be read as real. The ranking computation times were
consistent across both baseline runs (2.21–2.23 s for all-time), so those improvements are solid.

## After Phase 2 (2026-12-10 23:18, `docs/perf/after-phase2-2026-12-10b.json`)

Clean run: no job running during the benchmark. Compared with the baseline (median ms):

| Endpoint | Baseline | After Phase 2 | |
|---|---|---|---|
| Artist search ("miku") | 1,127 | 14 | 83x |
| Artist page (Hatsune Miku) | 248 | 6 | 43x |
| Playlist list | 1,042 | 46 | 23x |
| Song search | 838 | 47 | 18x |
| Big playlist (374 songs) | 5,685 | 429 | 13x |
| Hatsune Miku songs, page 3 | 5,423 | 811 | 6.7x |
| Weekly / monthly / all-time ranking (cached) | 162–182 | 52–56 | ~3x |
| Song page, popular song | 387 | 219 | 1.8x |
| Web: search page | 1,115 | 190 | 5.9x |
| Web: big playlist page | 5,833 | 551 | 10.6x |

Not comparable: the baseline's daily ranking returned only 14 songs (missing 2026-12-08 snapshot,
10 KB), now 100 songs (112 KB). That is why `rankings_daily` and its load test (113 → 16.5 req/s)
look slower: each cached request now validates 100 songs through the response model (~55 ms, the
same cost as weekly/monthly). Serving the cached JSON without re-validating it would remove most of
that. The home page (43 ms vs 35 ms) shows the same effect. The weekly gain query (3.5 s) is slow
because its past day (2026-12-03) has no snapshot; it recovers on 2026-12-16.

Storage: the database is 92 GB (62.8 GB in the baseline) while the old and new structures coexist;
dropping the old columns and `daily_snapshots` in the contract step brings it to about 40 GB.
