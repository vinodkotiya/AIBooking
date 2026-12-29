"""Time utilities: IANA validation and local <-> UTC conversion."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc


def is_valid_timezone(name: object) -> bool:
    """True if ``name`` is a valid IANA timezone identifier."""
    if not isinstance(name, str) or not name.strip() or name != name.strip():
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return False
    return True


def get_zone(name: str) -> ZoneInfo:
    """Return the ZoneInfo for ``name`` or raise ValueError if invalid."""
    if not is_valid_timezone(name):
        raise ValueError(f"Invalid IANA timezone: {name!r}")
    return ZoneInfo(name)


def local_exists(local_date: date, local_time: time, tz: ZoneInfo) -> bool:
    """False when the wall-clock time falls in a DST spring-forward gap."""
    naive = datetime.combine(local_date, local_time.replace(tzinfo=None))
    aware = naive.replace(tzinfo=tz, fold=0)
    back = aware.astimezone(UTC).astimezone(tz)
    return back.replace(tzinfo=None) == naive


def local_to_utc(local_date: date, local_time: time, tz: ZoneInfo) -> datetime | None:
    """Convert a local wall-clock date/time to an aware UTC datetime.

    Returns None for nonexistent local times (DST gap). Ambiguous times
    (fall-back overlap) resolve with fold=0, the first occurrence.
    """
    naive = datetime.combine(local_date, local_time.replace(tzinfo=None))
    aware = naive.replace(tzinfo=tz, fold=0)
    utc_dt = aware.astimezone(UTC)
    if utc_dt.astimezone(tz).replace(tzinfo=None) != naive:
        return None
    return utc_dt


def ensure_utc(dt: datetime) -> datetime:
    """Return an aware UTC datetime. Naive values are assumed to be UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def utc_to_local(dt: datetime, tz: ZoneInfo) -> datetime:
    """Convert a UTC (or aware, or naive-as-UTC) datetime to the tenant zone."""
    return ensure_utc(dt).astimezone(tz)


def to_local_iso(dt: datetime, tz: ZoneInfo) -> str:
    """ISO 8601 string in the tenant zone including the UTC offset."""
    return utc_to_local(dt, tz).isoformat()


def utc_now() -> datetime:
    return datetime.now(UTC)
