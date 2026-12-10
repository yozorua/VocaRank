"""The job schedule (replaces the crontab). Times are Asia/Taipei.

Each job runs as a subprocess from the repo root, so the existing scripts run unchanged and a
crash or a memory leak in one job can't take the worker down.
"""
from dataclasses import dataclass, field
from typing import List

from vocarank.jobs.cron import CronSchedule

PY = ['/usr/bin/python3', '-u', '-m']


@dataclass(frozen=True)
class Job:
    name: str
    cron: str
    command: List[str]
    timeout_s: int                      # killed after this long (a hung job never blocks the next runs)
    enabled: bool = True
    note: str = ''
    schedule: CronSchedule = field(init=False, compare=False, repr=False)

    def __post_init__(self):
        object.__setattr__(self, 'schedule', CronSchedule(self.cron))


JOBS = [
    Job('views-all', '1 8 * * *', PY + ['scripts.fetch_views', '--mode', 'all'], 4 * 3600,
        note='All songs, then the daily snapshot (00:01 UTC)'),
    Job('views-popular', '0 0-7,10-23 * * *', PY + ['scripts.fetch_views', '--mode', 'popular'], 55 * 60,
        note='Popular and recent songs, hourly (not during the daily run)'),
    Job('rankings', '10 * * * *', PY + ['scripts.calculate_rankings_cache'], 30 * 60,
        note='Pre-computed rankings (ranking_cache)'),
    Job('artist-stats', '15 * * * *', PY + ['vocarank.jobs.artist_stats'], 20 * 60,
        note='Per-artist total views and song count (artist_stats), for artist search'),
    Job('vocaloid-stats', '20 0 * * *', PY + ['scripts.calculate_vocaloid_stats_cache'], 60 * 60,
        note='Statistics pages cache (statistic_cache)'),
    Job('network-graph', '40 0 * * *', PY + ['scripts.calculate_network_graph'], 60 * 60,
        note='Producer and vocalist collaboration graphs (system_cache); it used to be run by hand only'),
    Job('partitions', '25 3 * * *', PY + ['vocarank.jobs.partitions'], 10 * 60,
        note='Creates the next months of view_snapshots / view_samples partitions (12 months ahead)'),
    Job('backup', '30 4 * * *',
        ['/home/yozorua/VocaRank/database_backup.sh', '--daily-dump', '/home/yozorua/VocaRank/database/backups'],
        3 * 3600, note='pg_dump, keeps 7 days'),
    Job('vocadb-sync', '40 * * * *', PY + ['vocarank.sources.vocadb.sync'], 45 * 60, enabled=False,
        note='Polite VocaDB API sync: enable only after VocaDB lifts the block (also needs VOCADB_API_ENABLED)'),
    Job('import-dump', '0 5 * * *', PY + ['scripts.import_dump', '--download', '--only-if-new'], 2 * 3600,
        enabled=False, note='VocaDB dump: disabled until the dump URL works again (404 on 2026-12-10)'),
]

JOBS_BY_NAME = {job.name: job for job in JOBS}
