"""Feature: booking-email-order-counter, sender selection and ACS message shape."""

from __future__ import annotations

import asyncio
import logging
import sys
import types
from types import SimpleNamespace

import pytest
from hypothesis import given, settings, strategies as st

import app.email.sender as sender_mod
from app.email.sender import AcsEmailSender, EmailMessage, NullEmailSender, get_email_sender

_text = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789=;:/.@-", max_size=40)


def _patch_settings(monkeypatch, sender, conn, endpoint):
    monkeypatch.setattr(
        sender_mod,
        "get_settings",
        lambda: SimpleNamespace(
            email_sender=sender,
            acs_email_connection_string=conn,
            acs_email_endpoint=endpoint,
        ),
    )


class _Poller:
    pass


def _install_stubs(monkeypatch, calls, fail=None):
    class FakeClient:
        def __init__(self, endpoint=None, credential=None):
            calls.append(("init", endpoint, credential))

        @classmethod
        def from_connection_string(cls, conn):
            calls.append(("conn", conn))
            return cls()

        def begin_send(self, payload):
            calls.append(("send", payload))
            if fail:
                raise fail
            return _Poller()

    class FakeCred:
        pass

    for name in ("azure", "azure.communication", "azure.identity"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    email_mod = types.ModuleType("azure.communication.email")
    email_mod.EmailClient = FakeClient
    monkeypatch.setitem(sys.modules, "azure.communication.email", email_mod)
    sys.modules["azure.identity"].DefaultAzureCredential = FakeCred
    return FakeCred


@pytest.fixture(autouse=True)
def _reset_override():
    sender_mod.set_email_sender(None)
    yield
    sender_mod.set_email_sender(None)


# Property 9
@settings(max_examples=100, deadline=None)
@given(sender=_text, conn=_text, endpoint=_text)
def test_property_9_unconfigured_email_skips_sending(sender, conn, endpoint):
    """Feature: booking-email-order-counter, Property 9: Unconfigured email skips sending.

    **Validates: Requirements 1.2, 1.3, 1.4**
    """
    mp = pytest.MonkeyPatch()
    try:
        _patch_settings(mp, sender, conn, endpoint)
        result = get_email_sender()
    finally:
        mp.undo()
    s, c, e = sender.strip(), conn.strip(), endpoint.strip()
    if not s or not (c or e):
        assert isinstance(result, NullEmailSender)
    else:
        assert isinstance(result, AcsEmailSender)
        if c:
            assert result._connection_string == c
        else:
            assert result._connection_string == "" and result._endpoint == e


# Property 10
@settings(max_examples=100, deadline=None)
@given(
    key=st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789", min_size=12, max_size=40),
    body=st.text(alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=12, max_size=60),
    outcome=st.sampled_from(["sent", "skipped", "failed"]),
)
def test_property_10_secrets_are_not_logged(key, body, outcome):
    """Feature: booking-email-order-counter, Property 10: Secrets are not logged.

    **Validates: Requirements 1.5**
    """
    conn = f"endpoint=https://x.communication.azure.com/;accesskey={key}"
    mp = pytest.MonkeyPatch()
    records: list[logging.LogRecord] = []

    class _H(logging.Handler):
        def emit(self, record):
            records.append(record)

    handler = _H(level=logging.DEBUG)
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    NullEmailSender._logged = False
    try:
        calls: list = []
        _install_stubs(mp, calls, fail=RuntimeError("boom") if outcome == "failed" else None)
        if outcome == "skipped":
            _patch_settings(mp, "", conn, "")
        else:
            _patch_settings(mp, "noreply@example.com", conn, "")
        msg = EmailMessage(to="a@example.com", subject="s", text=body, html=f"<p>{body}</p>")
        s = get_email_sender()
        try:
            asyncio.run(s.send(msg))
        except RuntimeError:
            assert outcome == "failed"
    finally:
        root.removeHandler(handler)
        root.setLevel(old_level)
        mp.undo()
    out = "\n".join(r.getMessage() for r in records)
    assert conn not in out and key not in out and body not in out


# Examples: ACS message shape
def _msg():
    return EmailMessage(to="c@example.com", subject="Subj", text="plain", html="<p>html</p>")


def test_acs_message_shape_connection_string(monkeypatch):
    calls: list = []
    _install_stubs(monkeypatch, calls)
    _patch_settings(monkeypatch, "noreply@example.com", "endpoint=https://x/;accesskey=k", "https://ignored")
    s = get_email_sender()
    asyncio.run(s.send(_msg()))
    assert ("conn", "endpoint=https://x/;accesskey=k") in calls
    payload = next(c[1] for c in calls if c[0] == "send")
    assert payload == {
        "senderAddress": "noreply@example.com",
        "recipients": {"to": [{"address": "c@example.com"}]},
        "content": {"subject": "Subj", "plainText": "plain", "html": "<p>html</p>"},
    }


def test_acs_message_shape_endpoint_uses_default_credential(monkeypatch):
    calls: list = []
    cred_cls = _install_stubs(monkeypatch, calls)
    _patch_settings(monkeypatch, "noreply@example.com", "", "https://x.communication.azure.com")
    s = get_email_sender()
    asyncio.run(s.send(_msg()))
    init = next(c for c in calls if c[0] == "init")
    assert init[1] == "https://x.communication.azure.com"
    assert isinstance(init[2], cred_cls)
    assert not any(c[0] == "conn" for c in calls)
    payload = next(c[1] for c in calls if c[0] == "send")
    assert payload["senderAddress"] == "noreply@example.com"
    assert payload["recipients"] == {"to": [{"address": "c@example.com"}]}
    assert payload["content"]["plainText"] == "plain"
