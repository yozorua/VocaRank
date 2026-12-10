"""Phase 2 step 6: songs indexes, built and dropped CONCURRENTLY (no lock on songs).

  * ADD  ix_songs_original_song_id: the song page looks up the original of covers/remixes
  * DROP idx_songs_publish_date: idx_songs_publish_date_type (publish_date, song_type) covers it

CONCURRENTLY cannot run inside a transaction, hence the autocommit block. If a concurrent
build fails it leaves an INVALID index; the IF NOT EXISTS / IF EXISTS forms make a rerun safe
after dropping it.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-10
"""
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    with op.get_context().autocommit_block():
        op.execute("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_songs_original_song_id ON songs (original_song_id)")
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS idx_songs_publish_date")


def downgrade():
    with op.get_context().autocommit_block():
        op.execute("CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_songs_publish_date ON songs (publish_date)")
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_songs_original_song_id")
