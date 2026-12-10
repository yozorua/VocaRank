"""artist_stats: each artist's total song views and song count, precomputed.

Artist search sorted matches by SUM(views) over all of each artist's songs, computed on every
request: ~2 s for "miku" (Hatsune Miku has ~300k songs). The worker job artist-stats
(vocarank/jobs/artist_stats.py) recomputes this table hourly; search reads it.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-10
"""
from alembic import op

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE artist_stats (
            artist_id   integer PRIMARY KEY REFERENCES artists (id) ON DELETE CASCADE,
            total_views bigint  NOT NULL DEFAULT 0,
            song_count  integer NOT NULL DEFAULT 0,
            updated_at  timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("COMMENT ON TABLE artist_stats IS "
               "'Per-artist totals over all linked songs, refreshed hourly by the artist-stats job'")


def downgrade():
    op.execute("DROP TABLE IF EXISTS artist_stats")
