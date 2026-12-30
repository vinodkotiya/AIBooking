# Design Document: Self-Service Sign-in

## Overview

Visitors sign in through Microsoft Entra External ID (CIAM) with an email one-time passcode. On first sign-in the Backend creates a Tenant and an Admin_User automatically. The design keeps the existing building blocks and extends them:

- The Backend keeps `JwtValidator`, `get_current_admin`, claim-first provisioning in `app/tenancy/provisioning.py`, and the registry. It adds configurable issuer/JWKS/audience, an `Identity` model, `GET /api/me`, `POST /api/onboarding`, a per-`oid` rate limiter, and a `name` field on `PUT /api/admin/tenant`.
- The Frontend keeps MSAL and the `apiRequest` client. It adds a working `AuthButtons`, post-login redirect to `/admin`, an `AdminBootstrap` gate, a `ProfilePage`, a nav link and a 401 retry-once in the client.

Language: Python 3 (FastAPI, pydantic-settings, PyJWT) for the Backend and TypeScript (React, MSAL) for the Frontend, matching the existing code.

### Findings from the existing code

| Area | Current behavior | Consequence for the design |
|---|---|---|
| `JwtValidator` | Hard-codes `login.microsoftonline.com` JWKS and issuers from `tenant_id`; audiences `[client_id, api://client_id]`; already accepts `jwks_uri`, `audiences`, `issuers` constructor args. | Only `get_validator()` and `Settings` need to change. |
| `get_current_admin` | Validates token, finds user by `oid` then by `email`/`preferred_username`, 403 when no user. | Split into `get_current_identity` (token only) and `get_current_admin` (identity plus user lookup). |
| `create_user` | Claims `oid:` then `email:` registry keys, writes the user, releases claims on failure. Raises `UserExists(key)`. | The key in the exception tells us which claim collided. |
| `create_tenant` | Claims `slug:`, writes tenant, releases the slug on failure. Raises `SlugTaken`. | Reused as is. |
| `SlidingWindowRateLimiter` | In-process, keyed by string, `check(key)` returns `None` or retry seconds. | Reuse with the `oid` as key and a separate instance built from settings. |
| `PUT /api/admin/tenant` | Accepts only `timezone` via `TenantUpdateIn`; ETag retry loop. | Add optional `name`. |
| MSAL config | `login.microsoftonline.com/<tenant>`; `AuthButtons` shows "coming soon". `RequireAdmin` already starts `loginRedirect` for anonymous visitors. | Authority becomes configurable; `knownAuthorities` added for CIAM. |
| `apiRequest` | On 401 for admin paths calls `onUnauthorized` (starts login) with no retry. | Add retry-once with a fresh token, then sign out. |

## External ID (CIAM) facts and sources

| Topic | Fact used in this design | Source |
|---|---|---|
| Authority | MSAL for an external tenant uses `https://<tenant-subdomain>.ciamlogin.com/` (subdomain, not `login.microsoftonline.com`). MSAL must list the host in `knownAuthorities`. | [MS sample README: Entra External ID SPA + web API](https://learn.microsoft.com/en-us/samples/azure-samples/ms-identity-ciam-javascript-tutorial/ms-identity-ciam-javascript-tutorial-0-call-api-vanillajs/) (uses the tenant subdomain and tenant ID placeholders) |
| Issuer | The discovery document at `https://<subdomain>.ciamlogin.com/<tenant-id>/v2.0/.well-known/openid-configuration` returns issuer `https://<tenant-id>.ciamlogin.com/<tenant-id>/v2.0`. A Microsoft Q&A thread reports tokens sometimes carrying `https://login.microsoftonline.com/<tenant-id>/v2.0` instead. | [Microsoft Q&A: issuer format changes](https://learn.microsoft.com/en-us/answers/questions/2181369/the-jwt-token-created-by-my-external-entra-id-tena) |
| Issuer in configuration | An Azure Static Web Apps example for an external tenant uses `https://{tenant-name}.ciamlogin.com/{tenant-id}/v2.0` as the issuer URL. | [Microsoft Q&A: Static Web Apps with External ID](https://learn.microsoft.com/en-us/answers/questions/5537427/azure-static-web-apps-authentication-fails-with-ex) |
| JWKS | Signing keys must come from the `ciamlogin.com` endpoint. Fetching them from `login.microsoftonline.com` produces "key not found" for CIAM tokens. The `jwks_uri` is read from the openid-configuration document. | [Troubleshooting write-up (third party)](https://en.ittrip.xyz/windows/troubleshooting/ciam-jwks-missing-kid); [Microsoft token signature troubleshooting](https://learn.microsoft.com/en-us/troubleshoot/entra/entra-id/app-integration/troubleshooting-signature-validation-errors) |
| Exposing an API scope | In the app registration: Expose an API, set the Application ID URI (default `api://{clientId}`), add a delegated scope, then set `accessTokenAcceptedVersion` to `2` in the Manifest so tokens are v2. | [MS sample README](https://learn.microsoft.com/en-us/samples/azure-samples/ms-identity-ciam-javascript-tutorial/ms-identity-ciam-javascript-tutorial-0-call-api-vanillajs/); [Expose scopes in a protected web API](https://learn.microsoft.com/en-us/entra/identity-platform/scenario-protected-web-api-expose-scopes) |
| `aud` claim | The `aud` of an access token is the API's Application ID URI or client ID, and the `scp` claim carries granted scopes. | [MS sample README](https://learn.microsoft.com/en-us/samples/azure-samples/ms-identity-ciam-javascript-tutorial/ms-identity-ciam-javascript-tutorial-0-call-api-vanillajs/) |
| `email` claim | `email` is not emitted automatically. Reports from External ID tenants say it needs the optional claim in Token configuration plus the `email`/`profile` scopes. For access tokens the optional claim applies to the API's registration. | [Microsoft Q&A: email claim missing](https://learn.microsoft.com/en-in/answers/questions/5892412/microsoft-entra-external-id-email-claim-not-includ); [Optional claims reference](https://learn.microsoft.com/vi-vn/entra/identity-platform/optional-claims-reference) |
| `oid`, `name` | `oid` is the stable user object ID. `name` and `preferred_username` depend on scopes and optional claims. | [Access token claims reference](https://learn.microsoft.com/en-us/entra/identity-platform/access-token-claims-reference) |

Content was rephrased for compliance with licensing restrictions.

Decisions that follow from these facts:

1. The Backend accepts a list of issuers (both `ciamlogin.com` forms and, optionally, `login.microsoftonline.com`) because Microsoft reports the issuer form is not always stable.
2. The Backend takes `jwks_uri` from configuration. The default for External ID is `https://<subdomain>.ciamlogin.com/<tenant-id>/discovery/v2.0/keys`. The Setup_Guide tells the operator to copy the value of `jwks_uri` and `issuer` from the openid-configuration document instead of building them by hand. I could not confirm the `/discovery/v2.0/keys` path from a Microsoft page during research, so the documented procedure is to read it from the discovery document.
3. The Setup_Guide must tell the operator to add the `email` optional claim to access tokens and to set `accessTokenAcceptedVersion` to 2. Requirement 3.8 rejects tokens with no email, so a missing optional claim blocks every sign-in. Users with no `email` claim fall back to `emails` as specified.
4. A single app registration serves as both SPA client and API. This matches today's setup (`api://{clientId}/access_as_user`). With a single registration the SPA registration and the API are the same object, so "granting the scope to the SPA registration" is satisfied by pre-authorizing the client or granting admin consent on it.

## Architecture

```mermaid
flowchart LR
  U[Visitor] --> L[Landing Page / AuthButtons]
  L -- loginRedirect --> CIAM[External ID ciamlogin.com]
  CIAM -- redirect /admin --> RA[RequireAdmin]
  RA --> AB[AdminBootstrap]
  AB -- GET /api/me --> BE[FastAPI]
  AB -- POST /api/onboarding --> BE
  BE --> V[JwtValidator -> Identity]
  BE --> ON[Onboarding_Service]
  ON --> PR[provisioning.create_user / create_tenant]
  PR --> C[(Cosmos: registry, users, tenants)]
  AB --> AL[AdminLayout + Outlet]
```

Sign-in sequence:

```mermaid
sequenceDiagram
  participant B as Browser
  participant M as MSAL
  participant A as API
  B->>M: loginRedirect(scope access_as_user)
  M-->>B: redirect to /admin with account
  B->>A: GET /api/me (Bearer)
  A-->>B: 200 {user:null, tenant:null, email}
  B->>A: POST /api/onboarding {timezone}
  A-->>B: 201 {user, tenant}
  B->>B: render admin area
```

## Components and Interfaces

### Backend

#### Settings (`app/config.py`)

New fields, all optional so existing deployments keep working:

```python
class Settings(BaseSettings):
    ...existing fields...
    # Token validation. Empty values mean "derive from ENTRA_TENANT_ID / ENTRA_CLIENT_ID" (workforce).
    auth_issuers: str = ""       # comma-separated accepted issuers
    auth_jwks_url: str = ""      # JWKS URL
    auth_audiences: str = ""     # comma-separated accepted audiences

    # Onboarding rate limit (per oid)
    onboarding_rate_limit: int = 5
    onboarding_rate_window_seconds: int = 60

    @property
    def issuer_list(self) -> list[str]: ...      # split + strip + drop empties
    @property
    def audience_list(self) -> list[str]: ...
```

Environment variable names: `AUTH_ISSUERS`, `AUTH_JWKS_URL`, `AUTH_AUDIENCES`, `ONBOARDING_RATE_LIMIT`, `ONBOARDING_RATE_WINDOW_SECONDS`. `ENTRA_TENANT_ID` and `ENTRA_CLIENT_ID` stay.

`get_validator()` builds the validator as follows:

```python
def build_validator(s: Settings) -> JwtValidator:
    # tenant_id may be empty when AUTH_* are all set; the constructor currently requires both IDs.
    return JwtValidator(
        tenant_id=s.entra_tenant_id,
        client_id=s.entra_client_id,
        jwks_uri=s.auth_jwks_url or None,        # None -> workforce default
        issuers=s.issuer_list or None,           # None -> workforce defaults
        audiences=s.audience_list or None,       # None -> [client_id, api://client_id]
    )
```

`JwtValidator.__init__` relaxes its check from "tenant_id and client_id required" to "either both IDs, or all of jwks_uri, issuers, audiences". When `AUTH_*` are unset and the Entra IDs are set, behavior is byte-for-byte what it is today (requirement 14.2).

Example External ID values:

```
AUTH_ISSUERS=https://<tenant-id>.ciamlogin.com/<tenant-id>/v2.0
AUTH_JWKS_URL=https://<subdomain>.ciamlogin.com/<tenant-id>/discovery/v2.0/keys
AUTH_AUDIENCES=<client-id>,api://<client-id>
```

#### Identity and dependencies (`app/auth/dependencies.py`, `app/auth/identity.py`)

```python
@dataclass(frozen=True)
class Identity:
    oid: str
    email: str            # as in token; lowercased by normalize_email at use sites
    name: str | None

def identity_from_claims(claims: dict) -> Identity:
    """Pure. Raises IdentityError when oid or email is missing/invalid."""
    oid = claims.get("oid")
    if not isinstance(oid, str) or not oid.strip():
        raise IdentityError("missing oid")
    email = _first_str(claims.get("email"))
    if email is None:
        emails = claims.get("emails")
        if isinstance(emails, list) and emails:
            email = _first_str(emails[0])
    if email is None:
        raise IdentityError("missing email")
    name = _first_str(claims.get("name"))
    return Identity(oid=oid.strip(), email=email.strip(), name=name)

async def get_current_identity(creds=Depends(bearer), validator=Depends(get_validator)) -> Identity:
    # missing creds / JwtError / IdentityError -> HTTPException(401, "Invalid or missing token")
```

`_first_str(v)` returns `v.strip()` for a non-empty string after stripping, else `None`. An `email` claim that is present but blank falls through to `emails`.

`get_current_admin` becomes:

```python
async def get_current_admin(
    identity: Identity = Depends(get_current_identity),
    repos: Repositories = Depends(get_repos),
) -> AdminContext:
    user = await find_user_for_identity(repos, identity)   # oid first, then email
    if user is None:
        raise HTTPException(403, "No user record")
    return AdminContext(tenant_id=user["tenant_id"], user_id=user["_id"], role=user.get("role", "admin"))
```

`find_user_for_identity` keeps today's order: `registry_lookup.find_user("oid", ...)`, then `find_user("email", ...)`. The old code read `preferred_username` as an email fallback. Identity extraction does not use `preferred_username`, so a legacy workforce token with `preferred_username` but no `email`/`emails` would now get 401. To keep requirement 14.2, `identity_from_claims` takes the email from `email`, then `emails[0]`, then `preferred_username` only when it contains `@`. This is a superset of requirement 3.4 and 3.5 and does not change them for tokens that carry `email` or `emails`.

#### Tenant helpers (`app/tenancy/onboarding.py`)

Pure functions, easy to test:

```python
RESERVED_SLUGS: frozenset[str] = frozenset({
    "admin", "api", "app", "auth", "book", "login", "logout", "signin", "signup",
    "static", "assets", "health", "me", "onboarding", "profile", "www", "root",
    "support", "help", "about", "terms", "privacy", "settings", "billing",
})
MAX_SLUG_BASE = 40
DEFAULT_SLUG_BASE = "business"

def slugify(name: str) -> str:
    """NFKD-fold to ASCII, lowercase, replace runs of non [a-z0-9] with '-', trim '-',
    truncate to MAX_SLUG_BASE and trim '-' again; '' becomes 'business'."""

def slug_candidates(base: str, limit: int = 100) -> Iterator[str]:
    """base (skipped if reserved), then base-2, base-3, ... Every yielded value is valid
    per is_valid_slug and not in RESERVED_SLUGS."""

def derive_tenant_name(identity: Identity) -> str:
    """name if present and non-blank (stripped, cut to 100 chars), else the part of
    email before '@'; falls back to 'business' if that is empty."""

def resolve_timezone(submitted: str | None) -> str:
    """submitted if valid IANA per rules.validate_timezone, else 'UTC'."""
```

The route names `/book/{slug}`, `/admin`, `/api` are in the reserved list because the SPA owns those paths. A slug that equals a reserved word gets the suffix, so `Admin` becomes `admin-2`.

#### Onboarding service (`app/tenancy/onboarding.py`)

Order is chosen so the `oid:` registry claim is the first write. Concurrent requests for the same `oid` race on that single atomic `create_item`; exactly one wins.

```python
@dataclass
class OnboardingResult:
    user: dict
    tenant: dict
    created: bool

class OnboardingFailed(Exception): ...
class EmailInUse(Exception): ...

async def onboard(repos, identity: Identity, timezone: str | None) -> OnboardingResult:
    for _ in range(2):                               # second pass only after a loser sees a rolled-back winner
        existing = await find_user_for_identity(repos, identity)
        if existing:
            return OnboardingResult(user, await _read_tenant(repos, existing), created=False)

        tid, uid = ObjectId(), ObjectId()
        try:
            # 1. claims oid, then email, then writes the user (provisioning.create_user)
            await create_user(repos, {"_id": uid, "tenant_id": tid, "oid": identity.oid,
                                      "email": identity.email, "role": "admin"})
        except UserExists as e:
            if str(e).startswith("oid:"):             # lost the race for this oid
                result = await _await_winner(repos, identity)   # poll up to ~5 s for user + tenant
                if result: return result
                continue                              # winner rolled back: try again as a fresh attempt
            raise EmailInUse()                        # email belongs to another identity -> 409

        # 2. slug loop, then tenant. On any failure remove the user and its claims.
        try:
            tenant = await _create_tenant_with_slug(repos, tid, derive_tenant_name(identity),
                                                    resolve_timezone(timezone))
        except BaseException:
            await _compensate_user(repos, uid, tid, identity)
            raise OnboardingFailed()
        return OnboardingResult(user_doc, tenant_doc, created=True)
    raise OnboardingFailed()
```

`_create_tenant_with_slug`:

```python
for slug in slug_candidates(slugify(name)):
    try:
        await create_tenant(repos, {"_id": tid, "name": name, "tenant_slug": slug, "timezone": tz, **DEFAULT_TENANT_CONFIG})
        return
    except SlugTaken:
        continue
raise OnboardingFailed()          # candidates exhausted
```

`DEFAULT_TENANT_CONFIG` is whatever `Tenant` defaults produce today; the service builds the dict through the `Tenant` model so validators run (requirement 6.8).

`_compensate_user` deletes the user document (partition key `tid`) and releases `oid:` and `email:` registry keys. Each delete swallows `CosmosResourceNotFoundError` and other errors so cleanup never masks the original failure, the same policy as `_release` in `provisioning.py`. `create_tenant` already releases its own slug claim and `create_user` its own claims when its own write fails, so after any failure no tenant doc, user doc or claim remains (requirement 9.1).

`_await_winner` polls `find_user_for_identity` and the tenant read every 100 ms for up to 5 s. If the user appears and the tenant exists it returns `created=False`. If the user disappears (winner rolled back) it returns `None` and the loop retries once. If the 5 s expire it raises `OnboardingFailed` (the client Retry then returns the finished result).

Why the order user-first: `create_user` claims `oid:` before any other write. Tenant-first would let two concurrent requests each create a tenant and slug, and only the user claim would reject one, with extra compensation work and a visible window where an extra tenant exists. The users container is partitioned by `tenant_id`, and `tid` is generated up front, so writing the user before the tenant document is valid.

#### Rate limiting (`app/ratelimit.py`)

No new limiter class. Add a factory that keys by `oid`:

```python
def make_identity_rate_limit_dependency(get_limiter: Callable[[], SlidingWindowRateLimiter]):
    async def dependency(identity: Identity = Depends(get_current_identity)) -> Identity:
        retry = get_limiter().check(identity.oid)
        if retry is not None:
            raise HTTPException(429, "Too many requests", headers={"Retry-After": str(retry)})
        return identity
    return dependency
```

`get_onboarding_limiter()` builds a module-level `SlidingWindowRateLimiter(limit=settings.onboarding_rate_limit, window_seconds=settings.onboarding_rate_window_seconds)` once. The limiter lives in process memory, so with several App Service instances the effective limit is per instance. The existing module docstring already notes this and it is acceptable for the goal of blocking bulk creation. The dependency returns the `Identity`, so the route does not authenticate twice.

#### Routes

`app/routers/me.py` (`GET /api/me`):

```python
@router.get("/api/me")
async def me(identity = Depends(get_current_identity), repos = Depends(get_repos)):
    user = await find_user_for_identity(repos, identity)
    if user is None:
        return {"email": identity.email, "name": identity.name, "user": None, "tenant": None}
    return {"email": identity.email, "user": serialize_user(user), "tenant": serialize_tenant(await read_tenant(...))}
```

`app/routers/onboarding.py` (`POST /api/onboarding`):

```python
class OnboardingIn(_Request):
    timezone: str | None = None        # no 422 for a bad zone: it falls back to UTC (req 6.7)

@router.post("/api/onboarding")
async def onboarding(body: OnboardingIn = Body(default_factory=OnboardingIn),
                     identity = Depends(onboarding_rate_limit), repos = Depends(get_repos), response: Response):
    try:
        result = await onboard(repos, identity, body.timezone)
    except EmailInUse:
        raise HTTPException(409, "An account with this email already exists")
    except OnboardingFailed:
        logger.exception("onboarding failed")        # details only in logs
        raise HTTPException(500, "Onboarding failed")  # no exception text in the body
    response.status_code = 201 if result.created else 200
    return {"user": ..., "tenant": ...}
```

`timezone` is typed `str | None` so any string reaches `resolve_timezone`. The model must not apply the strict timezone validator used in `TenantUpdateIn`.

`app/routers/admin_tenant.py`: `TenantUpdateIn` becomes

```python
class TenantUpdateIn(_Request):
    name: NonEmptyStr | None = None     # 1..100 chars after strip
    timezone: str | None = None         # validator unchanged when present
    # at least one of the two must be present (model_validator -> 422)
```

`update_tenant` writes only the fields that are present. A `slug` or `tenant_slug` key in the body is ignored by pydantic (extra fields are not applied) and the update copies the stored `tenant_slug` unchanged, which satisfies requirement 8.6. The `_Request` base config determines whether extras raise 422; either outcome leaves the slug unchanged. Existing clients that send only `timezone` keep working (requirement 14.2). `_serialize` is unchanged and already returns `name`.

CORS already allows the needed methods and headers. `main.py` discovers routers by scanning `app.routers`, so the two new modules are picked up without edits to `main.py`.

### Frontend

#### MSAL config (`auth/msalConfig.ts`)

```ts
const clientId = import.meta.env.VITE_ENTRA_CLIENT_ID ?? "";
const authority = import.meta.env.VITE_ENTRA_AUTHORITY
  ?? `https://login.microsoftonline.com/${import.meta.env.VITE_ENTRA_TENANT_ID ?? "organizations"}`;
const knownAuthorities = authority.includes("ciamlogin.com") ? [new URL(authority).host] : [];

auth: { clientId, authority, knownAuthorities, redirectUri: `${origin}/admin`, postLogoutRedirectUri: origin }
```

New variable `VITE_ENTRA_AUTHORITY` (for example `https://<subdomain>.ciamlogin.com/`). Without it the config is the current workforce one. `VITE_ENTRA_API_SCOPE` stays.

#### Landing (`pages/landing/AuthButtons.tsx`)

Two buttons, "Sign in" and "Get started", both call `instance.loginRedirect(loginRequest)`. Because the same External ID user flow handles sign-up and sign-in, one code path serves both (requirement 1.4). State: `error: string | null`. A rejected `loginRedirect` (including `user_cancelled`) sets the message and leaves both buttons enabled (1.6). `PlaceholderNotice` is no longer used by this component. `LandingPage` redirects authenticated visitors with `useIsAuthenticated()` → `<Navigate to="/admin" replace />` (1.5). `LandingPage.test.tsx` is updated for the new labels.

#### Admin bootstrap (`auth/AdminBootstrap.tsx`)

Placed inside `RequireAdmin` in `App.tsx`:

```tsx
<RequireAdmin><AdminBootstrap><Outlet/></AdminBootstrap></RequireAdmin>
```

```ts
type State = { phase: "loading" } | { phase: "ready"; me: Me } | { phase: "error"; message: string };
```

Flow in an effect keyed by an `attempt` counter:

1. `GET /me`. If `tenant` is not null → `ready`.
2. If `tenant` is null → `POST /onboarding` with `{ timezone: Intl.DateTimeFormat().resolvedOptions().timeZone }` → `ready` with the returned user and tenant.
3. Any failure → `error` with a message and a Retry button that increments `attempt` and re-runs from step 1 (so a retry after a half-finished earlier attempt takes the idempotent path).

`loading` renders a spinner with an accessible label in place of admin content (13.2). `ready` provides `Me` through a React context (`useMe()`), and children render. A ref guard prevents the effect from posting twice under React StrictMode double invocation. The backend is idempotent anyway.

`/api/me` and `/api/onboarding` are not under `/admin`, so `isAdminPath` must also cover them. The client is changed to an explicit `requiresAuth(path)` that is true for admin paths, `/me` and `/onboarding`.

#### API client (`api/client.ts`)

```ts
export async function apiRequest<T>(path, opts = {}) {
  const auth = requiresAuth(path);
  const send = async (forceRefresh: boolean) => {
    const token = opts.token ?? (auth && authHandlers ? await authHandlers.getToken(forceRefresh) : null);
    return doFetch(path, opts, token);
  };
  let res = await send(false);
  if (res.status === 401 && auth && authHandlers) {
    res = await send(true);                              // exactly one retry with a fresh token
    if (res.status === 401) { void authHandlers.onUnauthorized(); /* signs out */ }
  }
  return parse(res);
}
```

`AuthHandlers.getToken(forceRefresh?: boolean)` passes `forceRefresh` to `acquireTokenSilent`. `onUnauthorized` changes from `startLogin` to `logoutRedirect` (13.4: sign out after a second 401). Caller-supplied `opts.token` skips the retry. A request body is JSON-serialized so replay is safe.

#### Profile page (`pages/admin/ProfilePage.tsx`)

Route `profile` is added under `/admin` in `adminRoutes.tsx`. The page reads `GET /admin/tenant`, shows editable `name` (maxLength 100, required) and `timezone` (text input with the list from `Intl.supportedValuesOf("timeZone")` as a datalist), and a read-only link `https://booking.onekarma.ai/book/{slug}`. Save sends `PUT /admin/tenant` with `{name, timezone}`; success shows "Saved", failure shows an error and keeps the values (11.8). `ValidationError.fieldErrors` is shown next to the fields.

The public origin comes from `window.location.origin` when it is not `localhost`, otherwise the literal `https://booking.onekarma.ai`, so the displayed link is correct in development too. The path is always `/book/{slug}`.

#### Admin nav and sign-out (`AdminLayout.tsx`)

`ADMIN_NAV_LINKS` gains `{ to: "/admin/profile", label: "Profile" }`. The existing Sign out button stays; `logoutRedirect` uses `postLogoutRedirectUri = origin`, which is the Landing_Page (12.2). `AdminLayout` reads the tenant name from `useMe()` instead of issuing its own request when the context is available.

## Data Models

No new containers. Existing documents are reused.

- `registry`: `oid:{oid}` (type `oid`, `target_tenant_id`, `user_id`), `email:{sha256}`, `slug:{slug}`.
- `users` (partition `tenant_id`): `{_id, tenant_id, oid, email, role: "admin"}`.
- `tenants`: `{_id, tenant_id, name, tenant_slug, timezone, ...defaults}`.

API shapes:

```json
// GET /api/me, no tenant
{ "email": "a@b.com", "name": "A", "user": null, "tenant": null }
// GET /api/me, provisioned; POST /api/onboarding 200/201 return user+tenant
{ "email": "a@b.com", "user": {"id": "...", "email": "a@b.com", "name": "A", "role": "admin"},
  "tenant": {"id": "...", "name": "A", "tenant_slug": "a", "timezone": "Europe/Paris"} }
// PUT /api/admin/tenant
{ "name": "New name", "timezone": "Europe/Paris" }
```

The user `name` in responses is the Identity display name from the current token (the user document does not store a name today). Requirement 5.1 asks for "display name"; returning the token's value avoids a schema change.

## Error Handling

| Condition | Response |
|---|---|
| Missing/invalid/expired token, wrong issuer/audience, no `oid`, no email | 401 `Invalid or missing token` (no detail) |
| Valid token, no user, admin endpoint | 403 |
| Onboarding rate exceeded | 429 + `Retry-After` (seconds, at least 1) |
| Email already linked to a different identity | 409 |
| Any onboarding write failure | 500 `Onboarding failed`, all partial records removed, details logged |
| Slug candidates exhausted (100) | treated as failure → 500 with cleanup |
| `PUT /api/admin/tenant` empty/over-long name or bad timezone | 422, tenant unchanged |
| JWKS fetch failure | 401 (existing `JwtError`) |

Frontend: `AdminBootstrap` shows the error and Retry; `AuthButtons` shows the login error; `ProfilePage` shows the save error; the client signs out after two 401 responses.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Tests for these properties use Hypothesis (Backend, already present under `backend/.hypothesis`) and fast-check (Frontend). They run against `identity_from_claims`, the slug functions, `onboard()` with an in-memory registry/tenants/users fake that mimics Cosmos `create_item` conflict semantics, `SlidingWindowRateLimiter` with a fake clock, and `JwtValidator` with a locally generated RSA key.

### Property 1: Token verification accepts exactly the valid tokens

For any token signed with the configured JWKS key whose issuer and audience are in the configured lists and whose `exp` is in the future, validation succeeds and returns its claims. For any such token altered in exactly one respect (signature, issuer, audience, expired `exp`, or unknown `kid`), validation raises `JwtError`, and the dependency answers 401.

**Validates: Requirements 3.1, 3.2, 3.6**

### Property 2: Identity claim extraction

For any claims dict containing a non-blank string `oid`, the extracted Identity has that `oid`; its email equals the `email` claim when that is a non-blank string, otherwise the first entry of `emails` when that is a non-empty list with a non-blank string first entry; its name equals the `name` claim when present. For any claims dict with no non-blank `oid`, or with no usable `email`, `emails` entry (and no `preferred_username` containing `@`), extraction raises `IdentityError`, and the dependency answers 401.

**Validates: Requirements 3.3, 3.4, 3.5, 3.7, 3.8**

### Property 3: Slug normalization always yields a valid slug

For any Unicode string, `slugify` returns a string that matches `^[a-z0-9]+(-[a-z0-9]+)*$`, has length at most 40, and equals `business` when the input contains no ASCII letter or digit after folding.

**Validates: Requirements 8.1, 8.2**

### Property 4: Slug selection avoids reserved and taken slugs

For any business name and any set of already-claimed slugs of size under 100, the first candidate from `slug_candidates(slugify(name))` that is not in the claimed set is a valid slug, is not in `RESERVED_SLUGS`, and, when the base is not reserved and not taken, equals the base. When the base is taken, the chosen slug is `base-N` with the smallest `N >= 2` that is not taken.

**Validates: Requirements 8.3, 8.4**

### Property 5: Tenant name and timezone derivation

For any Identity and any submitted timezone string (including `None`, empty, and arbitrary text), the derived tenant name equals the display name when it is non-blank and the email local part otherwise, and the resolved timezone equals the submitted value when it is a valid IANA identifier and `UTC` otherwise.

**Validates: Requirements 6.4, 6.5, 6.6, 6.7**

### Property 6: First onboarding creates exactly one linked tenant and user

For any valid Identity with no existing user, `onboard` returns `created=True` and afterwards the stores contain exactly one tenant and one user with role `admin`; the user's `tenant_id` equals the tenant's id; the user's `oid` equals the Identity `oid`; and registry claims `oid:`, `email:` and `slug:` each resolve to those records.

**Validates: Requirements 6.3, 6.8, 6.9, 7.3, 8.5**

### Property 7: Onboarding is idempotent

For any Identity and any number n ≥ 1 of sequential `onboard` calls, the first returns `created=True`, every later call returns `created=False` with the same user and tenant ids, and the record counts after n calls equal the counts after one call.

**Validates: Requirements 7.1, 14.3**

### Property 8: Concurrent onboarding for one oid creates one tenant

For any number k ≥ 2 of concurrent `onboard` calls for the same Identity, under any interleaving of the storage operations, exactly one call returns `created=True`, all calls return the same tenant id, and the stores hold exactly one tenant, one user and one `oid:` claim.

**Validates: Requirements 7.2, 7.3**

### Property 9: Failed onboarding leaves nothing behind and can be retried

For any Identity and any single injected storage failure at any step of `onboard` (user claims, user write, each slug claim attempt, tenant write), `onboard` raises `OnboardingFailed`, and afterwards the tenants, users and registry stores equal their state before the call. A subsequent `onboard` with the failure removed behaves as a first attempt and satisfies Property 6.

**Validates: Requirements 9.1, 9.2, 9.3**

### Property 10: Rate limiter bounds requests per oid

For any sequence of timestamped requests from any set of oids with limit L and window W, the number of allowed requests per oid in any interval of length W is at most L; every rejected request returns a retry value of at least 1 and at most ceil(W); and rejections for one oid never affect another oid.

**Validates: Requirements 10.1, 10.2, 10.3**

### Property 11: Tenant update validation leaves tenant unchanged on rejection

For any update body, the update is accepted exactly when each present field is valid (name non-empty after trimming and at most 100 characters; timezone a valid IANA identifier) and at least one field is present. For any rejected body, the response is 422 and the stored tenant equals its previous state. For any accepted body, the stored `tenant_slug` is unchanged.

**Validates: Requirements 8.6, 11.5, 11.6, 11.7**

### Property 12: Client retries a 401 exactly once, then signs out

For any sequence of HTTP statuses returned to an authenticated request, the client sends at most two requests; it sends a second request only after a 401 and with a refreshed token; it calls sign-out if and only if both responses are 401.

**Validates: Requirements 13.4**

## Testing Strategy

Dual approach: example tests for wiring and UI, property tests for the properties above. Property tests run at least 100 iterations. Each carries the tag `Feature: self-service-signin, Property {n}: {title}`.

Example/unit tests (Backend, pytest):
- Settings: with only `ENTRA_*` set, validator issuers/JWKS/audiences equal today's values; with `AUTH_*` set, they are used (14.2, 3.1).
- `GET /api/me` for provisioned, unprovisioned and unauthenticated callers (5.1 to 5.3); admin endpoint with an unprovisioned identity gives 403 (4.3).
- `POST /api/onboarding`: 201 then 200 status codes, 409 for an email owned by another oid, 429 with `Retry-After`, 500 body contains no exception text.
- `.env.example` contains every new setting (15.8).

Frontend (Vitest + Testing Library, MSAL mocked):
- `AuthButtons`: both buttons call `loginRedirect`; rejection shows the error and keeps buttons enabled (1.1 to 1.6).
- `AdminBootstrap`: `/me` with tenant renders children; null tenant posts the `Intl` timezone; failure shows Retry that re-runs (6.1, 6.2, 6.10, 13.2).
- `ProfilePage`: fields, read-only link `https://booking.onekarma.ai/book/{slug}`, success and failure (11.1 to 11.4, 11.8, 11.9).
- Sign out calls `logoutRedirect` (12). `RequireAdmin` unauthenticated redirect (13.1). Bearer header on authenticated routes (13.3).

Smoke / manual (not automated, per PBT guidance for configuration and IaC): External ID tenant, app registration, scope, user flow, redirect URIs, GitHub variables, App Service settings, redeploy (Requirements 2 and 15). The Setup_Guide extension to `docs/DEPLOYMENT.md` covers these steps, including the `email` optional claim and `accessTokenAcceptedVersion = 2`.

Existing suites for public booking endpoints and admin routes run unchanged to cover Requirement 14.1.

## Open Risks

- The exact JWKS path and the issuer form in real External ID tokens should be confirmed once by decoding a token at jwt.ms and reading the openid-configuration document for the tenant. The design makes both configurable for that reason.
- If the `email` optional claim is not enabled on access tokens, every sign-in returns 401 (Requirement 3.8). The Setup_Guide lists this step first.
- The rate limiter is per process. Scale-out multiplies the effective limit.
