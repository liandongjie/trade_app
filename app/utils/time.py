from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def utc_now() -> datetime:
    return datetime.now(UTC)


def business_timezone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def to_business_iso(value: datetime | None, timezone_name: str) -> str | None:
    if value is None:
        return None
    return ensure_utc(value).astimezone(business_timezone(timezone_name)).isoformat()


def business_day_utc_range(
    timezone_name: str, *, reference: datetime | None = None
) -> tuple[datetime, datetime]:
    zone = business_timezone(timezone_name)
    current = (reference or utc_now()).astimezone(zone)
    start = datetime.combine(current.date(), time.min, tzinfo=zone)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def business_datetime_for_date(
    day: date, hour: int, minute: int, timezone_name: str
) -> datetime:
    local = datetime.combine(day, time(hour, minute), tzinfo=business_timezone(timezone_name))
    return local.astimezone(UTC)

