"""UTC-aware column types for timestamptz/date columns (migration 0009).

The database session time zone is Asia/Taipei, and the code has always worked in UTC
(datetime.utcnow(), naive ISO strings). These types make both directions explicit:
  * writing: a naive datetime or ISO string is taken as UTC (never as Taipei time);
  * reading: values come back in UTC.
UTCTimestampString returns ISO strings, for columns that used to be TEXT, so code and
schemas that treat them as strings keep working; responses now carry '+00:00'.
"""
from datetime import date, datetime, timezone

from sqlalchemy.types import Date, DateTime, TypeDecorator


def to_utc(value):
    """datetime or ISO string -> aware UTC datetime (naive values are taken as UTC)."""
    if value is None:
        return None
    if isinstance(value, str):
        if not value.strip():
            return None
        value = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class UTCDateTime(TypeDecorator):
    """timestamptz <-> aware UTC datetime."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return to_utc(value)

    def process_result_value(self, value, dialect):
        return to_utc(value)


class UTCTimestampString(TypeDecorator):
    """timestamptz <-> ISO string in UTC ('2026-12-10T05:59:51.495197+00:00')."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return to_utc(value)

    def process_result_value(self, value, dialect):
        value = to_utc(value)
        return value.isoformat() if value is not None else None


class DateString(TypeDecorator):
    """date <-> 'YYYY-MM-DD' string."""
    impl = Date
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if isinstance(value, str):
            return date.fromisoformat(value.strip()) if value.strip() else None
        return value

    def process_result_value(self, value, dialect):
        if value is None or isinstance(value, str):   # str: a TEXT column before migration 0009
            return value
        return value.isoformat()
