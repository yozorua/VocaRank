"""Foreign-key delete rules, CHECK constraints on app-owned values, unused indexes and sequences.

* Foreign keys to songs and users get ON DELETE rules, so deleting a song or a user removes what
  belongs to it (votes, comments, favorites, OAuth links, playlists) instead of failing.
  The introduction editor of a song or artist is set to NULL. reports.user_id is NOT NULL and
  keeps the default rule (a user with reports can't be deleted until the reports are handled).
* CHECK constraints on values the website itself defines (moods, playlist visibility, report type
  and status). VocaDB's own values (song_type, artist_type) get none: a new VocaDB type would
  make the import fail.
* Drops ix_songs_original_song_id (never used) and the user_id indexes of the favorites tables
  (the unique (user_id, ...) indexes cover them).
* songs.id and artists.id are VocaDB's ids: their sequences were never used.

Every step commits on its own (autocommit), so the full-table checks (VALIDATE) run without
the lock that blocks the website, and every step is skipped if already done: if a lock timeout
stops the migration halfway, run it again.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-11
"""
from alembic import op
from sqlalchemy import text

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None

# (table, constraint, column, referenced table, ON DELETE rule)
FOREIGN_KEYS = [
    ('song_votes', 'song_votes_song_id_fkey', 'song_id', 'songs', 'CASCADE'),
    ('song_comments', 'song_comments_song_id_fkey', 'song_id', 'songs', 'CASCADE'),
    ('song_comments', 'song_comments_user_id_fkey', 'user_id', 'users', 'CASCADE'),
    ('user_favorite_songs', 'user_favorite_songs_song_id_fkey', 'song_id', 'songs', 'CASCADE'),
    ('user_favorite_songs', 'user_favorite_songs_user_id_fkey', 'user_id', 'users', 'CASCADE'),
    ('user_favorite_artists', 'user_favorite_artists_user_id_fkey', 'user_id', 'users', 'CASCADE'),
    ('oauth_accounts', 'oauth_accounts_user_id_fkey', 'user_id', 'users', 'CASCADE'),
    ('playlists', 'playlists_user_id_fkey', 'user_id', 'users', 'CASCADE'),
    ('playlist_songs', 'playlist_songs_playlist_id_fkey', 'playlist_id', 'playlists', 'CASCADE'),
    ('playlist_favorites', 'playlist_favorites_playlist_id_fkey', 'playlist_id', 'playlists', 'CASCADE'),
    ('playlist_favorites', 'playlist_favorites_user_id_fkey', 'user_id', 'users', 'CASCADE'),
    ('report_upvotes', 'report_upvotes_user_id_fkey', 'user_id', 'users', 'CASCADE'),
    ('songs', 'songs_introduction_editor_id_fkey', 'introduction_editor_id', 'users', 'SET NULL'),
    ('artists', 'artists_introduction_editor_id_fkey', 'introduction_editor_id', 'users', 'SET NULL'),
]
DELETE_RULE_CODE = {'CASCADE': 'c', 'SET NULL': 'n', 'NO ACTION': 'a'}

# (table, constraint, condition) — the values the API accepts (api/routers/votes.py, playlists.py, about.py)
CHECKS = [
    ('song_votes', 'ck_song_votes_vote_type',
     "vote_type IN ('joyful', 'depressed', 'love', 'chaos', 'chill', 'emotional')"),
    ('playlists', 'ck_playlists_is_public', 'is_public IN (0, 1)'),
    ('reports', 'ck_reports_report_type', "report_type IN ('bug', 'feature')"),
    ('reports', 'ck_reports_status', "status IN ('open', 'resolved', 'closed')"),
]

# (index, table, definition for the downgrade)
INDEXES = [
    ('ix_songs_original_song_id', 'songs', 'songs (original_song_id)'),
    ('ix_user_favorite_songs_user_id', 'user_favorite_songs', 'user_favorite_songs (user_id)'),
    ('ix_user_favorite_artists_user_id', 'user_favorite_artists', 'user_favorite_artists (user_id)'),
]


def _scalar(sql, **params):
    return op.get_bind().execute(text(sql), params).scalar()


def _delete_rule(constraint):
    return _scalar("SELECT confdeltype FROM pg_constraint WHERE conname = :c", c=constraint)


def _set_delete_rule(table, constraint, column, ref, rule):
    if _delete_rule(constraint) == DELETE_RULE_CODE[rule]:
        return
    on_delete = '' if rule == 'NO ACTION' else f' ON DELETE {rule}'
    # One statement: the old constraint is never missing. NOT VALID skips the table scan here;
    # VALIDATE then checks the rows with a lock that doesn't block reads or writes.
    op.execute(f"ALTER TABLE {table} DROP CONSTRAINT {constraint}, "
               f"ADD CONSTRAINT {constraint} FOREIGN KEY ({column}) REFERENCES {ref} (id){on_delete} NOT VALID")
    op.execute(f"ALTER TABLE {table} VALIDATE CONSTRAINT {constraint}")


def upgrade():
    with op.get_context().autocommit_block():
        for table, constraint, column, ref, rule in FOREIGN_KEYS:
            _set_delete_rule(table, constraint, column, ref, rule)

        for table, constraint, condition in CHECKS:
            if not _scalar("SELECT 1 FROM pg_constraint WHERE conname = :c", c=constraint):
                op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {constraint} CHECK ({condition}) NOT VALID")
                op.execute(f"ALTER TABLE {table} VALIDATE CONSTRAINT {constraint}")

        for index, _table, _definition in INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {index}")

        for table in ('songs', 'artists'):
            op.execute(f"ALTER TABLE {table} ALTER COLUMN id DROP DEFAULT")
            op.execute(f"DROP SEQUENCE IF EXISTS {table}_id_seq")


def downgrade():
    with op.get_context().autocommit_block():
        for table in ('songs', 'artists'):
            op.execute(f"CREATE SEQUENCE IF NOT EXISTS {table}_id_seq OWNED BY {table}.id")
            op.execute(f"SELECT setval('{table}_id_seq', COALESCE((SELECT MAX(id) FROM {table}), 0) + 1, false)")
            op.execute(f"ALTER TABLE {table} ALTER COLUMN id SET DEFAULT nextval('{table}_id_seq')")

        for index, _table, definition in INDEXES:
            op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {index} ON {definition}")

        for table, constraint, _condition in CHECKS:
            op.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {constraint}")

        for table, constraint, column, ref, _rule in FOREIGN_KEYS:
            _set_delete_rule(table, constraint, column, ref, 'NO ACTION')
