# Design Document: booking-email-order-counter

## Overview

The backend gains an `app/email` package that builds and sends booking emails through Azure Communication Services (ACS) Email. Booking routes and the existing `on_booking_confirmed` hook schedule the send after the booking write; failures are logged and never change the HTTP response. A new `POST /api/admin/bookings/{id}/remind` endpoint resends the details, limited to one reminder per booking per 60 seconds using `last_reminded_at` and an etag-guarded write.

Providers get two private integers: `display_order` (sorts the public and admin lists) and `booking_count` (incremented by 1 per new booking, editable by the admin). Both are only written by the admin PUT when present in the request, so a weekly-hours save cannot overwrite a concurrent increment. Tenants get an optional `notification_email` for admin recipients.

The double-booking rule is already enforced by `BookingService` slot claims: each 15-minute cell of a provider is a claim document created with a unique id, so the second writer receives a 409 conflict. This design adds no new algorithm; it adds tests that pin the guarantee. The public UI already shows "That time was just taken" and refetches slots on 409 (`PublicBookingFlow.CONFLICT_MESSAGE`); a test confirms it.

Languages: Python (FastAPI, Pydantic, Hypothesis) and TypeScript (React 18, Vitest, fast-check).

Research notes:
- ACS Email Python SDK `azure-communication-email` provides `EmailClient(endpoint, credential)` and `EmailClient.from_connection_string(...)`. `begin_send(message)` takes a dict with `senderAddress`, `recipients.to[].address`, and `content.subject/plainText/html`. Source: [azure-communication-email on PyPI](https://pypi.org/project/azure-communication-email/) (content rephrased for compliance with licensing restrictions).
- Managed identity sending needs a role on the Communication Service resource; the DEPLOYMENT section lists the role and the connection-string alternative.
- `begin_send` returns a poller once ACS accepts the message. The design does not wait for delivery, only for acceptance, because delivery tracking is out of scope.

## Architecture

```mermaid
flowchart LR
  P[POST public bookings] --> BS[BookingService.create_booking]
  BS --> C[(bookings + slot_claims)]
  P -- after write --> INC[increment booking_count]
  P -- after write --> N[notify.schedule created]
  A1[POST admin cancel] --> N2[notify.schedule cancelled]
  A2[POST admin confirm] --> BS2[BookingService.confirm_booking] --> H[on_booking_confirmed hook] --> L[listener] --> N3[notify.schedule confirmed]
  A3[POST admin remind] --> RS[BookingService.mark_reminded etag write] --> N4[notify.schedule reminder]
  N & N2 & N3 & N4 --> E[send_booking_emails]
  E --> R[resolve_recipients]
  E --> T[render_booking_email]
  E --> S{{EmailSender}}
  S --> ACS[AcsEmailSender]
  S --> NULL[NullEmailSender: log and skip]
  S --> FAKE[FakeEmailSender in tests]
```

Key decisions:

| Decision | Choice | Reason |
| --- | --- | --- |
| Scheduling | `asyncio.create_task` kept in a module set, plus `drain()` for tests | The booking response returns first; the confirm hook is a sync function and cannot await |
| Confirm trigger | `on_booking_confirmed` stays a module-level function in `booking_service.py` and calls registered listeners; the app lifespan registers the email listener | Existing tests monkeypatch `bs.on_booking_confirmed`; tests that never start the lifespan have no listener and send nothing |
| One message per address | One ACS message per recipient | The customer gets the price rule, others get the real price, and addresses are not shared |
| Sender selection | `get_email_sender()` from settings, overridable with `set_email_sender()` | Tests inject a fake without env vars |
| Counter increment | Etag read-replace with up to 3 attempts on the provider document, after the booking write | Simple; a failure is logged and the booking stays valid |
| Remind rate limit | `last_reminded_at` written with `IfNotModified` etag | Concurrent reminds: one write wins, the other gets 412 and maps to 429 |
| Hidden price | Store `hide_price` on the booking at creation; for older bookings without it, look up the service's duration entry | The customer email must never show a hidden price |
| Double booking | Keep slot claims | Already race-free (create-if-absent on a unique id) |

## Components and Interfaces

### Backend

#### Settings (`app/config.py`)

```python
acs_email_connection_string: str = ""
acs_email_endpoint: str = ""
email_sender: str = ""      # e.g. noreply@onekarma.ai
```

#### `app/email/sender.py`

```python
@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str       # Safe_Text
    text: str
    html: str

class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...   # may raise

class NullEmailSender:      # logs "email not configured" once per process, sends nothing
class AcsEmailSender:       # sync EmailClient run with asyncio.to_thread; begin_send only, no polling
def get_email_sender() -> EmailSender      # ACS when sender + (connection string or endpoint), else Null
def set_email_sender(sender: EmailSender | None) -> None   # test override
```

`AcsEmailSender` builds `{"senderAddress", "recipients": {"to": [{"address": to}]}, "content": {"subject", "plainText", "html"}}`. The connection string or endpoint is read only inside the factory; it is never logged.

#### `app/email/templates.py` (pure functions)

```python
def safe_text(value: str) -> str:
    """Remove CR and LF (and other control characters) and collapse whitespace; used for subjects and names."""

def format_price(amount: Decimal | str | None, currency: str) -> str:
    """Two decimals + currency code, e.g. '45.00 CAD'."""

@dataclass(frozen=True)
class BookingEmailData:
    event: Literal["created", "confirmed", "cancelled", "reminder"]
    tenant_name: str; service_name: str; provider_name: str
    customer_name: str
    start_local: datetime        # tenant timezone
    timezone_name: str
    duration_minutes: int
    status: Literal["pending", "confirmed", "cancelled"]
    price: Decimal | None; currency: str; hide_price: bool
    payment_url: str | None

def render_booking_email(
    data: BookingEmailData, audience: Literal["customer", "provider", "admin"]
) -> tuple[str, str, str]:
    """Return (subject, plain_text, html)."""
```

Rules inside `render_booking_email`:
- Price line: customer and `hide_price` -> "Price on request"; otherwise `format_price`. Price `None` (legacy) -> line omitted.
- Headline by event and status: `created`+`pending` -> "Payment awaiting confirmation"; `created`+`confirmed` and `confirmed` -> "Booking confirmed"; `cancelled` -> "Booking cancelled"; `reminder` -> "Reminder: booking is {status}".
- Payment link: customer audience, status `pending`, `payment_url` is https (`is_https_url`). Rendered as plain text and an `<a href>`.
- Every inserted value passes `html.escape(value, quote=True)` in the HTML form; the subject and names pass `safe_text`.

#### `app/email/notify.py`

```python
async def resolve_recipients(repos, tenant: dict, booking: dict, provider: dict | None) -> dict[str, list[str]]:
    """{'customer': [...], 'provider': [...], 'admin': [...]} after validation and case-insensitive dedup.
    The first audience in order customer, provider, admin that owns an address keeps it."""

async def build_email_data(repos, tenant, booking, event) -> BookingEmailData | None

async def send_booking_emails(repos, tenant_id: ObjectId, booking: dict, event: str, sender: EmailSender | None = None) -> None:
    """Never raises. Loads tenant, provider, service. One message per address; per-address try/except."""

def schedule_booking_email(repos, tenant_id, booking, event) -> None
    # creates a task that runs send_booking_emails; keeps a reference in _PENDING
async def drain() -> None
    # awaits _PENDING (tests)

def register_confirmation_listener(repos) -> Callable[[], None]
    # appends a listener to booking_service._confirmed_listeners that schedules the 'confirmed' emails;
    # returns an unregister function (called in lifespan shutdown)
```

Admin recipients: `tenant.notification_email` if non-empty, else a query on `repos.users` with `partition_key=str(tenant_id)` (keyword form of `query_items`, as elsewhere) for `c.role = 'admin'`, taking `email`. Address validation reuses the `_EMAIL_PATTERN` from `app/domain/validation.py` through a new `is_valid_email(value)` helper (max 254 characters, no whitespace, no CR/LF).

#### `app/repo/booking_service.py`

```python
_confirmed_listeners: list[Callable[[dict], None]] = []

def on_booking_confirmed(booking: dict) -> None:
    """Trigger point for confirmation emails: calls every registered listener; a listener error is logged."""

class RemindTooSoon(Exception): ...

async def mark_reminded(self, tenant_id, booking_id, now: datetime) -> dict:
    """Read booking; BookingNotFound / CancelledNotRemindable; if last_reminded_at within 60 s raise RemindTooSoon;
    replace with last_reminded_at=now using IfNotModified; a 412 maps to RemindTooSoon."""
```

`confirm_booking` already calls the hook inside try/except and is unchanged. `create_booking`, `cancel_booking` and the slot claim code are unchanged.

#### `app/routers/admin_bookings.py`

- `cancel_booking`: after success, `schedule_booking_email(repos, admin.tenant_id, updated, "cancelled")`.
- New route:

```python
@router.post("/{booking_id}/remind")
async def remind_booking(booking_id: str, admin=..., repos=...) -> dict:
    # invalid id / BookingNotFound -> 404 "Booking not found"
    # CancelledNotRemindable -> 409 "Cancelled bookings cannot be reminded"
    # RemindTooSoon -> 429 "A reminder was sent recently. Try again in a minute."
    # success -> schedule 'reminder'; return {"sent": True, "last_reminded_at": iso_utc}
```

#### `app/routers/public.py`

- `create_booking`: the stored booking document gains `hide_price` (bool snapshot). After `create_booking` succeeds: `await increment_booking_count(repos, tenant["_id"], provider["_id"])` inside a try/except that logs, then `schedule_booking_email(..., "created")`, then the existing response.
- `list_providers`: `sort_providers(visible_providers(...))`. `_public_provider` allowlist is unchanged (no `display_order`, no `booking_count`).

#### `app/domain/schema.py`

```python
def sort_providers(providers: Iterable[dict]) -> list[dict]:
    """Sort by (display_order or 0, name.casefold(), str(id)). Missing display_order reads as 0."""
```

#### `app/repo/provider_counter.py`

```python
async def increment_booking_count(repos, tenant_id, provider_id, attempts: int = 3) -> None:
    """Read the provider document, set booking_count = (booking_count or 0) + 1, replace with IfNotModified.
    Retry on 412 up to `attempts`; raises after the last failure (the caller logs)."""
```

#### Models and provider routes

`app/domain/models.py`:
- `ProviderIn.display_order: int | None = Field(default=None, ge=0, le=9999)` and `ProviderIn.booking_count: int | None = Field(default=None, ge=0)`. `None` means "not sent". Pydantic strict-int handling: `StrictInt` annotation so `"5"` or `5.5` gives 422.
- `Provider.display_order: int = 0` and `Provider.booking_count: int = 0`.
- `Tenant.notification_email: str | None = None` and `TenantUpdateIn.notification_email: str | None = None` with `validate_contact_email` as validator; presence is detected with `model_fields_set` (empty clears), and the at-least-one check counts it.
- `Booking.hide_price: bool | None = None` and `Booking.last_reminded_at: datetime | None = None`.

`app/routers/admin_providers.py`:
- `_serialize` adds `display_order` and `booking_count` (missing -> 0).
- `list_providers` returns `sort_providers`-ordered output.
- `create_provider`: when `display_order` is None, use `max(existing display_order, default -10) + 10`; `booking_count` None -> 0.
- `update_provider`: the patch is `payload.model_dump(exclude={"display_order", "booking_count"})` plus each of those two keys only if not None. The repository `update` merges only the patch keys on top of the stored document with an etag, so omitted fields keep the stored (possibly just incremented) value.

`app/routers/admin_tenant.py`: serializer returns `notification_email`; `update_tenant` sets or removes it when it is in `model_fields_set`. `routers/public.py` tenant response is unchanged.

#### Lifespan (`app/main.py`)

After `set_repositories(repos)`: `unregister = register_confirmation_listener(repos)`; call `unregister()` in `finally`.

#### Validation (`app/domain/validation.py`)

```python
def is_valid_email(v: str) -> bool:
    """len <= 254, matches _EMAIL_PATTERN, no CR/LF."""
```

`validate_contact_email` uses it.

#### Infra and docs

- `requirements.txt`: `azure-communication-email>=1.0`.
- `infra/modules/appservice.bicep`: params `acsEmailEndpoint string = ''` and `emailSender string = ''`; app settings `ACS_EMAIL_ENDPOINT` and `EMAIL_SENDER`. `main.bicep` passes them through as optional params with empty defaults; `main.json` is regenerated with `az bicep build` when `az` is available. No connection string setting in Bicep.
- `docs/DEPLOYMENT.md`: new section "11. Email notifications (Azure Communication Services)" with the portal steps, the app settings table, the managed identity role option, a verify step and the note that email stays off with empty settings.

### Frontend

| Module | Change |
| --- | --- |
| `api/adminBookings.ts` | `remindBooking(id): Promise<{sent: boolean; last_reminded_at: string}>` (POST `/admin/bookings/{id}/remind`) |
| `api/client.ts` | If `RateLimitError` does not carry the server `detail`, add `detail` to it so the 429 message can be shown |
| `pages/admin/Bookings.tsx` | `remindButton`, shared `ACTION_BTN` class, `onRemind` handler (toast "Reminder sent"; 429 and 409 show `err.detail`; other errors "Could not send reminder."; reload on 409) |
| `api/adminProviders.ts` | `display_order?: number`, `booking_count?: number` on `Provider` and `ProviderInput` |
| `pages/admin/ProviderDetail.tsx` | Details tab: "Display order" and "Booking count" inputs (`type="number"`, `inputMode="numeric"`, `min=0`, `step=1`, `min-h-11`); state tracks the loaded values; `providerUpdateBody` never copies `display_order` or `booking_count` from the provider, they come only from overrides; `onSaveDetails` adds them to the overrides only when the input differs from the loaded value; after save `applyProvider` refreshes both |
| `pages/admin/Providers.tsx` | Optional small muted "N bookings" text on the card; list order comes from the API |
| `pages/admin/ProfilePage.tsx` | "Notification email (optional)" input after the business name block; sends `notification_email` (empty string clears) |
| `api/adminTenant` type in ProfilePage | `notification_email?: string \| null` |
| `pages/public/steps/ProviderList.tsx` | No code change; renders in received order (covered by a test) |

Button style in `Bookings.tsx`:

```tsx
const ACTION_BTN = "min-h-11 min-w-11 bg-transparent";
const DESTRUCTIVE = "border-destructive text-destructive hover:bg-destructive/10 hover:text-destructive";
// Confirm payment, Remind: <Button variant="outline" className={ACTION_BTN}>
// Cancel:               <Button variant="outline" className={`${ACTION_BTN} ${DESTRUCTIVE}`}>
```

The wrapper that holds the buttons keeps `flex flex-wrap gap-2`.

## Data Models

| Collection / document | New field | Type | Notes |
| --- | --- | --- | --- |
| tenants | `notification_email` | string, optional | private; admin API only |
| services (kind=provider) | `display_order` | int 0..9999, default 0 | private |
| services (kind=provider) | `booking_count` | int >= 0, default 0 | private |
| bookings | `hide_price` | bool, optional | snapshot at creation; absent on older rows |
| bookings | `last_reminded_at` | datetime (UTC), optional | set by the remind endpoint |

No schema version change: all fields are optional with defaults, so existing documents stay valid.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Safe_Text removes line breaks

For any string, `safe_text(s)` contains no CR or LF character, and every email subject built for any booking data (including names containing CR/LF sequences) contains no CR or LF.

**Validates: Requirements 2.12**

### Property 2: HTML escaping

For any booking data whose text fields contain any of `& < > " '`, the HTML form of the email contains none of the raw characters `<`, `>` outside the template's own tags, and each inserted value appears only in its escaped form; the plain-text form contains the original value.

**Validates: Requirements 2.13**

### Property 3: Email content completeness and price format

For any booking data and audience, the plain text and HTML contain the tenant name, service name, provider name, customer name, local start date and time with the timezone name, the duration in minutes and the status; and when a price is shown it is formatted with exactly 2 decimals followed by the currency code.

**Validates: Requirements 2.1, 2.2, 2.3**

### Property 4: Hidden price never reaches the customer

For any booking data with `hide_price` true, the customer email (subject, text, HTML) does not contain the formatted real price and does contain "Price on request", and the admin and provider emails contain the formatted real price.

**Validates: Requirements 2.4, 2.5**

### Property 5: Event and status wording

For any booking data, the email states payment awaiting confirmation when the event is `created` and the status is `pending`, states confirmed when the event is `confirmed` or the event is `created` with status `confirmed`, states cancelled when the event is `cancelled`, and states the current status when the event is `reminder`.

**Validates: Requirements 2.6, 2.8, 2.9, 2.10, 2.11**

### Property 6: Payment link rules

For any booking data with a payment URL, the customer email contains the link if and only if the status is `pending` and the URL is an https URL; the admin and provider emails do not require the link.

**Validates: Requirements 2.7, 2.14**

### Property 7: Recipient resolution

For any tenant, provider and booking with arbitrary (valid, invalid, empty, repeated, mixed-case) addresses, the resolved addresses contain only valid addresses, contain no duplicate compared case-insensitively, include the provider address only when it is non-empty and valid, include only `notification_email` as admin when it is set, and otherwise include the emails of exactly the tenant's admin users.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7**

### Property 8: Delivery failures are isolated

For any set of recipients where each send independently succeeds or raises, `send_booking_emails` never raises, attempts a send for every resolved address, and each message has exactly one To address.

**Validates: Requirements 1.7, 1.8, 1.9**

### Property 9: Unconfigured email skips sending

For any combination of the three Email_Settings, `get_email_sender()` returns the no-op sender when `EMAIL_SENDER` is empty or both the connection string and the endpoint are empty, and a real sender otherwise (connection string preferred over endpoint).

**Validates: Requirements 1.2, 1.3, 1.4**

### Property 10: Secrets are not logged

For any connection string and any send outcome (sent, skipped, failed), the captured log output does not contain the connection string, the access key part of it or the message body.

**Validates: Requirements 1.5**

### Property 11: Booking responses are independent of email outcome

For any valid booking request and any email sender behavior (success, exception), the booking response status and body are identical, and emails are only sent after the booking exists in storage; rejected requests send no email.

**Validates: Requirements 1.6, 4.1, 4.3, 4.4, 4.5**

### Property 12: Confirmation hook is the confirm trigger

For any pending booking, confirming it calls the registered listeners once with the confirmed booking and leaves the result unchanged when a listener raises.

**Validates: Requirements 4.2, 4.6**

### Property 13: Remind accepts or rejects by state and interval

For any booking status and any `last_reminded_at` (absent, or any offset before now), the remind outcome is: 404 for unknown or foreign booking, 409 for cancelled, 429 when the last reminder is under 60 seconds old, otherwise 200 with `last_reminded_at` equal to now; a rejected request leaves the stored booking unchanged and sends no email; an accepted request changes only `last_reminded_at`.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5, 5.7, 5.9**

### Property 14: Concurrent reminds accept exactly one

For any booking and any number n >= 2 of concurrent remind requests, exactly one returns 200 and the other n-1 return 429.

**Validates: Requirements 5.6**

### Property 15: Slot exclusivity and release

For any provider, any sequence of booking attempts for overlapping times (buffer included), run sequentially or concurrently, at most one overlapping Live_Booking exists afterwards, every other attempt returns 409, a pending booking keeps its claims, and after cancelling the winner the same slot can be booked once again.

**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5**

### Property 16: Provider ordering

For any list of providers with arbitrary (including missing) `display_order` and names, the sorted list is a permutation of the input, ordered by `display_order` ascending (missing as 0), then by case-insensitive name, then by id; sorting twice gives the same result; public responses contain neither `display_order` nor `booking_count`.

**Validates: Requirements 8.3, 8.4, 8.5, 9.9**

### Property 17: New provider display order

For any set of existing providers, creating a provider without `display_order` gives it the existing maximum plus 10, or 0 when there are none; creating one with a value stores that value.

**Validates: Requirements 8.2**

### Property 18: Display order and counter validation

For any request value for `display_order` outside 0..9999 or non-integer, and any `booking_count` that is negative or non-integer, the provider update responds 422 and the stored provider is unchanged.

**Validates: Requirements 8.1, 8.7, 9.1, 9.8**

### Property 19: Counter increments once per accepted booking only

For any provider with any starting counter (including missing) and any sequence of booking, confirm, cancel and remind operations, the final counter equals the start (missing as 0) plus the number of accepted new bookings; rejected bookings change nothing.

**Validates: Requirements 9.2, 9.3, 9.5, 9.12**

### Property 20: Counter failure does not fail the booking

For any booking request where the counter increment raises, the response is still 201 and the booking is stored.

**Validates: Requirements 9.4**

### Property 21: Provider update preserves omitted fields

For any stored provider and any update that omits `booking_count` and `display_order`, both stored values are unchanged even if the stored counter changed after the provider was loaded; an update that includes them stores the given values.

**Validates: Requirements 8.6, 9.6, 9.7**

### Property 22: Client body preserves counter and order

For any provider object, `providerUpdateBody(provider, overrides)` contains `booking_count` and `display_order` only when they appear in the overrides, and a weekly-hours save sends neither.

**Validates: Requirements 9.11, 8.8, 9.10**

### Property 23: Tenant notification email validation

For any string, a tenant update with it as `notification_email` stores the trimmed value when it is a valid address of at most 254 characters, clears the field when it trims to empty, and otherwise responds 422 and leaves the tenant unchanged; the public tenant response never contains the field.

**Validates: Requirements 11.2, 11.3, 11.4**

### Property 24: Remind button visibility

For any list of bookings with any status, the Bookings page shows a "Remind" button exactly for rows with status `pending` or `confirmed`.

**Validates: Requirements 6.1, 6.2**

## Error Handling

| Situation | Behavior |
| --- | --- |
| Email not configured | Null sender logs one line; booking flow unchanged |
| ACS send raises (network, 4xx, 5xx) | Logged with booking id and exception type; other recipients still attempted; HTTP result unchanged |
| Tenant, provider or service missing when building the email | Log and skip that email; never raises |
| Invalid or empty recipient address | Skipped and logged |
| Increment of `booking_count` fails after 3 etag conflicts or any error | Logged; booking returns 201 |
| Remind on unknown or other-tenant booking | 404 "Booking not found" |
| Remind on cancelled booking | 409 "Cancelled bookings cannot be reminded" |
| Remind within 60 s, or lost etag race | 429 "A reminder was sent recently. Try again in a minute." |
| Invalid `display_order`, `booking_count`, `notification_email` | 422 from Pydantic, no write |
| Slot taken | 409 "Slot is no longer available" (unchanged); no email, no counter change |
| Task cancelled at shutdown | In-flight email tasks are not awaited; at-most-once delivery accepted |

## Testing Strategy

Property-based testing applies: the email templates, sanitizers, recipient resolution, sorter, remind rule and counter are pure or in-memory logic with large input spaces. ACS itself is an external service and is tested only with a fake sender plus one skipped-by-default smoke note in the deployment guide.

- Libraries: Hypothesis (backend, existing `settings` profile with 100 examples) and fast-check (frontend). No property-based framework is written from scratch.
- Each correctness property is implemented by one property-based test with at least 100 iterations, tagged `Feature: booking-email-order-counter, Property N: <title>`.
- Backend fixtures: `make_repos()` fake containers, a `FakeEmailSender` in `tests/fakes/fake_email.py` that records messages and can be told to raise per address, `set_email_sender()` to inject it, and `await drain()` after requests. Route-level concurrency tests use `httpx.ASGITransport` with `asyncio.gather`, as in `test_booking_concurrency.py`.
- Existing tests that monkeypatch `bs.on_booking_confirmed` keep working because the hook stays module-level.
- Unit and example tests: ACS request shape with a stubbed client (connection-string and endpoint paths); remind 200/404/409/429 examples; cancel and confirm trigger examples; `/api/admin/tenant` notification_email round trip; Bookings page Remind click, toast and error texts, button classes; ProviderDetail inputs, dirty-only sending and helper texts; Profile input; public list order; existing `CONFLICT_MESSAGE` flow test; Bicep text checks (new settings mapped, no connection string setting, no secret literals) added to `test_bicep_consistency.py`.
- Integration: none against real ACS. The user verifies a real send locally or after deployment (tasks.md).
- Checkpoints: backend `.\.venv\Scripts\python -m pytest -q -p no:cacheprovider`; frontend `npx tsc --noEmit`, `npx vitest --run`, `npm run build`.
