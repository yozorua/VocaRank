"""
Shared fixtures. Tests read the database named by DATABASE_URL in .env, through a READ ONLY
session: they never write. (Until a disposable test database exists, that is production.)
"""
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)


@pytest.fixture(scope='session')
def db():
    from sqlalchemy import text
    from api.database import SessionLocal
    session = SessionLocal()
    try:
        session.execute(text("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"))
        session.execute(text("SET statement_timeout = '120s'"))
        session.commit()
    except Exception as e:  # database unreachable
        session.close()
        pytest.skip(f"database not available: {e}")
    yield session
    session.rollback()
    session.close()
