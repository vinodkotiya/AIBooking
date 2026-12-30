"""Caller identity extracted from validated token claims."""
from __future__ import annotations

from dataclasses import dataclass


class IdentityError(Exception):
    """Claims lack a usable oid or email."""


@dataclass(frozen=True)
class Identity:
    oid: str
    email: str
    name: str | None = None


def _first_str(v: object) -> str | None:
    if isinstance(v, str):
        s = v.strip()
        if s:
            return s
    return None


def identity_from_claims(claims: dict) -> Identity:
    oid = _first_str(claims.get("oid"))
    if oid is None:
        raise IdentityError("missing oid")

    email = _first_str(claims.get("email"))
    if email is None:
        emails = claims.get("emails")
        if isinstance(emails, list) and emails:
            email = _first_str(emails[0])
    if email is None:
        pu = _first_str(claims.get("preferred_username"))
        if pu is not None and "@" in pu:
            email = pu
    if email is None:
        raise IdentityError("missing email")

    return Identity(oid=oid, email=email, name=_first_str(claims.get("name")))
