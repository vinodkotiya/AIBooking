"""Feature: booking-email-order-counter, recipient resolution and delivery isolation."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from bson import ObjectId
from hypothesis import given, settings, strategies as st

from app.domain.validation import is_valid_email
from app.email.notify import resolve_recipients, send_booking_emails
from tests.conftest import make_repos
from tests.fakes.fake_email import FakeEmailSender
from tests.seed import seed_provider, seed_service_v2, seed_tenant, seed_user

_local = st.sampled_from(["a", "b", "c", "d"])
_valid = st.builds(
    lambda l, d, upper: (f"{l}@{d}.com".upper() if upper else f"{l}@{d}.com"),
    _local,
    st.sampled_from(["x", "y"]),
    st.booleans(),
)
_invalid = st.sampled_from(["not-an-email", "a@", "@x.com", "a b@x.com", "a@x", "a@x.com\nb"])
_maybe_addr = st.one_of(_valid, _valid, _invalid, st.just(""), st.just(None))


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record):
        self.records.append(record)

    def text(self) -> str:
        return "\n".join(r.getMessage() for r in self.records)


def _capture():
    h = _Capture()
    root = logging.getLogger()
    old = root.level
    root.addHandler(h)
    root.setLevel(logging.DEBUG)
    return h, lambda: (root.removeHandler(h), root.setLevel(old))


# Property 7
@settings(max_examples=100, deadline=None)
@given(
    customer=_maybe_addr,
    provider_email=_maybe_addr,
    has_provider=st.booleans(),
    notification=_maybe_addr,
    admin_emails=st.lists(_valid, max_size=3, unique_by=str.lower),
)
def test_property_7_recipient_resolution(customer, provider_email, has_provider, notification, admin_emails):
    """Feature: booking-email-order-counter, Property 7: Recipient resolution.

    **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7**
    """

    async def run():
        repos = make_repos()
        tid = await seed_tenant(repos, "acme")
        other = await seed_tenant(repos, "other")
        for e in admin_emails:
            await seed_user(repos, tid, e)
        # admin of another tenant must never be used
        await seed_user(repos, other, "foreign@elsewhere.com")
        tenant = {"_id": tid, "name": "Acme", "tenant_slug": "acme"}
        if notification is not None:
            tenant["notification_email"] = notification
        provider = None
        if has_provider:
            fields = {} if provider_email is None else {"contact_email": provider_email}
            pid = await seed_provider(repos, tid, **fields)
            provider = await repos.scoped("services", tid, "provider").get(pid)
        booking = {"_id": ObjectId(), "customer_email": customer}
        return await resolve_recipients(repos, tenant, booking, provider)

    res = asyncio.run(run())

    def ok(a):
        return isinstance(a, str) and bool(a.strip()) and is_valid_email(a.strip())

    exp_customer = [customer.strip()] if ok(customer) else []
    exp_provider = [provider_email.strip()] if has_provider and ok(provider_email) else []
    if notification is not None and notification.strip():
        exp_admin = [notification.strip()] if ok(notification) else []
    else:
        exp_admin = [e.strip() for e in admin_emails]  # create_user normalizes case
    seen: set[str] = set()
    expected = {}
    for aud, lst in (("customer", exp_customer), ("provider", exp_provider), ("admin", exp_admin)):
        expected[aud] = []
        for a in lst:
            if a.casefold() not in seen:
                seen.add(a.casefold())
                expected[aud].append(a)
    got_cf = {a: [x.casefold() for x in v] for a, v in res.items()}
    want_cf = {a: [x.casefold() for x in v] for a, v in expected.items()}
    assert got_cf == want_cf
    allv = [x for v in res.values() for x in v]
    assert all(is_valid_email(x) for x in allv)
    assert len({x.casefold() for x in allv}) == len(allv)
    assert "foreign@elsewhere.com" not in {x.casefold() for x in allv}


# Property 8
@settings(max_examples=100, deadline=None)
@given(
    customer=_valid,
    provider_email=_maybe_addr,
    notification=st.one_of(st.none(), _valid),
    fail_flags=st.lists(st.booleans(), min_size=4, max_size=4),
)
def test_property_8_delivery_failures_are_isolated(customer, provider_email, notification, fail_flags):
    """Feature: booking-email-order-counter, Property 8: Delivery failures are isolated.

    **Validates: Requirements 1.7, 1.8, 1.9**
    """
    secret = "SECRETKEY123"

    async def run():
        repos = make_repos()
        tid = await seed_tenant(repos, "acme", name="Acme")
        await seed_user(repos, tid, "admin@acme.com")
        fields = {} if provider_email is None else {"contact_email": provider_email}
        pid = await seed_provider(repos, tid, **fields)
        sid = await seed_service_v2(repos, tid, pid)
        if notification is not None:
            doc = await repos.tenants.read_item(str(tid), str(tid))
            doc["notification_email"] = notification
            await repos.tenants.replace_item(str(tid), doc)
        booking = {
            "_id": ObjectId(),
            "tenant_id": tid,
            "provider_id": pid,
            "service_id": sid,
            "customer_name": "Zed Customer",
            "customer_email": customer,
            "start_datetime": datetime(2030, 1, 1, 15, 0, tzinfo=timezone.utc),
            "duration_minutes": 30,
            "status": "confirmed",
            "price": "10",
            "currency": "CAD",
        }
        tenant = await repos.tenants.read_item(str(tid), str(tid))
        provider = await repos.scoped("services", tid, "provider").get(pid)
        rec = await resolve_recipients(repos, {**tenant, "_id": tid}, booking, provider)
        addrs = [a for v in rec.values() for a in v]
        failing = {a for a, f in zip(addrs, fail_flags * 2) if f}
        sender = FakeEmailSender(fail_for=failing, error_text=secret)
        h, undo = _capture()
        try:
            await send_booking_emails(repos, tid, booking, "created", sender=sender)
        finally:
            undo()
        return addrs, sender, h.text()

    addrs, sender, logs = asyncio.run(run())
    assert sorted(m.to.casefold() for m in sender.attempts) == sorted(a.casefold() for a in addrs)
    assert all("," not in m.to and ";" not in m.to and " " not in m.to for m in sender.attempts)
    assert len({m.to.casefold() for m in sender.attempts}) == len(sender.attempts)
    # logging: no secrets from the exception, no message bodies
    assert secret not in logs
    for m in sender.attempts:
        assert m.text not in logs and m.html not in logs
