"""Phase 2 step 6: real timestamptz/date types on the small tables.

Every value here was written in UTC (datetime.utcnow() or datetime.now(pytz.utc)), but in
three different shapes. The database time zone is Asia/Taipei, so a naive value must be
converted explicitly AT TIME ZONE 'UTC' (a plain ::timestamptz cast would read it as Taipei
time and shift it by 8 hours):
  * text with an offset ('...+00:00')       -> c::timestamptz
  * text without an offset (utcnow strings) -> c::timestamp AT TIME ZONE 'UTC'
  * timestamp without time zone             -> c AT TIME ZONE 'UTC'
  * roadmap_items.event_date 'YYYY-MM-DD'   -> date
All tables are small (site_views, the largest, has ~50k rows), so each ALTER takes well
under a second. songs/artists text timestamps are not touched here (large tables; their
sync columns are replaced in the contract step).

The API keeps returning strings: api/models.py maps these columns to UTC-aware types
(api/types.py), so responses gain an explicit '+00:00'.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-10
"""
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

TEXT_WITH_OFFSET = [
    ('site_views', 'created_at'), ('song_comments', 'created_at'), ('song_comments', 'updated_at'),
    ('ranking_cache', 'updated_at'), ('statistic_cache', 'updated_at'),
]
TEXT_NAIVE_UTC = [
    ('official_lives', 'created_at'), ('playlist_songs', 'added_at'), ('playlists', 'created_at'),
    ('playlists', 'updated_at'), ('song_votes', 'created_at'), ('user_favorite_artists', 'created_at'),
    ('user_favorite_songs', 'created_at'), ('users', 'created_at'), ('users', 'last_login'),
]
TIMESTAMP_NAIVE_UTC = [
    ('about_contributors', 'created_at'), ('announcements', 'created_at'), ('announcements', 'updated_at'),
    ('report_upvotes', 'created_at'), ('reports', 'created_at'), ('roadmap_items', 'created_at'),
]


def upgrade():
    for table, col in TEXT_WITH_OFFSET:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} TYPE timestamptz USING NULLIF({col}, '')::timestamptz")
    for table, col in TEXT_NAIVE_UTC:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} TYPE timestamptz "
                   f"USING NULLIF({col}, '')::timestamp AT TIME ZONE 'UTC'")
    for table, col in TIMESTAMP_NAIVE_UTC:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} DROP DEFAULT")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} TYPE timestamptz USING {col} AT TIME ZONE 'UTC'")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} SET DEFAULT now()")
    op.execute("ALTER TABLE roadmap_items ALTER COLUMN event_date TYPE date USING NULLIF(event_date, '')::date")


def downgrade():
    op.execute("ALTER TABLE roadmap_items ALTER COLUMN event_date TYPE varchar(20) USING to_char(event_date, 'YYYY-MM-DD')")
    for table, col in TIMESTAMP_NAIVE_UTC:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} DROP DEFAULT")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} TYPE timestamp USING {col} AT TIME ZONE 'UTC'")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} SET DEFAULT now()")
    for table, col in TEXT_NAIVE_UTC:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} TYPE varchar "
                   f"USING to_char({col} AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US')")
    for table, col in TEXT_WITH_OFFSET:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN {col} TYPE varchar "
                   f"USING to_char({col} AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US') || '+00:00'")
