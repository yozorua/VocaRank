"""songs.excluded_manually: the owner's hand-made ranking exclusions, kept apart from automatic ones.

songs.excluded_from_ranking is what the rankings filter on. It is set by hand (songs whose
views don't represent the Vocaloid version, e.g. 917148, 631925) and, since the dump import,
also automatically for songs removed from VocaDB. When a removed song came back, the import
cleared excluded_from_ranking, which would also have cleared a hand-made exclusion.

excluded_manually records only the hand-made decision. The import now restores
excluded_from_ranking = excluded_manually instead of false, and never changes
excluded_manually. Rankings are unchanged: they still filter on excluded_from_ranking.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-10
"""
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE songs ADD COLUMN excluded_manually boolean NOT NULL DEFAULT false")
    op.execute("COMMENT ON COLUMN songs.excluded_manually IS "
               "'Excluded from rankings by hand. Automatic jobs never change it; "
               "excluded_from_ranking = excluded_manually OR removed from VocaDB'")


def downgrade():
    op.execute("ALTER TABLE songs DROP COLUMN IF EXISTS excluded_manually")
