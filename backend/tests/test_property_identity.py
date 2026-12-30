"""Feature: self-service-signin, Property 2: Identity claim extraction

**Validates: Requirements 3.3, 3.4, 3.5, 3.7, 3.8**
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from hypothesis import given, settings, strategies as st

from app.auth.dependencies import get_current_identity
from app.auth.identity import IdentityError, identity_from_claims

SETTINGS = settings(max_examples=100, deadline=None)

_ws = st.sampled_from(["", " ", "  ", "\t", "\n"])
_core = st.text(
    alphabet=st.characters(blacklist_categories=("Cs", "Z", "C")), min_size=1, max_size=20
)
nonblank = st.builds(lambda a, c, b: a + c + b, _ws, _core, _ws)
blank = st.sampled_from(["", " ", "   ", "\t", "\n"])
# Values that are not usable: blank strings or non-strings.
unusable = st.one_of(blank, st.none(), st.integers(), st.lists(st.integers(), max_size=2))
email_like = st.builds(lambda a, b: f"{a}@{b}", _core, _core)
pref_with_at = st.builds(lambda a, e, b: a + e + b, _ws, email_like, _ws)
pref_without_at = _core.filter(lambda s: "@" not in s)


def _claims(oid=None, email=None, emails=None, pref=None, name=None) -> dict:
    d: dict = {}
    for k, v in (
        ("oid", oid), ("email", email), ("emails", emails),
        ("preferred_username", pref), ("name", name),
    ):
        if v is not None:
            d[k] = v
    return d


def _s(v):
    return v.strip()


def _call_dependency(claims: dict):
    class _Stub:
        async def validate(self, token):
            return claims

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="tok")
    return asyncio.run(get_current_identity(creds, _Stub()))


@SETTINGS
@given(oid=nonblank, email=nonblank, emails=st.one_of(st.none(), st.lists(nonblank, max_size=3)),
       pref=st.one_of(st.none(), pref_with_at), name=st.one_of(st.none(), nonblank))
def test_email_claim_takes_precedence(oid, email, emails, pref, name):
    ident = identity_from_claims(_claims(oid, email, emails, pref, name))
    assert ident.oid == _s(oid)
    assert ident.email == _s(email)
    assert ident.name == (_s(name) if name is not None else None)


@SETTINGS
@given(oid=nonblank, bad_email=st.one_of(st.none(), unusable), first=nonblank,
       rest=st.lists(st.one_of(nonblank, unusable), max_size=2),
       pref=st.one_of(st.none(), pref_with_at))
def test_emails_first_entry_used_when_email_unusable(oid, bad_email, first, rest, pref):
    ident = identity_from_claims(_claims(oid, bad_email, [first] + rest, pref))
    assert ident.oid == _s(oid)
    assert ident.email == _s(first)


@SETTINGS
@given(oid=nonblank, bad_email=st.one_of(st.none(), unusable),
       emails=st.one_of(st.none(), st.just([]), st.lists(unusable, min_size=1, max_size=1),
                        st.just("not-a-list")),
       pref=pref_with_at, name=st.one_of(st.none(), blank, nonblank))
def test_preferred_username_fallback(oid, bad_email, emails, pref, name):
    ident = identity_from_claims(_claims(oid, bad_email, emails, pref, name))
    assert ident.oid == _s(oid)
    assert ident.email == _s(pref)
    if name is None or name.strip() == "":
        assert ident.name is None
    else:
        assert ident.name == _s(name)


@SETTINGS
@given(oid=st.one_of(st.none(), unusable), email=st.one_of(st.none(), nonblank),
       emails=st.one_of(st.none(), st.lists(nonblank, max_size=2)),
       pref=st.one_of(st.none(), pref_with_at))
def test_missing_oid_raises_and_dependency_401(oid, email, emails, pref):
    claims = _claims(oid, email, emails, pref)
    with pytest.raises(IdentityError):
        identity_from_claims(claims)
    with pytest.raises(HTTPException) as ei:
        _call_dependency(claims)
    assert ei.value.status_code == 401


@SETTINGS
@given(oid=nonblank, bad_email=st.one_of(st.none(), unusable),
       emails=st.one_of(st.none(), st.just([]), st.lists(unusable, min_size=1, max_size=1),
                        st.just("x@y.z")),
       pref=st.one_of(st.none(), unusable, pref_without_at))
def test_missing_email_raises_and_dependency_401(oid, bad_email, emails, pref):
    claims = _claims(oid, bad_email, emails, pref)
    with pytest.raises(IdentityError):
        identity_from_claims(claims)
    with pytest.raises(HTTPException) as ei:
        _call_dependency(claims)
    assert ei.value.status_code == 401


@SETTINGS
@given(oid=nonblank, email=nonblank, name=st.one_of(st.none(), nonblank))
def test_dependency_returns_identity_for_valid_claims(oid, email, name):
    ident = _call_dependency(_claims(oid, email, None, None, name))
    assert ident.oid == _s(oid)
    assert ident.email == _s(email)
