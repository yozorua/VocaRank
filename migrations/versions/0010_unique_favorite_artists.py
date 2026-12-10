"""Unique (user_id, artist_id) on user_favorite_artists, after removing its one duplicate.

The duplicate (ids 255 and 256: user 322, artist 136284, created 7 ms apart on 2026-05-24)
came from a double click racing the API's "already a favorite?" check. The later row (256)
is deleted, as agreed with the owner on 2026-12-10. The API now treats a unique-key
conflict as success (api/routers/favorites.py).

The DELETE is written generally (keep the earliest row of each (user_id, artist_id)) so the
migration is also correct on a copy of the database where the ids differ.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-10
"""
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        DELETE FROM user_favorite_artists f
        USING user_favorite_artists keep
        WHERE keep.user_id = f.user_id AND keep.artist_id = f.artist_id AND keep.id < f.id
    """)
    op.execute("""ALTER TABLE user_favorite_artists ADD CONSTRAINT uq_user_favorite_artists_user_artist
                  UNIQUE (user_id, artist_id)""")


def downgrade():
    # The deleted duplicate is not restored (it was an accidental double insert).
    op.execute("ALTER TABLE user_favorite_artists DROP CONSTRAINT uq_user_favorite_artists_user_artist")
