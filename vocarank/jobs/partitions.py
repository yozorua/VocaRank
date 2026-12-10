"""Create the monthly partitions of view_snapshots and view_samples ahead of time. Worker job partitions.

    python3 -m vocarank.jobs.partitions

Both tables are partitioned by month on `day` (migrations 0003 and 0004). A row for a month that
has no partition lands in the *_default partition, and a partition can't be created later for a
month that already has rows there; so this keeps MONTHS_AHEAD months ready. It runs daily and
does nothing on most days; a failure shows up in job_runs well before the partitions run out.
"""
import datetime
from typing import Iterator, List, Optional, Tuple

from vocarank.db import get_db_connection
from vocarank.log import log_message

MONTHS_AHEAD = 12
# table -> storage options (view_samples rows grow by one point an hour: leave room on the page)
TABLES = {'view_snapshots': '', 'view_samples': ' WITH (fillfactor = 70)'}


def months(first: datetime.date, count: int) -> Iterator[Tuple[datetime.date, datetime.date]]:
    """(start, end) of `count` months from the month of `first`."""
    d = first.replace(day=1)
    for _ in range(count):
        nxt = datetime.date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        yield d, nxt
        d = nxt


def ensure_partitions(conn, today: Optional[datetime.date] = None) -> List[str]:
    """Create the missing partitions from this month to MONTHS_AHEAD months ahead; returns their names."""
    created = []
    with conn.cursor() as cur:
        cur.execute("SET lock_timeout = '5s'")   # never queue the website behind a lock on the parent
        for table, options in TABLES.items():
            cur.execute("SELECT count(*) FROM " + table + "_default")
            stray = cur.fetchone()[0]
            if stray:
                log_message("WARNING", f"{table}_default holds {stray} rows: a month had no partition")
            for start, end in months(today or datetime.date.today(), MONTHS_AHEAD + 1):
                name = f"{table}_{start:%Y_%m}"
                cur.execute("SELECT to_regclass(%s)", (name,))
                if cur.fetchone()[0]:
                    continue
                cur.execute(f"CREATE TABLE {name} PARTITION OF {table} "
                            f"FOR VALUES FROM ('{start.isoformat()}') TO ('{end.isoformat()}'){options}")
                conn.commit()
                created.append(name)
    conn.commit()
    return created


def main():
    conn = get_db_connection()
    try:
        created = ensure_partitions(conn)
        log_message("SUCCESS", f"partitions: created {', '.join(created)}" if created
                    else f"partitions: all exist through {MONTHS_AHEAD} months ahead")
    finally:
        conn.close()


if __name__ == '__main__':
    main()
