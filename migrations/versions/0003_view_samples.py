"""Phase 2 expand: view_samples, the intraday view history (decision D1, layout B).

One row per (song, service, UTC day) holding that day's points as parallel arrays:
  sample_secs[i]  seconds since 00:00 UTC of `day`
  views[i]        view count at that moment
Replaces songs.youtube_history / songs.niconico_history (JSON arrays that grew on every
fetch). An hourly fetch appends one element to one small row (at most ~24 points, a few
hundred bytes, never TOASTed), so updates can't bloat the table the way the JSON did.

Partitioned by month on `day`, so old months can later be archived or dropped cheaply
if hourly detail is ever cut back. Partitions exist through 2027-12; the jobs (Phase 3)
create future months ahead of time.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-10
"""
from datetime import date

from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

FIRST_MONTH = date(2026, 2, 1)   # history starts on 2026-02-17
LAST_MONTH = date(2027, 12, 1)


def _months(first, last):
    d = first
    while d <= last:
        nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        yield d, nxt
        d = nxt


def upgrade():
    op.execute("""
        CREATE TABLE view_samples (
            song_id     integer  NOT NULL,
            service     text     NOT NULL CHECK (service IN ('Youtube', 'NicoNicoDouga')),
            day         date     NOT NULL,
            sample_secs integer[] NOT NULL,
            views       bigint[]  NOT NULL,
            CONSTRAINT pk_view_samples PRIMARY KEY (song_id, service, day),
            CONSTRAINT ck_view_samples_same_length
                CHECK (cardinality(sample_secs) = cardinality(views))
        ) PARTITION BY RANGE (day)
    """)
    op.execute("COMMENT ON TABLE view_samples IS "
               "'Intraday view history: one row per song, service and UTC day; "
               "points as parallel arrays (replaces songs.*_history)'")
    op.execute("COMMENT ON COLUMN view_samples.sample_secs IS 'Seconds since 00:00 UTC of day'")
    for start, end in _months(FIRST_MONTH, LAST_MONTH):
        name = f"view_samples_{start:%Y_%m}"
        # Rows grow by one element per hourly update: leave room so updates stay on the same page.
        op.execute(f"CREATE TABLE {name} PARTITION OF view_samples "
                   f"FOR VALUES FROM ('{start}') TO ('{end}') WITH (fillfactor = 70)")
    # No foreign key to songs (it would make every hourly append check songs);
    # rows of deleted songs are removed by the job that deletes songs.


def downgrade():
    op.execute("DROP TABLE IF EXISTS view_samples")
