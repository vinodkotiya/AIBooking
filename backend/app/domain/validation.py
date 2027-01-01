"""Pure validation rules shared by the domain models. Each function raises ValueError."""
from __future__ import annotations

import re
from datetime import time
from decimal import Decimal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ALLOWED_DURATIONS = frozenset({15, 30, 45, 60, 90, 120})
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def validate_slug(slug: str) -> str:
    if not isinstance(slug, str) or not SLUG_PATTERN.fullmatch(slug):
        raise ValueError("tenant_slug must be lowercase letters, digits and single hyphens")
    return slug


def validate_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError, TypeError):
        raise ValueError(f"invalid IANA timezone: {name!r}")
    return name


def validate_durations(durations: list[int]) -> list[int]:
    if not durations:
        raise ValueError("at least one duration is required")
    bad = [d for d in durations if d not in ALLOWED_DURATIONS]
    if bad:
        raise ValueError("durations must each be one of 15, 30, 45, 60, 90, 120")
    return durations


def validate_non_negative(value: Decimal | int, field: str) -> None:
    if value < 0:
        raise ValueError(f"{field} must not be negative")


def is_https_url(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.netloc)


def validate_logo_url(v: str | None) -> str | None:
    """Trim; empty -> None; else https URL with host, at most 500 chars."""
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("logo_url must be a string")
    v = v.strip()
    if not v:
        return None
    if len(v) > 500:
        raise ValueError("logo_url must be at most 500 characters")
    if not is_https_url(v):
        raise ValueError("logo_url must be an https URL")
    return v


_EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$")
_PHONE_PATTERN = re.compile(r"^[0-9 +\-().]{3,30}$")


def is_valid_email(v: str) -> bool:
    """At most 254 characters, matches the email pattern, no CR/LF."""
    if not isinstance(v, str) or len(v) > 254 or "\r" in v or "\n" in v:
        return False
    return bool(_EMAIL_PATTERN.fullmatch(v))


def validate_contact_email(v: str | None) -> str | None:
    """Trim; empty -> None; else a valid email of at most 254 characters."""
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("contact_email must be a string")
    v = v.strip()
    if not v:
        return None
    if not is_valid_email(v):
        raise ValueError("contact_email must be a valid email address of at most 254 characters")
    return v


def validate_contact_phone(v: str | None) -> str | None:
    """Trim; empty -> None; else 3 to 30 chars of digits, space, + - ( ) and ."""
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("contact_phone must be a string")
    v = v.strip()
    if not v:
        return None
    if not _PHONE_PATTERN.fullmatch(v):
        raise ValueError("contact_phone must be 3 to 30 characters: digits, space, + - ( ) .")
    return v


def validate_cutoff_hours(v: int | None) -> int | None:
    """None passes through; else an integer (not bool) from 0 to 720."""
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError("cancellation_cutoff_hours must be an integer")
    if not 0 <= v <= 720:
        raise ValueError("cancellation_cutoff_hours must be between 0 and 720")
    return v


def validate_service_rules(
    *,
    durations: list[int],
    price: Decimal,
    buffer_minutes: int,
    booking_type: str,
    session_type: str,
    payment_url: str | None,
    meeting_link: str | None,
    location: str | None,
) -> None:
    """Cross-field service rules (Requirements 10.3 to 10.8)."""
    validate_durations(durations)
    validate_non_negative(price, "price")
    validate_non_negative(buffer_minutes, "buffer_minutes")
    if price == 0 and booking_type != "free":
        raise ValueError("a service with price 0 must have booking_type free")
    if booking_type == "prepay" and not is_https_url(payment_url):
        raise ValueError("prepay requires a valid https payment_url")
    if session_type == "online" and not (meeting_link and meeting_link.strip()):
        raise ValueError("online sessions require a meeting_link")
    if session_type == "in_person" and not (location and location.strip()):
        raise ValueError("in_person sessions require a location")


def validate_service_conditionals(
    *,
    booking_type: str,
    session_type: str,
    payment_url: str | None,
    meeting_link: str | None,
    location: str | None,
) -> None:
    """Conditional service fields (Requirements 5.8 to 5.10). Price 0 is allowed for any type."""
    if booking_type == "prepay" and not is_https_url(payment_url):
        raise ValueError("prepay requires a valid https payment_url")
    if payment_url and payment_url.strip() and not is_https_url(payment_url):
        raise ValueError("payment_url must be a valid https URL")
    if session_type == "online" and not (meeting_link and meeting_link.strip()):
        raise ValueError("online sessions require a meeting_link")
    if session_type == "in_person" and not (location and location.strip()):
        raise ValueError("in_person sessions require a location")


def validate_weekly_hours(windows: list[tuple[int, time, time]]) -> None:
    """Each window valid and no overlap on the same weekday (Requirements 4.3, 4.4)."""
    by_day: dict[int, list[tuple[time, time]]] = {}
    for weekday, start, end in windows:
        validate_weekly_window(weekday, start, end)
        by_day.setdefault(weekday, []).append((start, end))
    for spans in by_day.values():
        spans.sort()
        for (_, prev_end), (next_start, _) in zip(spans, spans[1:]):
            if next_start < prev_end:
                raise ValueError("weekly windows on the same weekday must not overlap")


def validate_weekly_window(weekday: int, start: time, end: time) -> None:
    """Requirements 12.2, 12.3."""
    if not 0 <= weekday <= 6:
        raise ValueError("weekday must be between 0 and 6")
    if end <= start:
        raise ValueError("end time must be later than start time")
