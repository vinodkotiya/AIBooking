# Design Document: deploy-and-onboarding

## Overview

This design moves the booking backend from MongoDB (Motor, mongomock) to Azure Cosmos DB for NoSQL, adds a public landing page, and adds Azure provisioning (Bicep) and GitHub Actions deployment. Public behavior of every existing endpoint is unchanged (Requirement 8).

Language: Python 3.11+ (backend, FastAPI, async `azure-cosmos`), TypeScript/React (frontend), Bicep (infra), YAML (GitHub Actions).

Key decisions:

| Decision | Choice | Reason |
|---|---|---|
| Partition key | `/tenant_id` on all 7 containers (Req 1.2) | Every tenant request is a single-partition operation. |
| Global uniqueness (slug, oid, email) | Claim documents in a `registry` container whose partition key value *is* the lookup key | Cosmos unique keys are scoped to one logical partition, so they cannot enforce global uniqueness. A `create_item` on a document whose `(id, partition key)` is the lookup key is atomic and global. It also gives a one-RU point read instead of a cross-partition query. |
| Double-booking | Per-resource, per-15-minute-cell Claim_Documents created before the booking | Cosmos has no multi-document transaction across a read-then-write check. Atomic `create_item` conflict (409) is the only exclusive primitive. |
| Cancel | ETag conditional replace, then delete claims | Prevents two concurrent cancels both succeeding (replaces Mongo's conditional `update_one`). |
| Production auth to Cosmos | Managed identity + Cosmos data-plane RBAC; key optional for local/emulator | No secrets in settings (Req 5.5). |
| Domain ids | Keep `bson.ObjectId` in the domain layer; the codec stores it as its 24-char hex string | Routers, `models.py`, and API ids (`str(ObjectId)`) keep working. `bson` is installed via `pymongo` solely for `ObjectId`; Motor and mongomock are removed (Req 1.6). Alternative (switching to UUID strings) would change model round-trip tests and is deferred. |
| Test double | `Fake_Container` raising the real `azure.cosmos.exceptions` types | Production code catches one set of exceptions. |

## Architecture

```mermaid
flowchart LR
  V[Visitor] --> SWA[Static Web Apps<br/>booking.onekarma.ai]
  SWA -->|VITE_API_BASE_URL| API[App Service Linux<br/>FastAPI Booking_API]
  API -->|managed identity, RBAC| COSMOS[(Cosmos DB NoSQL<br/>database: booking)]
  subgraph COSMOS
    T[tenants]:::c
    U[users]:::c
    S[services]:::c
    B[bookings]:::c
    A[availability]:::c
    SC[slot_claims]:::c
    R[registry]:::c
  end
  GH[GitHub Actions] -->|zip deploy| API
  GH -->|SWA deploy token| SWA
  classDef c fill:#eef
```

Layers in the backend after migration:

```
routers/*.py ──► app/repo (Repositories, TenantScopedRepository, BookingService, Registry)
                    │  codec (ObjectId/datetime/Decimal <-> JSON)
                    ▼
              Container protocol ──► azure.cosmos.aio ContainerProxy   (prod)
                                 └─► Fake_Container                    (tests)
```

## Components and Interfaces

### Container protocol (`app/repo/container.py`)

The narrow subset of `azure.cosmos.aio.ContainerProxy` that the code uses. `ContainerProxy` satisfies it as is. `Fake_Container` implements it (Req 3.1, 3.6).

```python
from typing import Any, AsyncIterator, Protocol
from azure.core import MatchConditions

class Container(Protocol):
    async def create_item(self, body: dict) -> dict: ...                 # 409 CosmosResourceExistsError
    async def read_item(self, item: str, partition_key: str) -> dict: ...  # 404 CosmosResourceNotFoundError
    async def replace_item(self, item: str, body: dict, *, etag: str | None = None,
                           match_condition: MatchConditions | None = None) -> dict: ...  # 412 CosmosAccessConditionFailedError
    async def delete_item(self, item: str, partition_key: str, *, etag: str | None = None,
                          match_condition: MatchConditions | None = None) -> None: ...
    def query_items(self, query: str, parameters: list[dict] | None = None,
                    partition_key: str | None = None) -> AsyncIterator[dict]: ...
```

`partition_key=None` on `query_items` means cross-partition. Only `Registry.reindex()` and the `scripts/reindex_registry.py` repair tool may call it that way (see Cross-partition lookups).

### Containers (`app/repo/specs.py`)

One table drives `scripts/init_cosmos.py` (emulator/local), the `Fake_Container` factory, and a consistency test against the Bicep file.

| Container | Partition key value | Item id | Notes |
|---|---|---|---|
| `tenants` | `tenant_id` (= tenant id) | tenant id | `tenant_id == id`. Holds `name`, `tenant_slug`, `timezone`. |
| `users` | `tenant_id` | user id | `oid`, `email` (lowercased), `role`. |
| `services` | `tenant_id` | service/provider id | `kind` = `service` or `provider` (Req 1.5). |
| `bookings` | `tenant_id` | booking id | `resource_id`, `status`, ISO UTC datetimes, `_etag` used for cancel. |
| `availability` | `tenant_id` | entry id | `service_id` or `provider_id`, `date`. |
| `slot_claims` | `tenant_id` | `"{resource_id}:{cell}"` | Claim_Documents. |
| `registry` | the lookup key itself (e.g. `slug:acme`), stored in the `tenant_id` property | same as the lookup key | Global lookup and uniqueness claims. |

Unique-key policies from Requirement 1.3 and 1.4 are still declared (`tenants`: `/tenant_slug`; `users`: `/oid`, `/email`) as defense in depth, but they only guard within one tenant partition. Global uniqueness comes from `registry` (next section). The Bicep and `init_cosmos.py` both declare them.

Indexing: default indexing policy stays (all paths). `bookings` and `availability` queries are always single-partition, so no composite index is required for the queries below except `ORDER BY c.start_datetime DESC`, which a single-field range index already supports.

### Global uniqueness and cross-partition lookups (`app/repo/registry.py`)

Problem: tenant slug resolution (public, every request) and user lookup by `oid` or `email` (every admin request) do not know the tenant partition in advance. Cosmos unique keys cannot make a slug unique across partitions.

Design: a `registry` container where each document is both a unique claim and a lookup record. Its partition key property (`tenant_id`) holds the lookup key, so `(id, partition key)` are identical.

```json
{ "id": "slug:acme",            "tenant_id": "slug:acme",            "type": "slug",  "target_tenant_id": "665f...a1" }
{ "id": "oid:0000-...-1111",    "tenant_id": "oid:0000-...-1111",    "type": "oid",   "target_tenant_id": "665f...a1", "user_id": "665f...b2" }
{ "id": "email:<sha256(email)>","tenant_id": "email:<sha256(email)>","type": "email", "target_tenant_id": "665f...a1", "user_id": "665f...b2", "email": "a@b.c" }
```

- Key safety: Cosmos ids may not contain `/ \ ? #`. Slugs are validated against `^[a-z0-9]+(-[a-z0-9]+)*$` (the same regex as the frontend `tenantSlug.ts`), emails are lowercased, stripped, and hashed with SHA-256 for the key. A slug that fails the regex in a public request returns 404 without touching Cosmos.
- Uniqueness: `create_item` of an existing key raises 409, atomically and globally. Two tenants cannot hold one slug, two users cannot hold one `oid` or `email`.
- Lookup is two point reads (about 2 RU): `registry.read_item(key, key)`, then `tenants.read_item(target_tenant_id, target_tenant_id)` or `users.read_item(user_id, target_tenant_id)`. No fan-out query.
- Provisioning is claim-first with compensation:

```python
async def create_tenant(repos, tenant: dict) -> None:           # app/tenancy/provisioning.py
    claim = {"id": f"slug:{slug}", "tenant_id": f"slug:{slug}", "type": "slug",
             "target_tenant_id": tid}
    try:
        await repos.registry.create_item(claim)                  # 409 -> SlugTaken
    except CosmosResourceExistsError:
        raise SlugTaken(slug)
    try:
        await repos.tenants.create_item(to_item(tenant))
    except Exception:
        await repos.registry.delete_item(claim["id"], claim["id"])   # compensate
        raise
```

`create_user` claims `oid:` (when present) and `email:` in a fixed order (oid, then email), creates the user in the tenant partition, and releases the claims it created if any later step fails.
- Email/oid changes (not used by the current API) must create the new claim first, then update the user, then delete the old claim.
- Cross-partition fallback: `Registry.reindex()` rebuilds registry documents from `tenants` and `users` with cross-partition queries (`SELECT * FROM c`, `enable_cross_partition_query`). It is run by `scripts/reindex_registry.py` for repair or migration from MongoDB, never on a request path. A registry miss on a request path returns 404 (public) or 403 (admin), same as today's "not found".
- Optional optimization (not required): a per-process TTL cache (60 s) for slug to tenant on the public path.

### Tenant-scoped repository (`app/tenancy/repository.py`, rewritten)

Replaces the Mongo-flavored `TenantScopedRepository`. Every call passes `partition_key=str(tenant_id)` and stamps `tenant_id` on writes; caller-supplied `tenant_id`, `id`, and `kind` are overridden or stripped (same guarantee as today, Req 1.7, 8.2).

```python
@dataclass(frozen=True)
class Cond:               # field, op, value; op in {"=", "!=", "<", "<=", ">", ">=", "IN"}
    field: str; op: str; value: Any

class TenantScopedRepository:
    def __init__(self, container: Container, tenant_id: ObjectId, kind: str | None = None): ...
    async def get(self, id: ObjectId) -> dict | None            # point read; kind mismatch -> None
    async def list(self, where: Sequence[Cond] = (), order_by: tuple[str, str] | None = None) -> list[dict]
    async def insert(self, doc: dict) -> ObjectId
    async def update(self, id: ObjectId, patch: dict) -> bool   # read, merge, replace with etag; retry 3x on 412
    async def delete(self, id: ObjectId) -> bool
```

`list` builds a parameterized query of the restricted grammar below (all values are `@pN` parameters; field names come from code, never from requests):

```
SELECT * FROM c [WHERE <cond> {AND <cond>}] [ORDER BY c.<field> ASC|DESC]
cond := c.<field> <op> @p | c.<field> IN (@p0, @p1, ...)
```

The Fake_Container supports exactly this grammar and raises `NotImplementedError` for anything else, so a query that works in tests works in Cosmos.

`get` with `kind` set returns `None` if the stored `kind` differs, preserving the current provider/service separation.

### Codec (`app/repo/codec.py`)

`to_item(doc)` and `from_item(item)` are inverse on every document the models produce:

- `_id` (ObjectId) to `id` (hex string) and back.
- ObjectId-valued fields (`tenant_id`, `service_id`, `provider_id`, `resource_id`, `user_id`, `target_tenant_id`) to hex strings and back.
- `datetime` to fixed-width UTC ISO strings (`%Y-%m-%dT%H:%M:%S.%fZ`), decoded as tz-aware UTC. Fixed width keeps string comparison equal to time ordering for range queries.
- `Decimal` (`price`) to string, back to `Decimal`. Mongo `Decimal128` is dropped.
- System fields `_rid`, `_self`, `_attachments`, `_ts` are removed; `_etag` is kept on reads and removed on writes.

`models._to_bson/_from_bson` become `_to_item/_from_item` delegating to the codec; `test_models_roundtrip.py` is retargeted.

### Repositories and dependency (`app/db.py`, `app/config.py`)

```python
class Repositories:                       # one per process, holds container handles
    tenants, users, services, bookings, availability, slot_claims, registry: Container
    def scoped(self, name: str, tenant_id: ObjectId, kind: str | None = None) -> TenantScopedRepository

def get_repos() -> Repositories            # FastAPI dependency; replaces get_db
```

`Settings` replaces `mongodb_uri` and `mongodb_db_name` with:

| Env var | Meaning |
|---|---|
| `COSMOS_ENDPOINT` | Account endpoint. |
| `COSMOS_KEY` | Optional. Empty means `DefaultAzureCredential` (managed identity in Azure). Used for the emulator. |
| `COSMOS_DATABASE` | Database name (default `booking`). |
| `FRONTEND_ORIGINS` | Comma-separated allowed CORS origins (replaces single `FRONTEND_ORIGIN`; the old name is still read as a fallback). |

`lifespan` no longer creates indexes or containers: under data-plane RBAC the identity cannot create containers. Containers come from Bicep (Azure) or `scripts/init_cosmos.py` (emulator). Startup performs one `read_item` health probe and closes the async client on shutdown. Tests override `get_repos` with a `Repositories` built from Fake_Containers.

### Booking service (`app/repo/booking_service.py`)

Claim-document scheme.

**Claim cells.** Slot starts are on a 15-minute step from window start (`step_min=15` in `compute_slots`), but window starts need not be aligned and a booking occupies `[start, buffer_end)`. Claims therefore cover every 15-minute UTC cell touched by the occupied interval, not only the start:

```python
CELL_MIN = 15
def claim_cells(start_utc, buffer_end_utc) -> range:
    s = floor(epoch_minutes(start_utc) / CELL_MIN)
    e = ceil(epoch_minutes(buffer_end_utc) / CELL_MIN)      # exclusive
    return range(s, max(e, s + 1))
def claim_id(resource_id, cell) -> str:  return f"{resource_id}:{cell}"
```

Overlapping intervals always share a cell (any common instant `t` lies in cell `floor(t/15)`, which is inside both ranges), so overlap implies claim conflict. When window starts are not 15-aligned, two non-overlapping bookings that touch the same cell also conflict. That is conservative (never a double booking, at worst a rare rejected slot) and is accepted.

**Create flow** (replaces the insert-then-rival-check in `public.create_booking`):

```python
async def create_booking(repos, tenant, service, payload, start_utc, end_utc, buffer_end, now):
    booking_id = ObjectId()
    cells = claim_cells(start_utc, buffer_end)                 # ascending order
    held: list[str] = []
    try:
        for c in cells:
            await _acquire(repos, tenant_id, resource_id, c, booking_id, held)   # create_item
        await repos.bookings.create_item(to_item(booking_doc))                   # Req 2.3
    except CosmosResourceExistsError:
        await _release(repos, tenant_id, held)
        raise SlotTaken()                                      # router -> HTTP 409 (Req 2.2)
    except BaseException:
        await _release(repos, tenant_id, held)                 # Req 2.4
        raise
```

- `_acquire` creates `{id, tenant_id, resource_id, cell, booking_id, created_at}` in `slot_claims`. On 409 it checks for an orphan: it reads the existing claim's booking; if that booking is missing or `cancelled` and the claim is older than 60 s, it deletes the claim with the claim's ETag (`IfNotModified`, so a freshly re-created claim is never deleted) and retries once. Otherwise it raises the 409.
- Cells are acquired in ascending order. When two requests overlap, they contend on the lowest shared cell, so one of them always wins and both cannot fail forever.
- `_release` deletes only the claim ids that this request created and ignores 404.
- The existing `slots_for` check before booking stays (fast path and slot validity). The claim scheme is what makes the decision race-free.
- Booking documents are stored with a pre-generated `id`, so claims can reference `booking_id` before the booking exists (used for orphan detection).

**Cancel flow** (replaces conditional `update_one` in `admin_bookings.cancel_booking`):

```python
async def cancel_booking(repos, tenant_id, booking_id):
    doc = read booking (point read, pk=tenant_id)            # 404 if missing
    if doc["status"] == "cancelled": raise AlreadyCancelled   # 409
    doc["status"] = "cancelled"
    try:
        await repos.bookings.replace_item(id, doc, etag=old_etag,
                                          match_condition=MatchConditions.IfNotModified)   # Req 2.6
    except CosmosAccessConditionFailedError:
        raise AlreadyCancelled()                              # 409, claims untouched (Req 2.7)
    for c in claim_cells(start, buffer_end):
        delete claim_id(resource_id, c)  (ignore 404)         # Req 2.5
```

If claim deletion fails after the replace, the claim is an orphan (booking `cancelled`) and the orphan rule in `_acquire` frees it on the next conflict.

### Call-site mapping (current code to new layer)

| Current call site | Current Mongo usage | New usage |
|---|---|---|
| `db.py` `get_client/get_db/create_indexes/ensure_collections` | Motor client, indexes | `get_repos()`; async `CosmosClient` created once; indexes and containers replaced by Bicep / `init_cosmos.py`. |
| `tenancy/repository.py` `TenantScopedRepository.find/get/insert/update/delete` | `col.find_one`, `insert_one`, `update_one` with `tenant_id` in filter | Same class name, new implementation on `Container`; `find(...)` cursor becomes `await list(where, order_by)`. |
| `auth/dependencies.py` `get_current_admin` | `db.users.find_one({"oid"})` then `{"email"}` | `Registry.find_user("oid", oid)` then `find_user("email", email)`; returns user doc via point read. Same 401/403 behavior; no tenant claim read. |
| `routers/public.py` `get_tenant_by_slug` | `db.tenants.find_one({"tenant_slug"})` | `Registry.find_tenant_by_slug(slug)` (2 point reads); 404 on miss or invalid slug. |
| `public.py` `get_active_service` | `find_one` with `_id, tenant_id, kind, active` | `scoped("services", tid, "service").get(id)` then `active` check. |
| `public.py` `list_services` | `find(...).to_list` | `list([Cond("active","=",True)])` on service-kind repo. |
| `public.py` `create_booking` | `insert_one`, then rival `find_one`, `delete_one` | `BookingService.create_booking` (claims). Rival check removed. |
| `domain/slot_loader.py` `slots_for(db, ...)` | `db.services.find_one` (provider), `db.availability.find`, `db.bookings.find` | `slots_for(repos, ...)`: provider via scoped `get`; availability `list([Cond("date","=",d), Cond(key,"=",resource_id)])`; bookings `list([Cond("resource_id","=",r), Cond("status","IN",["confirmed","pending"])])`. Date fields decoded by codec. Signature changes only in the first argument. |
| `routers/admin_bookings.py` `_tenant_tz_name` | `db.tenants.find_one({"_id"})` | `tenants.read_item(tid, tid)`. |
| `admin_bookings.list_bookings` | `repo.find(flt).sort(...).to_list` and `$in` | `list(where, order_by=("start_datetime","DESC"))`; service names via `Cond("id","IN",ids)`. |
| `admin_bookings.cancel_booking` | `repo.col.update_one` with `status $ne` | `BookingService.cancel_booking` (ETag). |
| `admin_providers.py` / `admin_services.py` / `admin_availability.py` | `TenantScopedRepository(db.services/availability, tenant_id, kind)` | `repos.scoped("services"/"availability", tenant_id, kind)`. `admin_providers.delete_provider` reference check: `list([Cond("kind","=","service"), Cond("provider_id","=",oid)])` limited to 1. |
| `admin_tenant.py` `get_tenant/update_tenant` | `find_one`, `find_one_and_update` | point read; read-modify-replace with ETag retry. |
| `main.py` | `create_indexes` in lifespan; one CORS origin | health probe; `FRONTEND_ORIGINS` list. |
| `tests/conftest.py` | `AsyncMongoMockClient`, `create_indexes` | `fake_repos` fixture builds `Repositories` from `Fake_Container(spec)`; `app.dependency_overrides[get_repos]`. `db`/`indexed_db` fixtures replaced; tests using `db.<coll>.insert_one(...)` for seeding move to `seed_*` helpers using the codec. |

Router handlers swap `db: AsyncIOMotorDatabase = Depends(get_db)` for `repos: Repositories = Depends(get_repos)`. Request and response schemas, status codes, and the `_serialize` helpers do not change.

### Fake_Container (`tests/fakes/fake_container.py`)

```python
class Fake_Container:
    def __init__(self, partition_key_path="/tenant_id", unique_keys: list[list[str]] = ()): ...
```

State: `dict[partition_value, dict[id, item]]`. Behavior that mirrors Cosmos (Req 3):

| Behavior | Rule |
|---|---|
| create | Item must contain the partition key property. Same `(partition, id)` raises `CosmosResourceExistsError` (409). Unique-key tuple already present in the same partition raises 409. Adds `_etag` (new uuid) and `_ts`. |
| read | Looks only inside the supplied partition. Missing raises `CosmosResourceNotFoundError` (404), including when the id exists in another partition. |
| replace | New body must keep the same partition value. Missing gives 404. With `match_condition=IfNotModified` and `etag != stored _etag` raises `CosmosAccessConditionFailedError` (412). Every successful write gets a new `_etag`. |
| delete | Same ETag rule as replace. |
| query | Parses the restricted grammar. `partition_key` given: only that partition. `None`: all partitions (cross-partition). Returns copies, never references to stored items. |
| async fidelity | Every operation does `await asyncio.sleep(0)` before applying its (atomic) effect so concurrent tasks interleave as with network calls. |
| fault injection | `fail_on(op, nth, exc)` hook for compensation tests. |
| call log | Records `(op, partition_key)` so tests can assert every tenant call was partition-scoped. |

Exceptions are the real `azure.cosmos.exceptions` classes, constructed with `status_code` and `message`, so production `except` clauses run unchanged.

## Frontend: landing page and routing

New files:

```
src/lib/routing.ts                 classifyLocation(location): "admin" | "booking" | "landing" | "other"
src/pages/landing/LandingPage.tsx  page composition
src/pages/landing/Hero.tsx         headline, description, free statement
src/pages/landing/AuthButtons.tsx  Sign up / Sign in buttons + placeholder state
src/pages/landing/PlaceholderNotice.tsx   role="status" message
src/pages/landing/FeatureList.tsx  short list of benefits (no prices)
```

`classifyLocation` is pure and reuses `resolveTenantSlug`:

```ts
export function classifyLocation(loc: {pathname: string; search: string}): RouteKind {
  if (loc.pathname === "/admin" || loc.pathname.startsWith("/admin/")) return "admin";
  if (/^\/book\/[^/]+\/?$/.test(loc.pathname)) return "booking";
  if (loc.pathname === "/" || loc.pathname === "") {
    return new URLSearchParams(loc.search).has("t") ? "booking" : "landing";
  }
  return "other";
}
```

`/?t=<anything>` stays on the booking flow, including an invalid slug (existing message "Please choose a tenant to start booking."), so Requirement 4.6 behavior is unchanged. Only a missing `t` gives the landing page.

`publicRoutes.tsx`: the `/` route element becomes `RootRoute`:

```tsx
function RootRoute() {
  const location = useLocation();
  return classifyLocation(location) === "landing" ? <LandingPage /> : <TenantFlow />;
}
```

`/book/:slug` and `/admin` (RequireAdmin, MSAL) are untouched (Req 4.7, 4.8).

Layout: `App.tsx` wraps pages in `max-w-screen-sm`, too narrow for a Calendly-style hero. `App` computes `classifyLocation(useLocation())` and renders the landing element without the narrow wrapper (it uses its own responsive container); other routes keep the wrapper.

`AuthButtons` holds `useState<"signup"|"signin"|null>`; clicking sets it and renders `PlaceholderNotice` ("Sign up is coming soon" / "Sign in is coming soon"). The component imports no API client and no MSAL (Req 4.3). Copy states the service is free ("Free to use") and contains no pricing, currency, plan, or payment text (Req 4.4, 4.5).

`staticwebapp.config.json` already rewrites unknown paths to `/index.html`, so no change is needed; `/` serves the SPA and the client decides.

## Infrastructure (Bicep, `infra/`)

```
infra/
  main.bicep               scope: resourceGroup; params + module wiring + outputs
  modules/cosmos.bicep     account, sql database, 7 containers, unique key policies
  modules/appservice.bicep plan (Linux, B1 default), web app (PYTHON|3.11), identity, app settings
  modules/staticwebapp.bicep  Microsoft.Web/staticSites (Free/Standard)
  modules/rbac.bicep       Cosmos sqlRoleAssignments (Built-in Data Contributor 00000000-0000-0000-0000-000000000002) for the web app identity
  modules/domain.bicep     Microsoft.Web/staticSites/customDomains
  main.bicepparam          non-secret defaults (names, domain)
scripts/deploy.ps1, scripts/deploy.sh   az wrappers
```

`main.bicep` parameters: `location` (region), `namePrefix`, `customDomain` (default `booking.onekarma.ai`), `bindCustomDomain` (bool, default `false`), `entraTenantId`, `entraClientId`. Subscription and resource group are deploy-time inputs of the az commands (Req 5.4):

```
az account set --subscription <SUBSCRIPTION_ID>
az group create -n <RG> -l <REGION>
az deployment group create -g <RG> -f infra/main.bicep -p namePrefix=<x> entraTenantId=<..> entraClientId=<..>
```

Wiring and order: `staticwebapp` and `cosmos` first; `appservice` receives the Cosmos endpoint, database name, and `FRONTEND_ORIGINS = https://<swa default hostname>,https://<customDomain>`; `rbac` receives the web app's system-assigned `principalId` and the Cosmos account; `domain` runs only when `bindCustomDomain` is true.

App settings set by the template: `COSMOS_ENDPOINT`, `COSMOS_DATABASE`, `FRONTEND_ORIGINS`, `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, `SCM_DO_BUILD_DURING_DEPLOYMENT=true`; no `COSMOS_KEY` and no secret literals (Req 5.5). Startup command `bash startup.sh`. `disableLocalAuth` on Cosmos is `true` in Azure (identity only).

CORS (Req 5.6): applied by the FastAPI `CORSMiddleware` from `FRONTEND_ORIGINS`. The App Service platform CORS blade is left unset so two layers do not emit duplicate `Access-Control-Allow-Origin` headers.

Outputs: `apiUrl`, `staticWebAppName`, `staticWebAppDefaultHostname`, `cosmosEndpoint`, and `dnsRecords` (Req 6.2):

```
[{ type: "CNAME", name: "booking", value: "<swa default hostname>", ttl: 3600 }]
```

## Custom domain steps (`booking.onekarma.ai`)

1. Deploy with `bindCustomDomain=false` (default). Read the `dnsRecords` output.
2. At the DNS provider for `onekarma.ai`, create `CNAME booking -> <swa default hostname>` (Req 6.3). For a subdomain, the CNAME alone validates ownership. If the provider cannot hold the CNAME before binding, use TXT validation: `az staticwebapp hostname set --validation-method dns-txt-token`, add the returned TXT, then add the CNAME.
3. Wait until `nslookup booking.onekarma.ai` resolves to the SWA hostname.
4. Re-run the same deployment with `-p bindCustomDomain=true` (idempotent). Static Web Apps issues and renews a free managed certificate (Req 6.1).
5. If binding fails because DNS is not yet resolvable, wait for propagation and repeat step 4 (Req 6.4).
6. Add `https://booking.onekarma.ai` as a SPA redirect URI on the Entra app registration (manual; SSO setup is otherwise out of scope).

## GitHub Actions (`.github/workflows/deploy.yml`)

Single workflow on `push` to `main`:

```yaml
jobs:
  test:      # backend pytest on Fake_Container (no Azure)
    steps: checkout, setup-python 3.11, pip install -r backend/requirements.txt, pytest
  deploy-backend:
    needs: test                      # Req 7.5
    permissions: { id-token: write, contents: read }
    steps: checkout, azure/login@v2 (OIDC: AZURE_CLIENT_ID, AZURE_TENANT_ID, AZURE_SUBSCRIPTION_ID secrets),
           zip backend/ (excluding .venv, tests, .hypothesis), azure/webapps-deploy@v3 (app-name from vars.API_APP_NAME)
  deploy-frontend:
    needs: test
    steps: checkout, setup-node, npm ci, npm run build with env
           VITE_API_BASE_URL=${{ vars.API_BASE_URL }}, VITE_ENTRA_CLIENT_ID, VITE_ENTRA_TENANT_ID;
           Azure/static-web-apps-deploy@v1 (azure_static_web_apps_api_token: secrets.AZURE_STATIC_WEB_APPS_API_TOKEN,
           app_location: frontend/dist, skip_app_build: true)
```

Credentials come from GitHub secrets only (Req 7.4); non-secret values (API URL, app name, Entra ids) are repository variables. `API_BASE_URL` is the Booking_API URL, passed as a build-time variable (Req 7.3). The two deploy jobs run in parallel after tests pass.

## Data Models

Domain models in `models.py` are unchanged apart from the codec swap. Stored shapes:

```json
// bookings
{ "id": "<hex>", "tenant_id": "<hex>", "service_id": "<hex>", "resource_id": "<hex>",
  "customer_name": "...", "customer_email": "...", "customer_phone": null,
  "start_datetime": "2025-03-04T10:00:00.000000Z", "end_datetime": "...", "buffer_end_datetime": "...",
  "status": "confirmed", "payment_url": null, "created_at": "...", "_etag": "..." }
// slot_claims
{ "id": "<resource_id>:<cell>", "tenant_id": "<hex>", "resource_id": "<hex>", "cell": 1234567,
  "booking_id": "<hex>", "created_at": "..." }
```

## Error Handling

| Condition | Result |
|---|---|
| Claim `create_item` 409 (live booking) | HTTP 409 "Slot is no longer available"; held claims released; no booking written. |
| Booking write fails after claims | Claims released, original error propagates (HTTP 500). |
| Claim release fails | Logged; orphan reclaimed by the orphan rule on next conflict. |
| Cancel ETag mismatch (412) | HTTP 409 "Booking already cancelled"; claims untouched. |
| `update` 412 on tenant/service patch | Re-read and retry up to 3 times, then HTTP 409. |
| Registry miss | Public: 404 "Tenant not found". Admin: 403 "No user record". Invalid slug characters: 404 without a Cosmos call. |
| Slug/oid/email claim conflict during provisioning | `SlugTaken` / `UserExists`; no tenant or user document remains. |
| Cosmos 429 | The SDK retries with its built-in policy; if exhausted, HTTP 503. |
| Unsupported query in Fake_Container | `NotImplementedError` (test-time failure). |
| Bicep: DNS not resolvable | Re-run with `bindCustomDomain=true` after propagation. |

## Testing Strategy

- Property tests (Hypothesis, minimum 100 iterations each) run against Fake_Container, tagged `Feature: deploy-and-onboarding, Property N: <text>`; the TypeScript routing property uses fast-check.
- Unit/example tests: landing component content and placeholder behavior (Req 4.2-4.5), settings parsing, `FRONTEND_ORIGINS` parsing, repository call order (claim before booking), existing backend suite re-run on Fake_Container (Req 3.7, 8).
- Smoke tests: `az bicep build infra/main.bicep`, a test that every `CONTAINER_SPECS` entry appears in Bicep with `/tenant_id`, grep for `motor|mongomock` in code and requirements, `actionlint` on the workflow.
- Integration (optional, not in CI by default): contract tests of the same Container-level cases against the Cosmos emulator to detect Fake_Container drift.
- PBT is not used for Bicep, workflows, or UI rendering (IaC, configuration, layout).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Reflection: prework items 2.2 and 2.8 are merged into one exclusivity property; 2.5 and 2.7 are merged into one cancel property; 1.3 and 1.4 are merged into one registry uniqueness property; 1.7 and 8.2 are merged into one tenant-scoping property, kept separate from the container-level partition property (3.4) because they test different layers. Properties for 3.2/3.3/3.5 stay separate because they have different failure modes.

### Property 1: Claim exclusivity under concurrency

For any resource and any set of concurrent booking requests whose occupied intervals `[start, buffer_end)` are generated (including identical slots and partially overlapping slots), after all requests complete, the live (`confirmed` or `pending`) bookings of that resource are pairwise non-overlapping, every request that did not create a booking received HTTP 409, and for N requests on the identical slot exactly one succeeds.

**Validates: Requirements 2.1, 2.2, 2.8**

### Property 2: Claim ids are deterministic and cover overlap

For any resource and any two occupied intervals on that resource that overlap, the sets of claim ids derived from them share at least one id, and for any one interval the derived claim ids are identical across repeated calls.

**Validates: Requirements 2.1, 2.8**

### Property 3: Booking failure leaves no claims

For any booking request and any single injected failure at any step (the n-th claim write or the booking write), no Claim_Document created by that request and no booking document remains, and a later request for the same slot succeeds.

**Validates: Requirements 2.3, 2.4**

### Property 4: Cancel releases claims, stale ETag does not

For any confirmed booking, cancelling it deletes all its claim documents so the same slot can be booked again; and for any booking whose stored ETag changed between the read and the conditional replace, cancel returns HTTP 409 and all of its claim documents remain.

**Validates: Requirements 2.5, 2.6, 2.7**

### Property 5: Fake_Container create conflicts and ETag preconditions

For any item and any sequence of writes, creating an item whose id already exists in the same partition raises a 409-equivalent error (and succeeds if the partition differs), every successful write changes `_etag`, and a replace or delete that supplies a stale ETag raises a 412-equivalent error while one that supplies the current ETag succeeds.

**Validates: Requirements 3.2, 3.3**

### Property 6: Fake_Container partition restriction

For any set of items spread over multiple partitions and any partition value `p`, a point read or query scoped to `p` returns only items whose partition value is `p`, and a point read of an existing id under a different partition value raises a 404-equivalent error.

**Validates: Requirements 3.4**

### Property 7: Fake_Container unique keys are per partition

For any container with a configured unique key path and any two items, creation is rejected exactly when both items are in the same partition and share the unique key value; items in different partitions with equal values are accepted.

**Validates: Requirements 3.5**

### Property 8: Repository calls are tenant-scoped

For any two tenants with arbitrary data and any repository operation (get, list with arbitrary conditions, insert, update, delete) performed as tenant A, every Fake_Container call carries tenant A's partition key, no result contains tenant B documents, writes carry tenant A's `tenant_id` even if the input supplied another, and tenant B's data is unchanged.

**Validates: Requirements 1.7, 8.2**

### Property 9: Registry uniqueness and lookup

For any sequence of tenant and user provisioning calls with arbitrarily colliding slugs, `oid` values, and emails (compared after normalization), at most one tenant holds each slug and at most one user holds each `oid` and each email, a rejected call leaves no tenant, user, or claim document behind, and for every accepted tenant or user the registry lookup returns exactly that record.

**Validates: Requirements 1.3, 1.4**

### Property 10: Codec round trip

For any valid tenant, user, service, provider, booking, or availability model, decoding the encoded item yields an equivalent model (ObjectIds, tz-aware datetimes, decimals, and times preserved), and for any two datetimes the encoded strings compare in the same order as the datetimes.

**Validates: Requirements 1.1, 8.1**

### Property 11: Landing and booking routing

For any pathname and query string, `classifyLocation` returns `landing` exactly when the path is `/` and the query has no `t` parameter, `booking` for `/book/<segment>` and for `/` with a `t` parameter, `admin` for `/admin` and paths under it, and never `landing` for any other input.

**Validates: Requirements 4.1, 4.6, 4.7, 4.8**
