"""Phase 2 step 6: missing constraints and indexes on the small tables (no data is changed).

Checked on production before writing (2026-12-10): no orphans and no duplicates for any
constraint added here.
  * playlist_songs.song_id      -> songs(id)    ON DELETE CASCADE (a deleted song leaves its playlists)
  * user_favorite_artists.artist_id -> artists(id) ON DELETE CASCADE
  * UNIQUE oauth_accounts (provider, provider_account_id): one Google account, one user
  * UNIQUE song_votes (song_id, ip_address): the "one vote per IP per song" rule, enforced
    by the database instead of only by api/routers/votes.py; it also serves the vote lookups,
    so ix_song_votes_song_id is dropped
  * UNIQUE user_favorite_songs (user_id, song_id)
  * Indexes on foreign keys that had none: playlist_songs(song_id), playlist_favorites(user_id),
    report_upvotes(user_id)
  * Dropped: ix_users_id, ix_playlists_id, ix_official_lives_id (copies of the primary keys)
Not done here (needs the owner's decision first): user_favorite_artists has 1 duplicate row,
so its unique key waits.

Foreign keys are added NOT VALID and then validated, so songs/artists are locked only briefly.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-10
"""
from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE playlist_songs ADD CONSTRAINT fk_playlist_songs_song_id
                  FOREIGN KEY (song_id) REFERENCES songs (id) ON DELETE CASCADE NOT VALID""")
    op.execute("ALTER TABLE playlist_songs VALIDATE CONSTRAINT fk_playlist_songs_song_id")
    op.execute("""ALTER TABLE user_favorite_artists ADD CONSTRAINT fk_user_favorite_artists_artist_id
                  FOREIGN KEY (artist_id) REFERENCES artists (id) ON DELETE CASCADE NOT VALID""")
    op.execute("ALTER TABLE user_favorite_artists VALIDATE CONSTRAINT fk_user_favorite_artists_artist_id")

    op.execute("""ALTER TABLE oauth_accounts ADD CONSTRAINT uq_oauth_accounts_provider_account
                  UNIQUE (provider, provider_account_id)""")
    op.execute("ALTER TABLE song_votes ADD CONSTRAINT uq_song_votes_song_ip UNIQUE (song_id, ip_address)")
    op.execute("DROP INDEX ix_song_votes_song_id")
    op.execute("ALTER TABLE user_favorite_songs ADD CONSTRAINT uq_user_favorite_songs_user_song UNIQUE (user_id, song_id)")

    op.execute("CREATE INDEX ix_playlist_songs_song_id ON playlist_songs (song_id)")
    op.execute("CREATE INDEX ix_playlist_favorites_user_id ON playlist_favorites (user_id)")
    op.execute("CREATE INDEX ix_report_upvotes_user_id ON report_upvotes (user_id)")

    op.execute("DROP INDEX ix_users_id")
    op.execute("DROP INDEX ix_playlists_id")
    op.execute("DROP INDEX ix_official_lives_id")


def downgrade():
    op.execute("CREATE INDEX ix_official_lives_id ON official_lives (id)")
    op.execute("CREATE INDEX ix_playlists_id ON playlists (id)")
    op.execute("CREATE INDEX ix_users_id ON users (id)")
    op.execute("DROP INDEX ix_report_upvotes_user_id")
    op.execute("DROP INDEX ix_playlist_favorites_user_id")
    op.execute("DROP INDEX ix_playlist_songs_song_id")
    op.execute("ALTER TABLE user_favorite_songs DROP CONSTRAINT uq_user_favorite_songs_user_song")
    op.execute("CREATE INDEX ix_song_votes_song_id ON song_votes (song_id)")
    op.execute("ALTER TABLE song_votes DROP CONSTRAINT uq_song_votes_song_ip")
    op.execute("ALTER TABLE oauth_accounts DROP CONSTRAINT uq_oauth_accounts_provider_account")
    op.execute("ALTER TABLE user_favorite_artists DROP CONSTRAINT fk_user_favorite_artists_artist_id")
    op.execute("ALTER TABLE playlist_songs DROP CONSTRAINT fk_playlist_songs_song_id")
