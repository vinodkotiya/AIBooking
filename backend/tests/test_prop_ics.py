"""Property tests for the ICS builder.

Feature: manage-booking-emails, Property 14 and Property 15
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from hypothesis import given, settings, strategies as st

from app.email.ics import IcsEvent, build_ics, fold_line

HOST = "booking.example.com"
MANAGE_LINK = "https://booking.example.com/manage/abcDEF123_-"

text_st = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=300)
ascii_text = st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=80)


def unescape(s: str) -> str:
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            out.append("\n" if n in "nN" else n)
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def parse_ics(raw: str) -> list[tuple[str, str]]:
    """Unfold, split into content lines, unescape text values."""
    unfolded = raw.replace("\r\n ", "")
    result = []
    for line in unfolded.split("\r\n"):
        if not line:
            continue
        name, _, value = line.partition(":")
        result.append((name, unescape(value)))
    return result


def norm(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\r", "\n")


def make_event(**kw) -> IcsEvent:
    base = dict(
        booking_id="64b0c0ffee0123456789abcd",
        host=HOST,
        start=datetime(2026, 1, 22, 18, 0, tzinfo=timezone.utc),
        end=datetime(2026, 1, 22, 18, 30, tzinfo=timezone.utc),
        summary="Haircut",
        location="",
        description=MANAGE_LINK,
        status="confirmed",
        reschedule_count=0,
        now=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    base.update(kw)
    return IcsEvent(**base)


# Feature: manage-booking-emails, Property 14: ICS text round trip and folding
@settings(max_examples=100, deadline=None)
@given(summary=text_st, location=text_st, description=text_st)
def test_property_14_text_round_trip_and_folding(summary, location, description):
    raw = build_ics(make_event(summary=summary, location=location, description=description))
    assert raw.endswith("\r\n")
    assert "\n" not in raw.replace("\r\n", "")
    assert "\r" not in raw.replace("\r\n", "")
    for phys in raw.split("\r\n")[:-1]:
        assert len(phys.encode("utf-8")) <= 75
        phys.encode("utf-8")  # no split characters (would raise on lone surrogates)
    values = dict(parse_ics(raw))
    assert values["SUMMARY"] == norm(summary)
    assert values["LOCATION"] == norm(location)
    assert values["DESCRIPTION"] == norm(description)


# Feature: manage-booking-emails, Property 14: ICS text round trip and folding (fold_line)
@settings(max_examples=100, deadline=None)
@given(line=text_st.filter(lambda s: "\n" not in s and "\r" not in s))
def test_property_14_fold_line_preserves_content(line):
    parts = fold_line(line)
    assert all(len(p.encode("utf-8")) <= 75 for p in parts)
    assert all(p.startswith(" ") for p in parts[1:])
    assert "".join([parts[0]] + [p[1:] for p in parts[1:]]) == line


dt_st = st.datetimes(
    min_value=datetime(2020, 1, 1), max_value=datetime(2040, 1, 1), timezones=st.timezones()
)


# Feature: manage-booking-emails, Property 15: ICS structure and status mapping
@settings(max_examples=100, deadline=None)
@given(
    bid=st.from_regex(r"[0-9a-f]{24}", fullmatch=True),
    start=dt_st,
    minutes=st.integers(min_value=5, max_value=480),
    summary=ascii_text,
    status=st.sampled_from(["confirmed", "pending", "cancelled"]),
    count=st.integers(min_value=0, max_value=20),
)
def test_property_15_structure_and_status_mapping(bid, start, minutes, summary, status, count):
    end = start + timedelta(minutes=minutes)
    ev = make_event(
        booking_id=bid, start=start, end=end, summary=summary, status=status,
        reschedule_count=count,
    )
    raw = build_ics(ev)
    lines = parse_ics(raw)
    names = [n for n, _ in lines]
    v = dict(lines)
    assert names[0] == "BEGIN" and lines[0][1] == "VCALENDAR"
    assert v["VERSION"] == "2.0"
    assert names.count("BEGIN") == 2 and names.count("END") == 2
    assert [x for x in lines if x[0] == "BEGIN"][1][1] == "VEVENT"
    assert v["UID"] == f"{bid}@{HOST}"
    fmt = "%Y%m%dT%H%M%SZ"
    assert v["DTSTART"].endswith("Z") and v["DTEND"].endswith("Z")
    assert datetime.strptime(v["DTSTART"], fmt).replace(tzinfo=timezone.utc) == start.astimezone(
        timezone.utc
    ).replace(microsecond=0)
    assert datetime.strptime(v["DTEND"], fmt).replace(tzinfo=timezone.utc) == end.astimezone(
        timezone.utc
    ).replace(microsecond=0)
    assert MANAGE_LINK in v["DESCRIPTION"]
    if status == "cancelled":
        assert v["METHOD"] == "CANCEL"
        assert v["STATUS"] == "CANCELLED"
        assert v["SEQUENCE"] == str(count + 1)
    else:
        assert v["METHOD"] == "PUBLISH"
        assert v["STATUS"] == ("TENTATIVE" if status == "pending" else "CONFIRMED")
        assert v["SEQUENCE"] == str(count)
