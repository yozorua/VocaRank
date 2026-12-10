"""Phase 2 expand: view_snapshots, the typed and partitioned replacement for daily_snapshots.

daily_snapshots keys rows by a TEXT date, has a redundant index on (date), and is one
36 GB table. view_snapshots has the same rows with a real DATE, is partitioned by month,
and keeps the two indexes the queries use:
  PRIMARY KEY (day, song_id)   rankings: every song on one day
  (song_id, day)               one song's history (chart, ranking-jump backfills)

daily_snapshots stays complete and current until the Phase 2 contract step: the jobs write
both tables, so the frozen ranking reference (which reads daily_snapshots) can keep checking
the new queries. Decision D3 (rows only for songs whose views changed) is not applied here.

Also adds a DEFAULT partition to view_samples and view_snapshots, so a row outside the
pre-created months lands there instead of failing a job.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10
"""
from datetime import date

from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

FIRST_MONTH = date(2026, 2, 1)   # daily_snapshots starts on 2026-02-17
LAST_MONTH = date(2027, 12, 1)


def _months(first, last):
    d = first
    while d <= last:
        nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        yield d, nxt
        d = nxt


def upgrade():
    op.execute("""
        CREATE TABLE view_snapshots (
            day            date    NOT NULL,
            song_id        integer NOT NULL REFERENCES songs (id) ON DELETE CASCADE,
            youtube_views  bigint,
            niconico_views bigint,
            CONSTRAINT pk_view_snapshots PRIMARY KEY (day, song_id)
        ) PARTITION BY RANGE (day)
    """)
    op.execute("CREATE INDEX ix_view_snapshots_song_id_day ON view_snapshots (song_id, day)")
    op.execute("COMMENT ON TABLE view_snapshots IS "
               "'Daily view counts per song, taken after the daily fetch (replaces daily_snapshots)'")
    for start, end in _months(FIRST_MONTH, LAST_MONTH):
        op.execute(f"CREATE TABLE view_snapshots_{start:%Y_%m} PARTITION OF view_snapshots "
                   f"FOR VALUES FROM ('{start}') TO ('{end}')")
    op.execute("CREATE TABLE view_snapshots_default PARTITION OF view_snapshots DEFAULT")
    op.execute("CREATE TABLE view_samples_default PARTITION OF view_samples DEFAULT WITH (fillfactor = 70)")


def downgrade():
    op.execute("DROP TABLE IF EXISTS view_samples_default")
    op.execute("DROP TABLE IF EXISTS view_snapshots")
