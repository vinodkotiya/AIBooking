"""Property 1: Token verification accepts exactly the valid tokens.

Feature: self-service-signin, Property 1: Token verification accepts exactly the valid tokens

**Validates: Requirements 3.1, 3.2, 3.6**
"""
from __future__ import annotations

import asyncio
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from hypothesis import given, settings, strategies as st

from app.auth.jwt_validator import JwtError, JwtValidator, build_validator
from app.config import Settings

KID = "good-kid"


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


async def _fetch_jwks() -> dict:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(_GOOD.public_key(), as_dict=True)
    jwk.update({"kid": KID, "use": "sig", "alg": "RS256"})
    return {"keys": [jwk]}


_hex = "0123456789abcdef"
_tid = st.uuids().map(str)
_aud = st.one_of(st.uuids().map(str), st.uuids().map(lambda u: f"api://{u}"))


def _issuer(tid: str) -> str:
    return f"https://{tid}.ciamlogin.com/{tid}/v2.0"


@st.composite
def scenario(draw):
    """A configuration (issuers, audiences) plus a valid claim set drawn from it."""
    issuers = [_issuer(t) for t in draw(st.lists(_tid, min_size=1, max_size=3, unique=True))]
    audiences = draw(st.lists(_aud, min_size=1, max_size=3, unique=True))
    now = int(time.time())
    claims = {
        "iss": draw(st.sampled_from(issuers)),
        "aud": draw(st.sampled_from(audiences)),
        "exp": now + draw(st.integers(min_value=60, max_value=86400)),
        "iat": now - 60,
        "oid": draw(st.uuids().map(str)),
        "email": draw(st.emails()),
    }
    return issuers, audiences, claims


def _mint(claims: dict, *, key_pem=_GOOD_PEM, kid=KID) -> str:
    return jwt.encode(claims, key_pem, algorithm="RS256", headers={"kid": kid})


def _direct(issuers, audiences) -> JwtValidator:
    # Relaxed constructor: no Entra tenant/client IDs.
    return JwtValidator(
        jwks_uri="https://example.invalid/keys",
        issuers=issuers,
        audiences=audiences,
        jwks_fetcher=_fetch_jwks,
    )


def _from_settings(issuers, audiences) -> JwtValidator:
    v = build_validator(
        Settings(
            auth_issuers=",".join(issuers),
            auth_audiences=",".join(audiences),
            auth_jwks_url="https://example.invalid/keys",
        )
    )
    v._fetcher = _fetch_jwks
    return v


_BUILDERS = [_direct, _from_settings]


def _accepts(validator: JwtValidator, token: str) -> dict:
    return asyncio.run(validator.validate(token))


def _rejects(validator: JwtValidator, token: str) -> None:
    with pytest.raises(JwtError):
        asyncio.run(validator.validate(token))


@pytest.mark.parametrize("build", _BUILDERS)
@settings(max_examples=100, deadline=None)
@given(data=scenario(), other_tid=_tid, other_aud=_aud)
def test_token_verification_accepts_exactly_valid_tokens(build, data, other_tid, other_aud):
    """Feature: self-service-signin, Property 1: Token verification accepts exactly the valid tokens"""
    issuers, audiences, claims = data

    # Valid token is accepted and claims are returned.
    out = _accepts(build(issuers, audiences), _mint(claims))
    assert out["iss"] == claims["iss"]
    assert out["oid"] == claims["oid"]

    # Each single alteration is rejected (fresh validator so no key caching leaks between cases).
    now = int(time.time())
    foreign_iss = _issuer(other_tid)
    if foreign_iss in issuers:
        foreign_iss += "x"
    foreign_aud = other_aud if other_aud not in audiences else other_aud + "x"

    _rejects(build(issuers, audiences), _mint(claims, key_pem=_OTHER_PEM))  # wrong signature key
    _rejects(build(issuers, audiences), _mint({**claims, "iss": foreign_iss}))  # other issuer
    _rejects(build(issuers, audiences), _mint({**claims, "aud": foreign_aud}))  # other audience
    _rejects(build(issuers, audiences), _mint({**claims, "exp": now - 10}))  # expired
    _rejects(build(issuers, audiences), _mint(claims, kid="unknown-kid"))  # unknown kid


def test_relaxed_constructor_requires_all_parts():
    with pytest.raises(ValueError):
        JwtValidator(jwks_uri="https://example.invalid/keys", issuers=["i"])
