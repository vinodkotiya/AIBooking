"""Pure link builders for manage links and calendar deep links."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import quote, urlencode

GOOGLE_URL = "https://calendar.google.com/calendar/render"
OUTLOOK_URL = "https://outlook.live.com/calendar/0/deeplink/compose"


@dataclass(frozen=True)
class CalendarEvent:
    title: str
    start: datetime
    end: datetime
    location: str = ""
    description: str = ""


def _base(base: str) -> str:
    return base.rstrip("/")


def manage_url(base: str, token: str) -> str:
    return f"{_base(base)}/manage/{token}"


def action_url(base: str, token: str, action: Literal["cancel", "reschedule", "ics"]) -> str:
    return f"{manage_url(base, token)}?action={action}"


def book_again_url(base: str, slug: str) -> str:
    return f"{_base(base)}/book/{slug}"


def map_url(address: str) -> str | None:
    if not address or not address.strip():
        return None
    return "https://www.google.com/maps/search/?api=1&query=" + quote(address, safe="")


def _utc(d: datetime) -> datetime:
    if d.tzinfo is None:
        return d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def google_calendar_url(ev: CalendarEvent) -> str:
    dates = f"{_utc(ev.start):%Y%m%dT%H%M%SZ}/{_utc(ev.end):%Y%m%dT%H%M%SZ}"
    query = urlencode(
        {
            "action": "TEMPLATE",
            "text": ev.title,
            "dates": dates,
            "details": ev.description,
            "location": ev.location,
        },
        quote_via=quote,
    )
    return f"{GOOGLE_URL}?{query}"


def outlook_calendar_url(ev: CalendarEvent) -> str:
    query = urlencode(
        {
            "path": "/calendar/action/compose",
            "rp": "/calendar",
            "subject": ev.title,
            "startdt": _utc(ev.start).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "enddt": _utc(ev.end).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "body": ev.description,
            "location": ev.location,
        },
        quote_via=quote,
    )
    return f"{OUTLOOK_URL}?{query}"


def calendar_links(base: str, token: str, ev: CalendarEvent) -> dict[str, str]:
    return {
        "google": google_calendar_url(ev),
        "outlook": outlook_calendar_url(ev),
        "ics": action_url(base, token, "ics"),
    }
