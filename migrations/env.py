"""
Alembic environment for VocaRank.

Safety rules (see docs/rearchitecture-plan.md):
  * Every migration runs with lock_timeout = 5s. A migration that waits for a lock on a busy
    table would queue every website query behind it (this took the site down on 2026-12-10).
    If a migration fails with a lock timeout, just run it again a little later.
  * `-x db=test` runs against the disposable vocarank_test database (TEST_DATABASE_URL).
  * `-x schema=<name>` runs migrations inside an isolated schema, for testing on a copy.
"""
import re
from logging.config import fileConfig

from alembic import context

from vocarank import config as vr_config
from sqlalchemy import create_engine, text

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

x_args = context.get_x_argument(as_dictionary=True)
# -x db=test targets the disposable vocarank_test database instead of production.
DATABASE_URL = vr_config.TEST_DATABASE_URL if x_args.get('db') == 'test' else vr_config.DATABASE_URL
SCHEMA = x_args.get('schema')
LOCK_TIMEOUT = x_args.get('lock_timeout', '5s')
if SCHEMA and not re.fullmatch(r'[a-z_][a-z0-9_]*', SCHEMA):
    raise ValueError(f"invalid schema name: {SCHEMA!r}")

# No autogenerate yet: models will be pointed at here once api/models.py matches the database.
target_metadata = None


def run_migrations_offline():
    context.configure(url=DATABASE_URL, target_metadata=target_metadata, literal_binds=True,
                      version_table_schema=SCHEMA)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    engine = create_engine(DATABASE_URL)
    with engine.connect() as conn:
        conn.execute(text(f"SET lock_timeout = '{LOCK_TIMEOUT}'"))
        if SCHEMA:
            conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
            conn.execute(text(f'SET search_path TO "{SCHEMA}"'))
        conn.commit()
        context.configure(connection=conn, target_metadata=target_metadata, version_table_schema=SCHEMA)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
