"""Microsoft Entra ID JWT validation (RS256 only, JWKS cached)."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable

import httpx
import jwt
from jwt import PyJWTError

from app.config import Settings, get_settings

JwksFetcher = Callable[[], Awaitable[dict]]


class JwtError(Exception):
    """Raised when a token cannot be validated."""


class JwtValidator:
    """Validates Entra ID access/ID tokens.

    Checks signature (RS256 only), exp, nbf, iss and aud. The JWKS is cached
    and refetched when a token carries an unknown ``kid`` (rate-limited by
    ``min_refresh_interval`` so bad kids cannot trigger a fetch storm).
    """

    def __init__(
        self,
        *,
        tenant_id: str = "",
        client_id: str = "",
        jwks_fetcher: JwksFetcher | None = None,
        jwks_uri: str | None = None,
        audiences: list[str] | None = None,
        issuers: list[str] | None = None,
        leeway_seconds: int = 0,
        min_refresh_interval: float = 30.0,
    ) -> None:
        if not (tenant_id and client_id) and not (jwks_uri and issuers and audiences):
            raise ValueError(
                "either tenant_id and client_id, or all of jwks_uri, issuers and audiences, are required"
            )
        self._jwks_uri = jwks_uri or (
            f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys"
        )
        self._fetcher = jwks_fetcher or self._http_fetch
        self._audiences = audiences or [client_id, f"api://{client_id}"]
        self._issuers = issuers or [
            f"https://login.microsoftonline.com/{tenant_id}/v2.0",
            f"https://sts.windows.net/{tenant_id}/",
        ]
        self._leeway = leeway_seconds
        self._min_refresh = min_refresh_interval
        self._keys: dict[str, Any] = {}
        self._last_fetch: float | None = None
        self._lock = asyncio.Lock()

    async def _http_fetch(self) -> dict:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(self._jwks_uri)
            resp.raise_for_status()
            return resp.json()

    async def _refresh(self) -> None:
        try:
            jwks = await self._fetcher()
        except Exception as exc:  # network or parse failure
            raise JwtError("Unable to fetch signing keys") from exc
        keys: dict[str, Any] = {}
        for jwk in jwks.get("keys", []):
            kid = jwk.get("kid")
            if not kid or jwk.get("kty") != "RSA":
                continue
            try:
                keys[kid] = jwt.algorithms.RSAAlgorithm.from_jwk(jwk)
            except Exception:
                continue
        self._keys = keys
        self._last_fetch = time.monotonic()

    async def _get_key(self, kid: str) -> Any:
        key = self._keys.get(kid)
        if key is not None:
            return key
        async with self._lock:
            key = self._keys.get(kid)
            if key is not None:
                return key
            stale_ok = (
                self._last_fetch is not None
                and time.monotonic() - self._last_fetch < self._min_refresh
            )
            if not stale_ok:
                await self._refresh()
            key = self._keys.get(kid)
        if key is None:
            raise JwtError("Unknown signing key")
        return key

    async def validate(self, token: str) -> dict:
        if not token or not isinstance(token, str):
            raise JwtError("Missing token")
        try:
            header = jwt.get_unverified_header(token)
        except PyJWTError as exc:
            raise JwtError("Malformed token") from exc
        if header.get("alg") != "RS256":
            raise JwtError("Unsupported algorithm")
        kid = header.get("kid")
        if not kid:
            raise JwtError("Missing key id")
        key = await self._get_key(kid)
        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=["RS256"],
                audience=self._audiences,
                options={"require": ["exp", "iss", "aud"], "verify_nbf": True},
                leeway=self._leeway,
            )
        except PyJWTError as exc:
            raise JwtError("Invalid token") from exc
        if claims.get("iss") not in self._issuers:
            raise JwtError("Invalid issuer")
        return claims


def build_validator(s: Settings) -> JwtValidator:
    """Build a validator from settings. Empty AUTH_* values keep the workforce defaults."""
    return JwtValidator(
        tenant_id=s.entra_tenant_id,
        client_id=s.entra_client_id,
        jwks_uri=s.auth_jwks_url.strip() or None,
        issuers=s.issuer_list or None,
        audiences=s.audience_list or None,
    )


_validator: JwtValidator | None = None


def get_validator() -> JwtValidator:
    """FastAPI dependency: process-wide validator built from settings."""
    global _validator
    if _validator is None:
        _validator = build_validator(get_settings())
    return _validator
