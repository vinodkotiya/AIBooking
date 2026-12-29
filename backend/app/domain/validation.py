"""Pure validation rules shared by the domain models. Each function raises ValueError."""
from __future__ import annotations

import re
from datetime import time
from decimal import Decimal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ALLOWED_DURATIONS = frozenset({15, 30, 45, 60})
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
        raise ValueError("durations must each be one of 15, 30, 45, 60")
    return durations


def validate_non_negative(value: Decimal | int, field: str) -> None:
    if value < 0:
        raise ValueError(f"{field} must not be negative")


def is_https_url(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    return parsed.scheme == "https" and bool(parsed.netloc)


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


def validate_weekly_window(weekday: int, start: time, end: time) -> None:
    """Requirements 12.2, 12.3."""
    if not 0 <= weekday <= 6:
        raise ValueError("weekday must be between 0 and 6")
    if end <= start:
        raise ValueError("end time must be later than start time")
