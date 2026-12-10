"""Trigram indexes for name search (pg_trgm), built CONCURRENTLY.

Song and artist search use `name ILIKE '%keyword%'` on several name columns, which scanned
the whole songs table (~0.7 s per search). A GIN trigram index per column lets PostgreSQL
answer each ILIKE from the index and combine them with a BitmapOr. The database ctype is
en_US.UTF-8, so pg_trgm also splits Japanese titles into trigrams. Keywords shorter than three
characters have no trigrams to look up and still fall back to a scan.

pg_trgm is a trusted extension: the database owner can create it.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-10
"""
from alembic import op

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

INDEXES = [
    ('ix_songs_name_english_trgm', 'songs', 'name_english'),
    ('ix_songs_name_japanese_trgm', 'songs', 'name_japanese'),
    ('ix_songs_name_romaji_trgm', 'songs', 'name_romaji'),
    ('ix_artists_name_default_trgm', 'artists', 'name_default'),
    ('ix_artists_name_english_trgm', 'artists', 'name_english'),
    ('ix_artists_name_japanese_trgm', 'artists', 'name_japanese'),
    ('ix_artists_name_romaji_trgm', 'artists', 'name_romaji'),
]


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    with op.get_context().autocommit_block():
        for name, table, column in INDEXES:
            op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {table} USING gin ({column} gin_trgm_ops)")


def downgrade():
    with op.get_context().autocommit_block():
        for name, _, _ in INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
