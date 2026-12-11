# Database

## Schema

The schema is managed by Alembic (`migrations/`); each migration in `migrations/versions/` describes
what it changes and why.

| Table | Description |
|---|---|
| `songs` | VocaDB song metadata, current `youtube_views`/`niconico_views`, primary PV ids, flags (`excluded_from_ranking`, `excluded_manually`, `has_synth_vocalist`, `removed_from_vocadb_at`) |
| `song_pvs` | One row per PV of a song (YouTube, NicoNico, ...), with its view count and offline mark |
| `artists` | VocaDB artist profiles; `artist_type` distinguishes vocalists from producers |
| `artist_stats` | Per-artist total views, song count and active range (refreshed hourly) |
| `song_artists` / `song_tags` | Song credits and VocaDB tag ids |
| `view_snapshots` | Per-song per-day view counts, partitioned by month: the source of gain rankings |
| `view_samples` | Intraday view history for the song charts (one row per song, service and day) |
| `view_adjustments` | Primary-PV switches, subtracted by gain rankings instead of rewriting history |
| `ranking_cache` / `statistic_cache` / `system_cache` | Pre-computed rankings, statistics and network graphs |
| `song_votes` | IP-based mood votes (`joyful`, `depressed`, `love`, `chaos`, `chill`, `emotional`) |
| `song_comments` | User comments on songs |
| `user_favorite_songs` / `user_favorite_artists` | Per-user bookmarks |
| `playlists` / `playlist_songs` / `playlist_favorites` | User-created playlists |
| `official_lives` | Admin-curated concert/event collections |
| `users` / `oauth_accounts` | User accounts (Google OAuth) |
| `announcements` / `roadmap_items` | Site-managed content |
| `reports` / `report_upvotes` | Community bug/feature reports |
| `about_contributors` | Contributors listed on the About page |
| `site_views` | Page visits |
| `job_runs` / `sync_state` | Worker job history and sync checkpoints |

Legacy, until the re-architecture's contract step: `daily_snapshots` (replaced by `view_snapshots`) and
the JSON columns `songs.pv_data`, `youtube_history`, `niconico_history`, `artist_ids`, `tag_ids`. The jobs
still write them; the API no longer reads them.

## Size and Growth

As of 2026-12-10 the database is about 92 GB while the old and new structures coexist (`daily_snapshots`
36 GB, `view_snapshots` 26 GB, `songs` 18 GB, `view_samples` 5 GB). After the contract step it should be
about 40 GB. `view_snapshots` grows by about 1 million rows (~95 MB) a day and `view_samples` by about
20 MB a day; both are partitioned by month, so old months can be archived or dropped cheaply.
The worker job `partitions` (daily, 03:25) keeps the monthly partitions 12 months ahead; a month
without a partition would fill the `*_default` partition, which the job reports as a warning.

Deleting a song or a user removes what belongs to it (votes, comments, favorites, playlists, OAuth
links: `ON DELETE CASCADE`, migration 0015); a user with bug reports can't be deleted until the
reports are handled. `songs.id` and `artists.id` are VocaDB's ids and have no default.

## Backups

`database_backup.sh` creates a `pg_dump` archive and deletes archives older than 7 days:

```bash
./database_backup.sh --daily-dump /path/to/backups
```

Files are named `vocarank_backup_YYYYMMDD.dump`. The worker's `backup` job runs it daily at 04:30
(`vocarank/jobs/schedule.py`).

## PostgreSQL Tuning

Write a drop-in config so the main `postgresql.conf` stays untouched:

```bash
sudo nano /etc/postgresql/16/main/conf.d/vocarank.conf
sudo systemctl restart postgresql
```

**16 GB RAM / SSD:**

```conf
shared_buffers = 4GB
effective_cache_size = 12GB
work_mem = 32MB
maintenance_work_mem = 512MB
wal_buffers = 64MB
max_worker_processes = 8
max_parallel_workers = 4
max_parallel_workers_per_gather = 2
checkpoint_completion_target = 0.9
max_wal_size = 2GB
min_wal_size = 128MB
random_page_cost = 1.1
effective_io_concurrency = 200
```

**64 GB RAM / SSD:**

```conf
shared_buffers = 16GB
effective_cache_size = 48GB
work_mem = 64MB
maintenance_work_mem = 2GB
wal_buffers = 64MB
max_worker_processes = 16
max_parallel_workers = 8
max_parallel_workers_per_gather = 4
checkpoint_completion_target = 0.9
max_wal_size = 4GB
min_wal_size = 256MB
random_page_cost = 1.1
effective_io_concurrency = 200
```

> Set `random_page_cost = 4.0` and `effective_io_concurrency = 1` if using spinning-disk storage.

Verify settings loaded after restart:

```bash
sudo -u postgres psql -c "SHOW shared_buffers; SHOW work_mem; SHOW max_parallel_workers;"
# Connect as the vocarank user (requires -h localhost to force TCP / password auth):
psql -U vocarank -d vocarank -h localhost -c "SHOW shared_buffers;"
```
