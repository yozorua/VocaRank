"""Baseline: the production schema as of 2026-12-10, before the re-architecture.

Generated from `pg_dump --schema-only` of production (schema prefixes removed so it can
also be built inside a test schema). Production itself was *stamped* at this revision,
not upgraded: the tables already existed.

Revision ID: 0001
Revises:
Create Date: 2026-12-10
"""
import os

from alembic import op

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

SQL_FILE = os.path.join(os.path.dirname(__file__), '..', 'baseline', '0001_production_schema.sql')


def upgrade():
    with open(SQL_FILE, encoding='utf-8') as f:
        op.get_bind().exec_driver_sql(f.read())


def downgrade():
    raise NotImplementedError("The baseline cannot be downgraded.")
