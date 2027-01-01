"""RFC 5545 calendar file builder (pure)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

CRLF = "\r\n"
MAX_OCTETS = 75


@dataclass(frozen=True)
class IcsEvent:
    booking_id: str
    host: str
    start: datetime
    end: datetime
    summary: str
    location: str
    description: str
    status: str  # "confirmed" | "pending" | "cancelled"
    reschedule_count: int
    now: datetime


def escape_text(s: str) -> str:
    s = s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return s.replace("\r\n", "\\n").replace("\r", "\\n").replace("\n", "\\n")


def fold_line(line: str) -> list[str]:
    """Split a content line into physical lines of at most 75 octets.

    Continuation lines start with one space (counted in the 75).
    """
    out: list[str] = []
    cur: list[str] = []
    size = 0
    limit = MAX_OCTETS
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > limit:
            out.append("".join(cur))
            cur, size, limit = [], 1, MAX_OCTETS  # leading space takes 1 octet
        cur.append(ch)
        size += n
    out.append("".join(cur))
    return [out[0]] + [" " + p for p in out[1:]]


def _utc(d: datetime) -> str:
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def build_ics(ev: IcsEvent) -> str:
    cancelled = ev.status == "cancelled"
    if cancelled:
        method, status, seq = "CANCEL", "CANCELLED", ev.reschedule_count + 1
    else:
        method = "PUBLISH"
        status = "TENTATIVE" if ev.status == "pending" else "CONFIRMED"
        seq = ev.reschedule_count
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Booking//Manage Booking//EN",
        "CALSCALE:GREGORIAN",
        f"METHOD:{method}",
        "BEGIN:VEVENT",
        f"UID:{ev.booking_id}@{ev.host}",
        f"DTSTAMP:{_utc(ev.now)}",
        f"DTSTART:{_utc(ev.start)}",
        f"DTEND:{_utc(ev.end)}",
        f"SEQUENCE:{seq}",
        f"STATUS:{status}",
        f"SUMMARY:{escape_text(ev.summary)}",
        f"LOCATION:{escape_text(ev.location)}",
        f"DESCRIPTION:{escape_text(ev.description)}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    physical: list[str] = []
    for line in lines:
        physical.extend(fold_line(line))
    return CRLF.join(physical) + CRLF
