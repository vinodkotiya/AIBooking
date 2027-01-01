# Design Document: manage-booking-emails

## Overview

Customers get a private manage link for every booking. The link opens a public page where they can add the booking to a calendar, cancel it or move it to another time, within a tenant cutoff. The emails are redesigned (table layout, subject with service, date and time, Reply-To, calendar links, `.ics` attachment), and a "find my booking" box emails the links again without revealing whether bookings exist.

Languages: Python (FastAPI, Pydantic, Hypothesis) and TypeScript (React 18, Vite, Tailwind/shadcn, Vitest, fast-check).

Main decisions:

| Decision | Choice | Reason |
| --- | --- | --- |
| Token | `secrets.token_urlsafe(32)` (43 chars). The booking stores only `manage_token_hash` (SHA-256 hex). | A database leak does not expose working links. |
| Lookup | Registry document `manage:{hash}` (id and partition key are the same string, like the existing `slug:` and `oid:` documents) with `target_tenant_id` and `booking_id`. | The public URL has no tenant slug. A point read finds the tenant, then a point read in the tenant partition finds the booking. No cross-partition query. |
| Several tokens per booking | Every email that cannot reuse the raw token issues a new token (new registry document). Earlier tokens stay valid until expiry. | The raw token is not stored, so a later email (confirm, remind, reschedule) cannot recover the one sent earlier. Rotating would break links in older emails. |
| Expiry | `manage_expires_at` on the booking (end + 90 days), checked on every lookup. The registry document carries no expiry. | One source of truth. A reschedule extends the expiry without touching registry documents. |
| Registry write order | Registry document first, then the booking, best-effort delete when the booking write fails. | The link is never missing when the booking exists. A leftover registry document points to no booking and resolves to 404. |
| ICS link in emails | `{Manage_Link}?action=ics`, and the Manage_Page starts the download from the API. | The backend does not know the public API host (the Static Web App and the App Service are separate hosts). The `.ics` file is also attached to customer emails. |
| Booking_Ref | Last 8 characters of the ObjectId, uppercased. | The first 8 characters of an ObjectId are the creation timestamp in seconds, so two bookings in the same second would share a ref. The last 4 bytes hold one random byte and a counter. |
| Reschedule | Claim new cells (those not already held), etag replace, release old cells that are no longer needed. | Never leaves the booking without a claimed slot. A failure releases only what this attempt claimed. |
| Cancel race | `cancel_booking` already uses an etag. The manage cancel retries once after a conflict. | A concurrent reschedule changes the etag; `cancel_booking` maps that to `AlreadyCancelled`, so the router re-reads and retries. |
| Rate limits | New dedicated limiters (manage API 60/min per IP; manage-links 10 per 15 min per IP and 3 per 15 min per tenant and email hash). | The existing 10/min public limiter is too tight for a page that loads details, dates and slots. |
| Email lookup | Query in the tenant partition with `LOWER(c.customer_email) = @email`. | `customer_email` is stored as typed (`EmailStr` lowercases only the domain). |
| Reply-To | Same address on all audiences: `business_email`, else `notification_email`, else none. | Matches the request; admins and providers can still read the customer address in the email's first line. |
| Cancelled emails | No calendar links, no attachment. The `.ics` endpoint still serves the `METHOD:CANCEL` file for an existing token. | Matches the request ("calendar links omitted for cancelled emails"). |

Research notes:
- ACS Email message dict. The installed `azure-communication-email` 1.1.0 documents `replyTo: [{address, displayName}]` and `attachments: [{name, contentType, contentInBase64, contentId}]` in the `begin_send` message template (`_operations.py`). Both are supported, so the `.ics` attachment is implemented, not link-only. ACS limits the total message size, which is far above the few hundred bytes of an `.ics`.
- iCalendar (RFC 5545, [datatracker](https://datatracker.ietf.org/doc/html/rfc5545)): lines end with CRLF, content lines are folded at 75 octets with CRLF plus one space, text values escape backslash, semicolon, comma and newline, and a cancelled event uses `METHOD:CANCEL`, `STATUS:CANCELLED` and a higher `SEQUENCE` (content rephrased for compliance with licensing restrictions).
- Calendar deep links: Google uses `calendar/render?action=TEMPLATE&text&dates&details&location`, Outlook.com uses `calendar/0/deeplink/compose?path=/calendar/action/compose&rp=/calendar&subject&startdt&enddt&body&location`.
- Email client rules used by the template: tables for layout, inline styles, no external CSS, `<meta name="color-scheme" content="light dark">` plus explicit colors on every container (dark-mode-safe), 600px maximum width.

## Architecture

```mermaid
flowchart LR
  subgraph Public
    PB[POST bookings] --> BS[BookingService.create_booking]
    PB --> MT[ManageTokens.issue]
    MT --> REG[(registry manage:hash)]
    BS --> BK[(bookings + slot_claims)]
    PB --> N[notify.schedule created]
  end
  subgraph Manage API
    G[GET manage/token] --> R[ManageTokens.resolve]
    C[POST cancel] --> R
    RS[POST reschedule] --> R
    ICS[GET calendar.ics] --> R
    D[GET dates and slots] --> R
    R --> REG
    R --> BK
    C --> BS2[cancel_booking]
    RS --> BS3[reschedule_booking]
    BS2 --> N2[notify cancelled]
    BS3 --> N3[notify rescheduled]
  end
  ML[POST manage-links] -. background .-> Q[query tenant partition by email]
  Q --> MT2[issue token per booking] --> E[send one links email]
  N & N2 & N3 --> T[Email_Templates + ICS_Builder + Link_Builder]
  T --> S{{EmailSender: replyTo, attachments}}
```

Reschedule sequence:

```mermaid
sequenceDiagram
  participant C as Customer
  participant A as Manage_API
  participant B as BookingService
  participant K as slot_claims
  C->>A: POST reschedule {start_datetime}
  A->>A: resolve token, check can_reschedule, slots_for contains start
  A->>B: reschedule_booking(new times)
  B->>B: read booking + etag, compute new_cells, old_cells
  B->>K: create claims for new_cells minus old_cells
  alt a claim exists
    B->>K: release claims created in this attempt
    B-->>A: RescheduleConflict
    A-->>C: 409 That time was just taken
  else all claimed
    B->>B: replace booking (IfNotModified etag)
    alt etag or write fails
      B->>K: release claims created in this attempt
      B-->>A: error (409 conflict or 503)
    else saved
      B->>K: release old_cells minus new_cells (best effort)
      B-->>A: updated booking
      A->>A: schedule rescheduled emails
      A-->>C: 200 details
    end
  end
```

## Components and Interfaces

### Backend

#### Settings (`app/config.py`)

```python
public_base_url: str = "https://booking.onekarma.ai"
# property public_base_url_clean: strip trailing "/"; fall back to the default (and log one warning)
# when the value is neither https nor http on localhost/127.0.0.1
```

`backend/.env.example` gets `PUBLIC_BASE_URL=https://booking.onekarma.ai` with a comment that local development uses `http://localhost:5173`. `infra/modules/appservice.bicep` gets `param publicBaseUrl string = 'https://booking.onekarma.ai'` mapped to the app setting `PUBLIC_BASE_URL`; `infra/main.bicep`, `main.bicepparam` and the generated `main.json` pass it through. `docs/DEPLOYMENT.md` gets a subsection under section 11: set `PUBLIC_BASE_URL` in production only when the public site is not `https://booking.onekarma.ai`.

#### Validation and models

- `app/domain/validation.py`: `validate_cutoff_hours(v)` returns an int from 0 to 720 or raises `ValueError`. `business_phone` reuses `validate_contact_phone`; `business_email` reuses `validate_contact_email`.
- `Tenant` and `TenantUpdateIn` get `business_phone`, `business_email` (empty string clears, detected with `model_fields_set`) and `cancellation_cutoff_hours: StrictInt | None` (`ge=0`, `le=720`). The "at least one field" check counts the new fields.
- `Booking` gets `manage_token_hash: str | None`, `manage_expires_at: datetime | None`, `rescheduled_at: datetime | None`, `reschedule_count: int = 0`.
- `app/repo/codec.py`: add `manage_expires_at` and `rescheduled_at` to `DATETIME_FIELDS`.
- `admin_tenant.py`: `_serialize` returns the three fields (`cancellation_cutoff_hours` defaults to 24); the PUT sets or removes them like `notification_email`.
- The public tenant response is unchanged (allowlist), which keeps the three fields private.

#### `app/repo/manage_tokens.py`

```python
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43,64}$")
MANAGE_TTL = timedelta(days=90)

def new_token() -> str                      # secrets.token_urlsafe(32)
def hash_token(token: str) -> str           # sha256 hex
def registry_key(token_hash: str) -> str    # "manage:" + hash
def expiry_for(end_datetime: datetime) -> datetime   # end + 90 days

class ManageTokens:
    def __init__(self, repos): ...
    async def issue(self, tenant_id, booking_id) -> str
        # create registry doc {id: key, tenant_id: key, type: "manage",
        # target_tenant_id, booking_id}; returns the raw token
    async def delete(self, token: str) -> None          # best effort (rollback)
    async def resolve(self, token: str, now: datetime) -> ResolvedBooking | None
        # malformed -> None; point read registry; point read booking in tenant partition;
        # booking id must match; expiry (stored or end + 90 days for legacy) must not be past -> else None
```

`ResolvedBooking` holds `tenant_id`, the raw booking document and its `_etag`. `resolve` never raises for "not found" cases; Cosmos errors other than 404 propagate (the existing 503 handler maps them).

#### `app/domain/manage_rules.py` (pure)

```python
def booking_ref(booking_id) -> str                  # last 8 chars, upper
def mask_email(email: str) -> str                   # "j***@gmail.com"
def evaluate(status, start_utc, cutoff_hours, now, service_ok: bool) -> ManageState
# ManageState(can_cancel, can_reschedule, reason: None|"cancelled"|"past"|"cutoff"|"unavailable")
# live = status in (pending, confirmed); within = now + cutoff_hours h <= start
# cancelled -> past (start <= now) -> cutoff (not within) -> unavailable (reschedule only)
```

#### `app/email/formatting.py` (pure, locale independent)

```python
def long_date(d: datetime) -> str        # "Thursday, 22 January 2026"
def short_date(d: datetime) -> str       # "Thu 22 Jan"
def clock(d: datetime) -> str            # "10:00 AM" (12-hour, no leading zero, AM/PM)
def time_range(start: datetime, end: datetime) -> str   # "10:00 AM – 10:30 AM (PST)"
def tz_abbrev(d: datetime) -> str        # tzname(); numeric names like "+03" become "UTC+03:00"
```

All use fixed English tables, never `strftime("%A")`, so the output does not depend on the server locale.

#### `app/email/links.py` (Link_Builder, pure)

```python
def manage_url(base: str, token: str) -> str                 # base + "/manage/" + token
def action_url(base, token, action: Literal["cancel","reschedule","ics"]) -> str
def book_again_url(base, slug) -> str
def map_url(address: str) -> str | None                      # https only
def google_calendar_url(ev: CalendarEvent) -> str
def outlook_calendar_url(ev: CalendarEvent) -> str
def calendar_links(base, token, ev) -> dict[str, str]        # {"google", "outlook", "ics"}
```

`CalendarEvent` carries title, start and end (UTC), location, description (including the Manage_Link).

#### `app/email/ics.py` (ICS_Builder, pure)

```python
def escape_text(s: str) -> str          # \ ; , and newline escaped
def fold_line(line: str) -> list[str]   # <= 75 octets per physical line, never splits a UTF-8 character
def build_ics(ev: IcsEvent) -> str      # CRLF endings; METHOD, STATUS, SEQUENCE rules from Requirement 7
```

`IcsEvent`: booking id, host, start/end UTC, summary, location, description, status (`confirmed`, `pending`, `cancelled`), `reschedule_count`, `now` for `DTSTAMP`. Tests include a small `parse_ics` helper (unfold, split, unescape) so the round trip can be checked.

#### `app/email/sender.py`

```python
@dataclass(frozen=True)
class EmailAttachment: name: str; content_type: str; content: bytes

@dataclass(frozen=True)
class EmailMessage:
    to: str; subject: str; text: str; html: str
    reply_to: str | None = None
    attachments: tuple[EmailAttachment, ...] = ()
```

`AcsEmailSender._send_sync` adds `"replyTo": [{"address": reply_to}]` when `reply_to` is set and `"attachments": [{"name", "contentType", "contentInBase64"}]` (`base64.b64encode(...).decode()`) when attachments exist. Defaults keep every existing call site and the fake sender working.

#### `app/email/templates.py`

`BookingEmailData` gains fields with defaults so old tests still construct it: `event` now includes `"rescheduled"`; `customer_email`, `customer_phone`, `end_local`, `session_type`, `location`, `meeting_link`, `booking_ref`, `logo_url`, `business_phone`, `business_email`, `slug`, `manage_url`, `calendar_links`, `public_base_url`.

```python
def render_subject(data) -> str
def render_booking_email(data, audience) -> tuple[str, str, str]   # subject, text, html
def render_manage_links_email(tenant_name, logo_url, business_phone, business_email, items) -> tuple[str, str, str]
```

HTML structure: outer 100% table with page background, an inner 600px table with white card background and explicit dark text, header (logo and business name), headline and status line, greeting, a two-column rows table (label in a muted explicit color, value in the text color), a button row (Manage booking, Reschedule, Cancel booking, calendar links) built from bulletproof `<a>` cells with explicit background and text color, footer lines, and the logo again in the footer. Every dynamic value goes through `html.escape(..., quote=True)`. A `_https(url)` guard (existing `is_https_url`, plus `http://localhost` and `http://127.0.0.1` only for manage and book-again links when the base URL is local) decides whether an `href` or `src` is written at all.

Headline text by event: confirmed "Your booking is confirmed", created+pending "We received your booking" (payment pending), cancelled "Your booking was cancelled", rescheduled "Your booking was rescheduled", reminder "Reminder: your upcoming booking". The status line states `Status: Confirmed | Pending payment | Cancelled`.

Subject (`render_subject`): `{label}: {service} – {short_date} at {clock}` where label is `Booking Confirmed`, `Booking Received – Payment Pending`, `Booking Cancelled`, `Booking Rescheduled` or `Reminder`; passed through `safe_text`.

#### `app/email/notify.py`

- `build_email_data` fills the new fields (tenant `logo_url` through `is_https_url`, service `session_type`, `location`, `meeting_link` only when status is `confirmed`, end time in the tenant zone, `booking_ref`).
- `resolve_reply_to(tenant)` returns `business_email` if `is_valid_email`, else `notification_email` if valid, else `None`.
- `send_booking_emails(repos, tenant_id, booking, event, sender=None, manage_token=None)`: for the customer audience (event not cancelled) obtains a token (`manage_token` argument for `created`, else `ManageTokens.issue`; failure is logged and the links are left out), builds `calendar_links` and the `.ics` attachment (error logged, attachment dropped); sets `reply_to` on every message.
- For old bookings without `manage_token_hash` (reminder, confirm, reschedule), the issue step also stores `manage_token_hash` and `manage_expires_at` on the booking with an etag replace (one retry, failures logged).
- `schedule_booking_email(..., manage_token=None)` forwards the token for the created event.
- `send_manage_links_email(repos, tenant, email, bookings)` renders and sends the links email (no attachment).

#### `app/repo/booking_service.py`

```python
class RescheduleConflict(Exception): ...      # new cell taken, or the booking changed
class NotReschedulable(Exception): ...        # cancelled

async def reschedule_booking(self, tenant_id, booking_id, resource_id,
        new_start, new_end, new_buffer_end, now) -> dict
```

Steps: read the booking and etag; `NotReschedulable` when cancelled; `old_cells = claim_cells(old_start, old_buffer_end)`, `new_cells = claim_cells(new_start, new_buffer_end)`; `_acquire` every cell in `new_cells - old_cells` using the booking's own id (a `SlotTaken` becomes `RescheduleConflict` after releasing `held`); replace the booking with the new times, `rescheduled_at`, `reschedule_count + 1`, `manage_expires_at = expiry_for(new_end)` and `IfNotModified`; on `CosmosAccessConditionFailedError` release `held` and raise `RescheduleConflict`; on any other error release `held` and re-raise; after success `_release` the claim ids of `old_cells - new_cells`. The booking counter is not touched.

#### `app/routers/manage.py` (new)

`router = APIRouter(prefix="/api/public/manage")` with `Depends(manage_rate_limit)` and a response header `Cache-Control: no-store` set by a small dependency.

| Route | Behavior |
| --- | --- |
| `GET /{token}` | resolve, load tenant, service, provider, build the allowlisted view |
| `GET /{token}/calendar.ics` | `build_ics`, `text/calendar; charset=utf-8`, `Content-Disposition` |
| `POST /{token}/cancel` | check live and cutoff, `cancel_booking`, retry once on `AlreadyCancelled` when the re-read booking is still live, schedule `cancelled` emails |
| `GET /{token}/available-dates` | `can_reschedule` check, `available_dates` for the booking's provider and duration |
| `GET /{token}/slots` | same for one date |
| `POST /{token}/reschedule` | check, `slots_for` contains the start, `reschedule_booking`, schedule `rescheduled` emails |

`links_router = APIRouter(prefix="/api/public/tenants")` has `POST /{slug}/manage-links` with the per-IP and per-email limiters. It validates the email with `is_valid_email`, resolves the tenant (404 when unknown), checks both limiters (429), schedules `send_manage_links_task(...)` and returns `202` with the fixed message. The task runs the query:

```python
repos.bookings.query_items(
    query="SELECT * FROM c WHERE LOWER(c.customer_email) = @email "
          "AND c.status IN ('pending', 'confirmed') AND c.end_datetime > @now "
          "AND c.schema_version = @sv ORDER BY c.start_datetime ASC",
    parameters=[...], partition_key=str(tenant_id))
```

Items are decoded with `from_item`, cut to 10 and handed to `send_manage_links_email`. All errors are logged with the error type only.

`app/main.py` includes both routers. `app/ratelimit.py` adds `manage_rate_limit` (60 per 60 s per IP), `get_manage_links_ip_limiter` (10 per 900 s) and `get_manage_links_email_limiter` (3 per 900 s, key `sha256(slug + ":" + email.lower())`), plus a `prune` step inside `check` that drops empty deques so the key map stays bounded.

#### `app/routers/public.py`

`create_booking` pre-generates the booking `_id`, issues the token first (`ManageTokens.issue`, failure logged and the token omitted), sets `manage_token_hash`, `manage_expires_at`, `reschedule_count = 0` on the document, creates the booking (best-effort `ManageTokens.delete` when creation raises), then schedules the `created` email with the raw token and returns the existing fields plus:

```json
{"manage_token": "…|null", "manage_url": "…|null", "booking_ref": "A1B2C3D4",
 "customer_email": "…", "calendar_links": {"google": "…", "outlook": "…", "ics": "…"} }
```

`calendar_links` uses the Manage_Link for `ics` and is `null` when the token is `null`. The `payment_url` field and the 201 status are unchanged.

### Frontend

- `src/api/manageApi.ts`: types `ManageDetails`, `ManageReason`, `CalendarLinks`; `getManage(token)`, `cancelManage(token)`, `getManageDates(token, from, days)`, `getManageSlots(token, date)`, `rescheduleManage(token, startIso)`, `icsDownloadUrl(token)` (same base as `apiRequest`), `requestManageLinks(slug, email)`. 404 maps to `NotFoundError`, 409 to `ConflictError` (existing client classes), 429 to `RateLimitError`.
- `src/pages/public/manage/ManagePage.tsx`: state machine `loading | not-found | error | details | cancel-confirm | cancelled | reschedule | reschedule-confirm | rescheduled`, themed with `TenantScope` and `AppHeader`/`HeaderTitle`; reads `useParams().token` and `useSearchParams().action`.
- `src/pages/public/manage/manageView.ts` (pure): `viewModel(details)` returns `{ showCalendar, showReschedule, showCancel, reasonText, contactLine }`. Property tests target this function.
- `src/pages/public/manage/CancelDialog.tsx` (shadcn `Dialog`), `RescheduleView.tsx` (SlotPicker with manage fetchers, then confirm step).
- `src/components/CalendarButtons.tsx`: three outline buttons ("Google Calendar", "Outlook", "Apple / ICS") rendered with `<a target="_blank" rel="noopener noreferrer">`, `min-h-11`; used by both the Manage_Page and the Confirmation_Screen. The ICS button uses `icsDownloadUrl(token)`.
- `SlotPicker` gets an optional `fetchers?: { dates, slots }` prop defaulting to the public API functions, so the manage reschedule view reuses `SlotPicker` and `DateStrip` without a copy.
- `Confirmation.tsx` gets `onBookAnother`, `manageToken`, `calendarLinks`, `customerEmail`, adds the summary rows already shown, `CalendarButtons`, the "Cancel or reschedule" link and the "A confirmation email has been sent to {email}" text.
- `PublicBookingFlow.tsx`: `onBookAnother` resets provider, service, duration, start, booking, notice and `step` to `initialStep(providers)`; `redirectToPaymentIfNeeded` stays the first thing `onBooked` runs, so a `payment_url` still redirects before the Confirmation_Screen; the `Lookup_Box` is rendered under the card for every step except `details` and `confirmation`.
- `src/pages/public/LookupBox.tsx`: email input and "View booking" button (`min-h-11`), generic success text, field error for invalid email, 429 text, disabled while pending.
- `src/routes/publicRoutes.tsx`: `{ path: "/manage/:token", element: <ManagePage /> }`. `src/lib/routing.ts`: new kind `"manage"`; `App.tsx` treats `"manage"` like `"booking"` (own width).
- `ProfilePage.tsx`: three new inputs and 422 field errors for `business_phone`, `business_email`, `cancellation_cutoff_hours`.
- `staticwebapp.config.json`: the existing `navigationFallback` already rewrites unknown paths to `/index.html`, and tokens contain only `A-Za-z0-9_-` so `/manage/{token}` never matches the excluded extension pattern. A unit test pins this; no change to the file is needed besides keeping the exclude list free of `/manage/*`.

## Data Models

Tenant document (new optional fields):

```json
{ "business_phone": "+1 (604) 555-0100", "business_email": "hello@acme.ca", "cancellation_cutoff_hours": 24 }
```

Booking document (new optional fields; datetimes use the codec format):

```json
{ "manage_token_hash": "9f2c…64 hex", "manage_expires_at": "2026-04-22T18:30:00.000000Z",
  "rescheduled_at": "…", "reschedule_count": 0 }
```

Registry document:

```json
{ "id": "manage:9f2c…", "tenant_id": "manage:9f2c…", "type": "manage",
  "target_tenant_id": "<tenant id>", "booking_id": "<booking id>" }
```

Manage details response (allowlist):

```json
{
  "booking_ref": "A1B2C3D4", "status": "confirmed",
  "start_datetime": "2026-01-22T10:00:00-08:00", "end_datetime": "2026-01-22T10:30:00-08:00",
  "timezone": "America/Vancouver", "timezone_abbr": "PST", "duration_minutes": 30,
  "service_name": "…", "provider_name": "…", "session_type": "in_person|online",
  "location": "…|null", "map_url": "…|null", "meeting_link": "…|null",
  "price": "45.00|null", "hide_price": false, "currency": "CAD",
  "payment_url": "…|null",
  "customer_name": "Jane Doe", "customer_email_masked": "j***@gmail.com",
  "tenant": { "name": "…", "slug": "…", "logo_url": "…|null", "theme": "neutral",
              "business_phone": "…|null", "business_email": "…|null", "provider_label": "…" },
  "cutoff_hours": 24, "can_cancel": true, "can_reschedule": true, "reason": null,
  "reschedule_count": 0,
  "calendar_links": { "google": "…", "outlook": "…", "ics": "…" },
  "book_again_path": "/book/acme"
}
```

`calendar_links` is `null` for cancelled bookings. `payment_url` is returned only while the booking is pending and the URL is https. The response has no `customer_phone`, full `customer_email`, `tenant_id`, `manage_token_hash`, ids or `notification_email`.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Reflection: the prework items for uniform 404 (3.6, 8.3, 20.1), tenant isolation (20.3), the escaping rules (4.11, 20.4) and the https-only rules (4.9, 20.5) overlap, so each pair is one property. The subject (5.x) and the date/time formats (4.4, 5.4) share one property. Properties for the pure rule (cutoff) and for the API behavior that uses the rule stay separate because the API adds claims and emails.

### Property 1: Link builders

For any base URL (with zero or more trailing slashes), token made of `A-Za-z0-9_-`, action in `cancel`, `reschedule`, `ics` and slug, `manage_url` equals the base without trailing slashes plus `/manage/` plus the token, `action_url` appends exactly `?action=` plus the action, and `book_again_url` equals the base plus `/book/` plus the slug. For any `PUBLIC_BASE_URL` string, the cleaned setting is the string without trailing slashes when it is https or http on `localhost` or `127.0.0.1`, otherwise the default value.

**Validates: Requirements 1.2, 1.3, 1.4, 7.3**

### Property 2: Token generation and storage

For any number of generated tokens, each token matches `^[A-Za-z0-9_-]{43,}$`, all tokens are distinct, `hash_token` returns 64 lowercase hex characters, and `expiry_for(end) - end` equals 90 days. For any booking created through the public endpoint, the booking document holds `manage_token_hash == sha256(token)` and no stored document (booking, registry, claims) contains the raw token.

**Validates: Requirements 3.1, 3.2, 3.4**

### Property 3: Token resolution round trip

For any tenant and booking, and for any number n from 1 to 5 of tokens issued for that booking, resolving each token before its expiry returns the same tenant id and booking id.

**Validates: Requirements 3.3, 3.5, 3.7, 13.1**

### Property 4: Uniform not found and tenant isolation

For any string that is malformed, unknown, expired (now later than `manage_expires_at`, or end plus 90 days for a legacy booking), mapped to a booking id that does not match, or mapped to a booking in another tenant partition, resolution returns nothing and every Manage_API endpoint returns the identical Not_Found_Response (same status and body). A booking is valid exactly when now is not later than its expiry.

**Validates: Requirements 3.6, 8.3, 20.1, 20.3**

### Property 5: Cutoff rule and reason precedence

For any status, start, cutoff from 0 to 720, current time and `service_ok` flag, `can_cancel` is true exactly when the status is `pending` or `confirmed` and now plus the cutoff is not later than the start; `can_reschedule` additionally requires `service_ok`. The reason is the first failing item of `cancelled`, `past`, `cutoff`, `unavailable` and is null when both flags are true. A start exactly at now plus the cutoff is allowed.

**Validates: Requirements 9.5, 9.6**

### Property 6: Private data stays private

For any booking and tenant, the Manage_API details response has exactly the allowlisted keys and contains none of: customer phone, full customer email, tenant id, token hash, notification email, other booking ids. The `customer_email_masked` value equals the first character of the local part, `***`, `@` and the domain. When the booking has `hide_price`, `price` is null. For any tenant document, the public tenant response contains none of `business_phone`, `business_email` and `cancellation_cutoff_hours`.

**Validates: Requirements 2.6, 9.2, 9.3, 9.4, 20.1**

### Property 7: Tenant contact field validation

For any string, `business_phone` is accepted exactly when it is empty (clears) or 3 to 30 characters of digits, space, `+`, `-`, `(`, `)` and `.`; `business_email` is accepted exactly when it is empty (clears) or passes `is_valid_email`. For any value, `cancellation_cutoff_hours` is accepted exactly when it is an integer from 0 to 720; a rejected value produces HTTP 422 and no write.

**Validates: Requirements 2.2, 2.3, 2.4**

### Property 8: Date, time and subject formats

For any start and duration in any IANA timezone and any event, the subject is a single line without control characters, begins with the label of the event (`Booking Confirmed`, `Booking Received – Payment Pending`, `Booking Cancelled`, `Booking Rescheduled`, `Reminder`), and has the form `{label}: {service} – {Ddd D Mon} at {h:mm AM|PM}` where the weekday and month come from the fixed English tables, whatever the process locale. The long date has the form `Weekday, D Month YYYY` and the time range has the form `h:mm AM – h:mm AM (ABBR)` with the abbreviation of the tenant timezone.

**Validates: Requirements 4.4, 5.1, 5.2, 5.3, 5.4**

### Property 9: Email content completeness

For any booking data and audience, the plain text and the HTML contain the service, provider, formatted date, formatted time range, status line, Booking_Ref (last 8 characters of the id, uppercase) and business name. A customer email starts with `Hi ` plus the first word of the customer name. For an online service the meeting link appears exactly when the status is `confirmed`; for an in-person service the address and the map link with the url-encoded address appear. For a Hidden_Price booking the customer email shows `Price on request` and never the amount, while the other audiences show the amount with two decimals and the currency. The footer lines for the business phone and email appear exactly when those values exist.

**Validates: Requirements 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.10**

### Property 10: Escaping and https-only URLs

For any dynamic strings (names, service, address, notes) containing HTML special characters, the rendered HTML contains no unescaped `<`, `>` or `"` from those values, and every `href` and `src` attribute starts with `https://` (or `http://localhost` and `http://127.0.0.1` for manage and book-again links when the base URL is local). The logo image appears exactly when `logo_url` is an https URL.

**Validates: Requirements 4.9, 4.11, 20.4, 20.5**

### Property 11: Links by audience and event

For any booking data, a customer email for a non-cancelled event contains the Manage_Link, the reschedule and cancel Action_Links and the three Calendar_Links; a customer email for a cancelled event contains none of them and contains the book-again link; an email for the provider or the admin starts with the customer name, email and phone and contains no manage or calendar link; the payment link appears exactly when the audience is the customer, the status is `pending` and the URL is https.

**Validates: Requirements 4.12, 4.13, 4.14, 4.15**

### Property 12: Reply-To and attachments

For any tenant with any combination of valid, invalid or missing `business_email` and `notification_email`, every message of the booking has `reply_to` equal to the valid `business_email`, else the valid `notification_email`, else none. For any event and audience, the message has an `.ics` attachment named `booking-{Booking_Ref}.ics` with type `text/calendar` exactly when the audience is the customer and the event is not `cancelled`. For any attachment bytes, the ACS payload `contentInBase64` decodes to the same bytes, and the payload has `replyTo` and `attachments` keys only when a value exists.

**Validates: Requirements 6.1, 6.3, 6.4**

### Property 13: Calendar URL round trip

For any title, location, description and start and end times, parsing the Google URL query returns the same text values and a `dates` value `YYYYMMDDTHHMMSSZ/YYYYMMDDTHHMMSSZ` that equals the UTC start and end; parsing the Outlook URL query returns the same text values and ISO 8601 UTC `startdt` and `enddt`.

**Validates: Requirements 7.1, 7.2**

### Property 14: ICS text round trip and folding

For any unicode text values for summary, location and description (including commas, semicolons, backslashes, newlines and multibyte characters), unfolding and unescaping the output of `build_ics` returns the original values, every physical line is at most 75 octets, folding never splits a UTF-8 character, every line ends with CRLF and there is no bare LF.

**Validates: Requirements 7.5, 7.6, 20.4**

### Property 15: ICS structure and status mapping

For any booking, the output has `BEGIN:VCALENDAR`, `VERSION:2.0`, exactly one `VEVENT`, `UID` equal to the booking id plus `@` plus the base URL host, `DTSTART` and `DTEND` in UTC with a trailing `Z` equal to the booking times, and a `DESCRIPTION` containing the Manage_Link. For an active booking: `METHOD:PUBLISH`, `STATUS:CONFIRMED` or `STATUS:TENTATIVE`, `SEQUENCE` equal to `reschedule_count`. For a cancelled booking: `METHOD:CANCEL`, `STATUS:CANCELLED`, `SEQUENCE` equal to `reschedule_count` plus 1.

**Validates: Requirements 7.4, 7.5, 7.7, 7.8**

### Property 16: Cancel releases claims

For any Live_Booking that satisfies the Cutoff_Rule, a cancellation through the Manage_API sets the status to `cancelled`, leaves no Slot_Claim for the cells of the booking, and lets another customer book the same slot. For any booking that is past or inside the cutoff, the cancellation returns HTTP 409 and leaves the booking and its claims unchanged. A second cancellation returns HTTP 409.

**Validates: Requirements 10.1, 10.2, 10.3**

### Property 17: Reschedule result

For any Live_Booking that satisfies the Cutoff_Rule and any start in the offered slots, a reschedule sets `start_datetime` to the new start, `end_datetime` to the start plus the duration, keeps the status, increases `reschedule_count` by 1, sets `rescheduled_at` and `manage_expires_at` equal to the new end plus 90 days, leaves the provider `booking_count` unchanged, and leaves the claim set equal to exactly the cells of the new time (cells shared by the old and the new time stay claimed). For any start that is not in the offered slots, the response is HTTP 409 "That time was just taken" and nothing changes.

**Validates: Requirements 12.1, 12.2, 12.3, 12.6**

### Property 18: Reschedule rollback

For any target time where some cells are held by another booking, or where a failure is injected at the etag replace or at a claim creation, the reschedule fails, the booking times are unchanged, the claim set equals the set before the call, and no claim created in this attempt remains.

**Validates: Requirements 12.4, 12.5**

### Property 19: Concurrent reschedule exclusivity

For any number k from 2 to 6 of bookings that are moved to the same free slot with `asyncio.gather`, exactly one request succeeds, the other k-1 receive HTTP 409, and afterwards the claim set equals the union of the cells of the live bookings, with no claim belonging to a booking that did not move. A cancellation and a reschedule of the same booking racing each other leave either a cancelled booking without claims or a rescheduled live booking with exactly its claims.

**Validates: Requirements 10.5, 12.9**

### Property 20: Manage-links reveals nothing

For any valid email and tenant, the Manage_Links_Endpoint returns the same status 202 and the same body (with that email) whether the tenant has bookings for the email or not. When no booking matches, the fake sender records zero messages.

**Validates: Requirements 14.1, 14.6**

### Property 21: Manage-links matching and content

For any set of bookings across tenants, statuses, times and email letter cases, the bookings selected for a request are exactly those of that tenant with the submitted email ignoring case, status `pending` or `confirmed` and an end time in the future, at most 10, ordered by start time. The single email sent to the submitted address lists each selected booking with a Manage_Link that resolves to that booking, and no other address receives a message.

**Validates: Requirements 14.4, 14.5**

### Property 22: Manage-links rate limit

For any sequence of requests from one IP, request 11 within 15 minutes returns HTTP 429 with `Retry-After`; for any sequence for one tenant and email (compared ignoring case) request 4 within 15 minutes returns HTTP 429. Counting is the same whether bookings exist or not. After the window passes, requests are accepted again.

**Validates: Requirements 14.7, 14.8**

### Property 23: Create response additions

For any valid booking request, the 201 response contains every field it contained before this feature plus `manage_token`, `manage_url`, `booking_ref`, `customer_email` and `calendar_links`, `manage_url` equals the base plus `/manage/` plus the token, and the token resolves to the created booking. When the registry write fails, the booking is still created and the three manage fields are null.

**Validates: Requirements 3.8, 15.1, 15.2, 15.3**

### Property 24: No secrets in logs

For any booking flow (create, manage details, cancel, reschedule, manage-links, emails), no captured log record contains the raw Manage_Token, the customer email address or the email body.

**Validates: Requirements 3.2, 20.2**

### Property 25: Manage page view model

For any manage details object, `viewModel` shows the calendar buttons exactly when the status is not `cancelled` and the calendar links exist; shows Reschedule exactly when `can_reschedule`; shows Cancel exactly when `can_cancel`; when both flags are false, returns the reason text for the reason and a contact line that contains exactly the existing values of the business phone and email. For the query `action=cancel` or `action=reschedule`, the matching dialog or view opens exactly when the matching flag is true.

**Validates: Requirements 16.3, 16.4, 16.9, 16.10**

### Property 26: Confirmation screen content

For any booking response with manage data and any email string, the Confirmation_Screen shows the summary, three calendar links, a "Cancel or reschedule" link to `/manage/{manage_token}` and the text "A confirmation email has been sent to {email}", and every button and link has the `min-h-11` class. When the manage data is null, the calendar links and the manage link are absent.

**Validates: Requirements 17.1, 17.2, 17.5, 17.6**

### Property 27: Lookup box

For any syntactically valid email, a 202 response makes the Lookup_Box show "If you have upcoming bookings, we've emailed the links to {email}." For any string that is not a valid email, the Lookup_Box shows a field error and makes no request.

**Validates: Requirements 18.2, 18.3**

### Property 28: Route classification

For any token string, `classifyLocation` returns `manage` for `/manage/{token}`; the results for `/admin`, `/book/{slug}`, `/` and other paths are unchanged.

**Validates: Requirements 19.3**

## Error Handling

| Situation | Behavior |
| --- | --- |
| Malformed, unknown, expired or mismatched token | `404 {"detail": "Booking not found"}` on every Manage_API route. Malformed tokens are rejected before any database read; the response is identical to the unknown-token response |
| Booking cancelled, past or inside cutoff on cancel or reschedule | `409` with a detail naming the reason (`Booking is already cancelled`, `Booking has already started`, `Changes are not allowed within {n} hours of the start`) |
| Service or provider inactive on reschedule | `409 "This booking can't be rescheduled online"`; cancel still works |
| New slot not offered, or a claim or etag conflict | `409 "That time was just taken"`; claims of the attempt released |
| Registry write fails on create | Booking is created, token and links are null, one error log with the error type |
| Token issue fails for a later email | Email is sent without token-based links |
| `.ics` build fails | Email is sent without the attachment |
| Cosmos error other than 404 | Propagates to the existing handler (503 "Service temporarily unavailable") |
| Manage-links invalid email / unknown slug / limit | 422 / 404 / 429 with `Retry-After` |
| Manage-links lookup or send fails | Logged with the error type; the response was already 202 |
| Frontend: 404 on the Manage_Page | "This booking link is not valid or has expired." |
| Frontend: 409 on reschedule | "That time was just taken. Please choose another time." and slot reload |
| Frontend: 429 | "Too many requests. Please wait a few minutes and try again." |
| Frontend: other errors | "Something went wrong. Please try again." with a retry button |

Known trade-off: the token is part of the URL path, so web server access logs and browser history contain it. The Booking_API never logs it itself, API responses use `Cache-Control: no-store`, external links use `rel="noopener noreferrer"`, and the page asks search engines not to index it. App Service HTTP logging is off by default; the DEPLOYMENT note tells operators not to forward request paths of `/api/public/manage/*` to shared log sinks.

## Testing Strategy

Property-based testing applies: the feature is mostly pure functions (link, date, subject, ICS and template builders, the cutoff rule, token hashing, view models) and in-memory Cosmos fake behavior (claims, resolution, rate limits). Libraries: Hypothesis (backend) and fast-check (frontend). Do not implement property-based testing from scratch.

Rules for property tests:
- Each correctness property is implemented by a single property-based test.
- Run at least 100 iterations per test (`@settings(max_examples=100)` and `fc.assert(..., { numRuns: 100 })`). Concurrency properties use fewer, larger cases where each example is costly, but still at least 100 generated examples for the pure parts.
- Tag each test with a comment `Feature: manage-booking-emails, Property {n}: {title}`.
- Backend tests use the existing in-memory container fakes in `tests/fakes` and the `FakeEmailSender`.

Unit and integration tests (examples and edge cases): ACS payload shape with a stubbed `EmailClient` (`replyTo`, `attachments`), ICS endpoint headers, `no-store`, rate-limit wiring with a small limiter, registry write failure on create, token issue failure on email, ICS build failure, legacy booking remind issuing a token, the manage cancel retry after an etag conflict, `days` bounds, 422 and 404 on manage-links, manage-links response returned before the background task finishes, Profile page inputs and 422 errors, Manage_Page states (loading, details, 404, error, cancel dialog, cancelled screen, reschedule flow, 409 reload, masked email, noindex), Confirmation_Screen "Book another appointment" reset, payment redirect still wins over the confirmation, Lookup_Box 429 and disabled state, `staticwebapp.config.json` fallback, and smoke checks for `PUBLIC_BASE_URL` in `.env.example`, Bicep and DEPLOYMENT.md.

Existing tests that assert the old email subject or body wording (`Booking confirmed - …`) are updated to the new format in the same task that changes the template. Commands: backend `.\.venv\Scripts\python -m pytest -q -p no:cacheprovider`; frontend `npx tsc --noEmit`, `npx vitest --run`, `npm run build`.
