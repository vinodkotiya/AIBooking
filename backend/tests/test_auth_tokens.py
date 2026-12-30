"""Property 13: Invalid tokens are rejected.

Feature: multi-tenant-booking-mvp, Property 13: Invalid tokens are rejected

**Validates: Requirements 8.2, 8.3**
"""
from __future__ import annotations

import asyncio
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st

from app.auth.jwt_validator import JwtValidator, get_validator
from app.db import get_repos
from app.routers import admin_tenant
from tests.conftest import make_repos
from tests.seed import seed_tenant, seed_user

TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT = "cccccccc-0000-0000-0000-000000000001"
ISSUER = f"https://login.microsoftonline.com/{TENANT}/v2.0"
KID = "good-kid"
OID = "oid-123"


def _new_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _pem(key) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


_GOOD = _new_key()
_OTHER = _new_key()
_GOOD_PEM = _pem(_GOOD)
_OTHER_PEM = _pem(_OTHER)


def _jwks() -> dict:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(_GOOD.public_key(), as_dict=True)
    jwk.update({"kid": KID, "use": "sig", "alg": "RS256"})
    return {"keys": [jwk]}


async def _fetch_jwks() -> dict:
    return _jwks()


def _claims(**over) -> dict:
    now = int(time.time())
    c = {
        "iss": ISSUER,
        "aud": CLIENT,
        "exp": now + 3600,
        "nbf": now - 60,
        "iat": now - 60,
        "oid": OID,
        "email": "a@example.com",
        "tid": TENANT,
    }
    c.update(over)
    return {k: v for k, v in c.items() if v is not None}


def _mint(claims: dict, *, key_pem=_GOOD_PEM, kid=KID, alg="RS256") -> str:
    return jwt.encode(claims, key_pem, algorithm=alg, headers={"kid": kid})


@pytest.fixture(scope="module")
def client():
    repos = make_repos()

    async def seed():
        tenant_id = await seed_tenant(repos, "t", "UTC", name="T")
        await seed_user(repos, tenant_id, "a@example.com", oid=OID)

    asyncio.run(seed())
    validator = JwtValidator(tenant_id=TENANT, client_id=CLIENT, jwks_fetcher=_fetch_jwks)
    app = FastAPI()
    app.include_router(admin_tenant.router)
    app.dependency_overrides[get_validator] = lambda: validator
    app.dependency_overrides[get_repos] = lambda: repos
    with TestClient(app) as c:
        yield c


URL = "/api/admin/tenant"


def test_valid_token_is_accepted_sanity(client):
    """Guards against a vacuous property: a well-formed token must pass."""
    r = client.get(URL, headers={"Authorization": f"Bearer {_mint(_claims())}"})
    assert r.status_code == 200, r.text


# --- invalid-token strategies -------------------------------------------------

_secs = st.integers(min_value=1, max_value=10**6)


@st.composite
def invalid_tokens(draw) -> str:
    kind = draw(
        st.sampled_from(
            [
                "bad_signature",
                "expired",
                "not_yet_valid",
                "wrong_issuer",
                "wrong_audience",
                "missing_exp",
                "missing_aud",
                "missing_iss",
                "unknown_kid",
                "hs256",
                "alg_none",
                "garbage",
                "tampered_payload",
            ]
        )
    )
    now = int(time.time())
    text = st.text(
        alphabet=st.characters(min_codepoint=33, max_codepoint=126), min_size=1, max_size=40
    )
    if kind == "bad_signature":
        return _mint(_claims(), key_pem=_OTHER_PEM)
    if kind == "expired":
        return _mint(_claims(exp=now - draw(_secs), nbf=None))
    if kind == "not_yet_valid":
        return _mint(_claims(nbf=now + draw(st.integers(60, 10**6)), exp=now + 10**7))
    if kind == "wrong_issuer":
        iss = draw(text.filter(lambda s: s != ISSUER))
        return _mint(_claims(iss=iss))
    if kind == "wrong_audience":
        aud = draw(text.filter(lambda s: s not in (CLIENT, f"api://{CLIENT}")))
        return _mint(_claims(aud=aud))
    if kind == "missing_exp":
        return _mint(_claims(exp=None))
    if kind == "missing_aud":
        return _mint(_claims(aud=None))
    if kind == "missing_iss":
        return _mint(_claims(iss=None))
    if kind == "unknown_kid":
        return _mint(_claims(), kid=draw(text.filter(lambda s: s != KID)))
    if kind == "hs256":
        secret = draw(st.text(min_size=32, max_size=64))
        return jwt.encode(_claims(), secret, algorithm="HS256", headers={"kid": KID})
    if kind == "alg_none":
        return jwt.encode(_claims(), None, algorithm="none", headers={"kid": KID})
    if kind == "tampered_payload":
        good = _mint(_claims())
        h, _p, s = good.split(".")
        forged = jwt.encode(_claims(oid=draw(text)), _OTHER_PEM, algorithm="RS256").split(".")[1]
        return f"{h}.{forged}.{s}"
    return draw(st.one_of(text, st.just("a.b.c"), st.just("..")))


@settings(max_examples=100, deadline=None)
@given(token=invalid_tokens(), method=st.sampled_from(["GET", "PUT"]))
def test_invalid_token_is_rejected_with_401(client, token, method):
    """Feature: multi-tenant-booking-mvp, Property 13: Invalid tokens are rejected"""
    kwargs = {"json": {"timezone": "UTC"}} if method == "PUT" else {}
    r = client.request(method, URL, headers={"Authorization": f"Bearer {token}"}, **kwargs)
    assert r.status_code == 401


@settings(max_examples=100, deadline=None)
@given(
    header=st.one_of(
        st.none(),
        st.just(""),
        st.just("Bearer"),
        st.just("Bearer "),
        st.text(alphabet=st.characters(min_codepoint=33, max_codepoint=126), min_size=1, max_size=40).map(
            lambda s: f"Basic {s}"
        ),
    ),
    method=st.sampled_from(["GET", "PUT"]),
)
def test_missing_or_non_bearer_header_is_rejected_with_401(client, header, method):
    """Feature: multi-tenant-booking-mvp, Property 13: Invalid tokens are rejected"""
    headers = {} if header is None else {"Authorization": header}
    kwargs = {"json": {"timezone": "UTC"}} if method == "PUT" else {}
    r = client.request(method, URL, headers=headers, **kwargs)
    assert r.status_code == 401
