"""songs.has_synth_vocalist: precomputed vocaloid-only filter for rankings.

The vocaloid-only ranking filter used to be an EXISTS over song_artists JOIN artists for
every candidate song. The planner underestimates how many songs pass it (about 93% do) by
4-5x, and then sometimes applies it to all ~930k songs before sorting (3-4 s instead of
0.6 s). A column on songs is cheap to check and has its own statistics.

Adding a NOT NULL column with a constant default only changes the catalog (no table
rewrite). The values are filled afterwards by vocarank.catalog.refresh_synth_vocalist_flags
(run by scripts/import_dump.py after every import).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-10
"""
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE songs ADD COLUMN has_synth_vocalist boolean NOT NULL DEFAULT false")
    op.execute("COMMENT ON COLUMN songs.has_synth_vocalist IS "
               "'Has an artist whose type is in vocarank.synth.RANKING_SYNTH_TYPES "
               "(kept current by vocarank.catalog.refresh_synth_vocalist_flags)'")


def downgrade():
    op.execute("ALTER TABLE songs DROP COLUMN IF EXISTS has_synth_vocalist")
