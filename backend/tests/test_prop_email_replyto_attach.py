"""Feature: manage-booking-emails, Property 12: Reply-To and attachments."""

from __future__ import annotations

import asyncio
import base64
import sys
import types
from datetime import datetime, timezone
from types import SimpleNamespace

from bson import ObjectId
from hypothesis import given, settings, strategies as st

import app.email.notify as notify_mod
import app.email.sender as sender_mod
from app.domain.manage_rules import booking_ref
from app.domain.validation import is_valid_email
from app.email.notify import resolve_reply_to, send_booking_emails
from app.email.sender import AcsEmailSender, EmailAttachment, EmailMessage
from tests.conftest import make_repos
from tests.fakes.fake_email import FakeEmailSender
from tests.seed import seed_provider, seed_service_v2, seed_tenant, seed_user

_valid = st.sampled_from(["biz@acme.ca", "Hello@Acme.com", "notify@acme.ca", "x@y.org"])
_invalid = st.sampled_from(["not-an-email", "a@", "@x.com", "a b@x.com", "a@x.com\nb"])
_maybe = st.one_of(_valid, _invalid, st.just(""), st.none())
_events = st.sampled_from(["created", "confirmed", "rescheduled", "reminder", "cancelled"])


def _expected_reply_to(business, notification):
    for v in (business, notification):
        if isinstance(v, str) and v.strip() and is_valid_email(v.strip()):
            return v.strip()
    return None


def _run_send(business, notification, event, status):
    async def run():
        repos = make_repos()
        tid = await seed_tenant(repos, "acme", name="Acme")
        await seed_user(repos, tid, "admin@acme.com")
        pid = await seed_provider(repos, tid, contact_email="prov@example.com")
        sid = await seed_service_v2(repos, tid, pid)
        doc = await repos.tenants.read_item(str(tid), str(tid))
        if business is not None:
            doc["business_email"] = business
        if notification is not None:
            doc["notification_email"] = notification
        await repos.tenants.replace_item(str(tid), doc)
        booking = {
            "_id": ObjectId(),
            "tenant_id": tid,
            "provider_id": pid,
            "service_id": sid,
            "customer_name": "Zed Customer",
            "customer_email": "cust@example.com",
            "start_datetime": datetime(2030, 1, 1, 15, 0, tzinfo=timezone.utc),
            "end_datetime": datetime(2030, 1, 1, 15, 30, tzinfo=timezone.utc),
            "duration_minutes": 30,
            "status": status,
            "price": "10",
            "currency": "CAD",
        }
        sender = FakeEmailSender()
        await send_booking_emails(repos, tid, booking, event, sender=sender)
        return booking, sender

    return asyncio.run(run())


# Property 12
@settings(max_examples=100, deadline=None)
@given(business=_maybe, notification=_maybe, event=_events,
       status=st.sampled_from(["pending", "confirmed", "cancelled"]))
def test_property_12_reply_to_and_attachments(business, notification, event, status):
    """Feature: manage-booking-emails, Property 12: Reply-To and attachments.

    **Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.5**
    """
    expected = _expected_reply_to(business, notification)
    assert resolve_reply_to(
        {k: v for k, v in (("business_email", business), ("notification_email", notification)) if v is not None}
    ) == expected

    booking, sender = _run_send(business, notification, event, status)
    assert sender.sent
    ref = booking_ref(booking["_id"])
    customer_msgs = [m for m in sender.sent if m.to == "cust@example.com"]
    assert len(customer_msgs) == 1
    for m in sender.sent:
        assert m.reply_to == expected
        if m.to == "cust@example.com" and event != "cancelled" and status != "cancelled":
            assert len(m.attachments) == 1
            a = m.attachments[0]
            assert a.name == f"booking-{ref}.ics"
            assert a.content_type == "text/calendar"
            assert a.content.startswith(b"BEGIN:VCALENDAR")
        else:
            assert m.attachments == ()


# Examples: ACS payload shape
def _install_stub(monkeypatch, calls):
    class FakeClient:
        def __init__(self, endpoint=None, credential=None):
            pass

        @classmethod
        def from_connection_string(cls, conn):
            return cls()

        def begin_send(self, payload):
            calls.append(payload)
            return object()

    for name in ("azure", "azure.communication"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    mod = types.ModuleType("azure.communication.email")
    mod.EmailClient = FakeClient
    monkeypatch.setitem(sys.modules, "azure.communication.email", mod)
    monkeypatch.setattr(
        sender_mod,
        "get_settings",
        lambda: SimpleNamespace(
            email_sender="noreply@example.com",
            acs_email_connection_string="endpoint=https://x/;accesskey=k",
            acs_email_endpoint="",
        ),
    )


def test_acs_payload_has_reply_to_and_attachments(monkeypatch):
    calls: list = []
    _install_stub(monkeypatch, calls)
    sender_mod.set_email_sender(None)
    data = b"BEGIN:VCALENDAR\r\n\xc3\xa9\x00\xff\r\nEND:VCALENDAR\r\n"
    msg = EmailMessage(
        to="c@example.com", subject="S", text="t", html="<p>h</p>",
        reply_to="biz@acme.ca",
        attachments=(EmailAttachment("booking-AB.ics", "text/calendar", data),),
    )
    s = sender_mod.get_email_sender()
    assert isinstance(s, AcsEmailSender)
    asyncio.run(s.send(msg))
    payload = calls[0]
    assert payload["replyTo"] == [{"address": "biz@acme.ca"}]
    (att,) = payload["attachments"]
    assert att["name"] == "booking-AB.ics"
    assert att["contentType"] == "text/calendar"
    assert base64.b64decode(att["contentInBase64"]) == data


def test_acs_payload_omits_keys_when_not_set(monkeypatch):
    calls: list = []
    _install_stub(monkeypatch, calls)
    sender_mod.set_email_sender(None)
    s = sender_mod.get_email_sender()
    asyncio.run(s.send(EmailMessage(to="c@example.com", subject="S", text="t", html="h")))
    assert "replyTo" not in calls[0] and "attachments" not in calls[0]


def test_ics_build_failure_still_sends_customer_email_without_attachment(monkeypatch):
    def boom(_ev):
        raise ValueError("ics failed")

    monkeypatch.setattr(notify_mod, "build_ics", boom)
    booking, sender = _run_send("biz@acme.ca", None, "created", "confirmed")
    cust = [m for m in sender.sent if m.to == "cust@example.com"]
    assert len(cust) == 1
    assert cust[0].attachments == ()
    assert cust[0].reply_to == "biz@acme.ca"
