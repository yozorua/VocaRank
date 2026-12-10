"""artist_stats.first_song_date / last_song_date: the artist page's active range, precomputed.

The artist page computed MIN/MAX(songs.publish_date) over all of the artist's songs on every
request (~0.5 s for Hatsune Miku). The artist-stats job now stores them with the other totals.
Kept as text, like songs.publish_date (the API returns the stored strings).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-10
"""
from alembic import op

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE artist_stats ADD COLUMN first_song_date text, ADD COLUMN last_song_date text")


def downgrade():
    op.execute("ALTER TABLE artist_stats DROP COLUMN IF EXISTS last_song_date, DROP COLUMN IF EXISTS first_song_date")
