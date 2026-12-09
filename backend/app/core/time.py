"""Explicit business-time and source-local timestamp helpers."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

BUSINESS_TIMEZONE_NAME = "Asia/Kolkata"
BUSINESS_TIMEZONE = ZoneInfo(BUSINESS_TIMEZONE_NAME)


def business_date_utc_bounds(
    start_date: date, end_date_exclusive: date
) -> tuple[datetime, datetime]:
    """Convert a half-open range of India business dates into UTC instants."""
    if end_date_exclusive <= start_date:
        raise ValueError("end_date_exclusive must be after start_date")
    start_local = datetime.combine(start_date, time.min, tzinfo=BUSINESS_TIMEZONE)
    end_local = datetime.combine(end_date_exclusive, time.min, tzinfo=BUSINESS_TIMEZONE)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def parse_source_local_datetime(value: str) -> datetime:
    """Parse a naive source timestamp without silently assigning a timezone."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        raise ValueError("This source adapter expects the documented naive timestamp format.")
    return parsed


def source_local_date_bounds(
    start_date: date, end_date_exclusive: date
) -> tuple[datetime, datetime]:
    """Build naive half-open bounds for a source whose timezone is unspecified."""
    if end_date_exclusive <= start_date:
        raise ValueError("end_date_exclusive must be after start_date")
    return (
        datetime.combine(start_date, time.min),
        datetime.combine(end_date_exclusive, time.min),
    )


def next_business_date(day: date) -> date:
    """Return the next local calendar date; never add 24 hours to a UTC instant."""
    return day + timedelta(days=1)
