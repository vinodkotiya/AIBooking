# Design Document: logo-hideprice-paylink

## Overview

Backend adds `Tenant.logo_url`, `DurationPriceIn.hide_price`, a relaxed payment-link rule, and public serializers that strip hidden prices and add `pay_later_url`. Frontend adds a logo field and preview, a one-line duration row with a "Hide price" checkbox, an always-visible payment link field, a header logo, "Price on request" display, and a pay-later button. Providers also gain private optional `contact_email` and `contact_phone`, editable in the admin Details tab and never exposed publicly. Languages: Python (FastAPI, Pydantic, Hypothesis) and TypeScript (React 18, Vitest, fast-check).

## Architecture

```mermaid
flowchart LR
  A[Profile: logo_url] -- PUT --> B[admin_tenant.py] --> C[(tenant doc)]
  D[Service form: hide_price, payment_url] -- POST/PUT --> E[admin_services.py] --> F[(service doc)]
  C --> G[public.py]
  F --> G
  G -- logo_url, price null for hidden, pay_later_url --> H[PublicBookingFlow]
  H --> I[Header logo / DurationPicker / ServiceCard / Confirmation]
```

## Components and Interfaces

### Backend

`app/domain/validation.py`:

```python
def validate_logo_url(v: str | None) -> str | None:
    """Trim; empty -> None; else https URL with host, len <= 500; otherwise ValueError."""

def validate_service_conditionals(*, booking_type, session_type, payment_url, meeting_link, location) -> None:
    # prepay: payment_url must be https (unchanged)
    # any type: a non-empty payment_url must be https (new)
```

`app/domain/models.py`:
- `Tenant.logo_url: str | None = None` (validated).
- `TenantUpdateIn.logo_url: str | None = None`. Because "empty clears" must be distinguishable from "not sent", the update uses `model_fields_set`: if `logo_url` is in the set, the value (None after trimming empty) is applied. The at-least-one check counts `logo_url` when present in `model_fields_set`.
- `DurationPriceIn.hide_price: bool = False`.

`app/routers/admin_tenant.py` and `me.py`: serializers add `"logo_url": doc.get("logo_url")`. `update_tenant` sets or removes `logo_url` when it is in `payload.model_fields_set`.

`app/routers/public.py`:

```python
def _public_duration_prices(dps: list[dict]) -> list[dict]:
    """[{duration_minutes, hide_price, price}] ; price is None when hide_price is true."""

def _public_service(doc) -> dict   # duration_prices via _public_duration_prices; no payment_url
def get_tenant(...)                # adds "logo_url": tenant.get("logo_url")
def create_booking(...)
    # snapshot keeps real price; response: price = None if entry hidden else str(price),
    # "hide_price": bool, "pay_later_url": service payment_url if booking_type == "free" and set else None
```

`booking_outcome` is unchanged. `payment_url` in the response stays the auto-redirect value (prepay only).

Provider contact (Requirement 7):

```python
def validate_contact_email(v: str | None) -> str | None:
    """Trim; empty -> None; else valid email, len <= 254; otherwise ValueError."""

def validate_contact_phone(v: str | None) -> str | None:
    """Trim; empty -> None; else 3-30 chars from digits, space, + - ( ) . ; otherwise ValueError."""
```

- `app/domain/models.py`: `ProviderIn.contact_email` and `ProviderIn.contact_phone` (`str | None = None`, validated) and the same fields on `Provider`.
- `app/routers/admin_providers.py`: GET (list and single), POST and PUT serializers return both fields; POST and PUT store the validated values (null for empty).
- `app/routers/public.py`: the public provider serializer keeps the explicit allowlist `{id, name, image_url, description, availability}`; the two fields are not added.

### Frontend

| Module | Change |
| --- | --- |
| `api/adminTenant.ts`, `publicApi.ts`, `adminServices.ts` | add `logo_url`; `DurationPrice.price: string \| null`, `hide_price`; booking `price: string \| null`, `hide_price`, `pay_later_url` |
| `ProfilePage.tsx` | "Business logo URL" input, preview `<img>` with `onError` text fallback, sends `logo_url` (empty string clears) |
| `ProviderDetail.tsx` | duration row: `grid grid-cols-[1fr_7rem] sm:grid-cols-[1fr_8rem_auto_auto] gap-2 items-center`; checkbox "Hide price" in a `min-h-11` label; "Payment redirect link (optional)" input after Booking type for all types, required marker only for prepay |
| `PublicBookingFlow.tsx` Shell/AppHeader | `<img src=logo alt=name class="h-8 sm:h-10 object-contain">` before name; `onError` sets state to hide it |
| `lib/pricing.ts` | `priceSummary` ignores hidden options; returns `{kind:"onRequest"}` when all hidden; "from" is the min over visible when at least two options |
| `steps/DurationPicker.tsx` | hidden option shows "Price on request" |
| `steps/ServiceList.tsx` | `ServiceCard` renders the summary, including "Price on request" |
| `api/adminProviders.ts` | add `contact_email: string \| null`, `contact_phone: string \| null` to the provider type and input |
| `ProviderDetail.tsx` (Details tab) | "Contact email" (`type="email"`, `autoComplete="email"`) and "Contact phone" (`type="tel"`) inputs with helper text "Private — not shown to customers"; sent by "Save details"; the weekly-hours save PUT sends name, image, description, buffer and the stored contact fields so they are not wiped |
| Providers list card | optional small muted line with email and phone when present |
| `steps/Confirmation.tsx` | price null shows "Price on request"; small logo in card header; `pay_later_url` renders a `target="_blank" rel="noopener noreferrer"` link "Pay online now (optional)" |

## Data Models

Tenant adds optional `logo_url`. Service `duration_prices[]` entries gain `hide_price` (absent means false). Provider adds optional `contact_email` and `contact_phone` (absent means null). Bookings are unchanged (real `price` stored). Public booking response adds `hide_price` and `pay_later_url`; its `price` may be null.

## Error Handling

- Invalid `logo_url`, non-https `payment_url`, invalid `contact_email` or invalid `contact_phone`: 422 from Pydantic validation, no write.
- Logo image load failure: the image is hidden (public) or replaced by a text fallback (admin preview).
- Legacy service docs without `hide_price`: default false through Pydantic and `dp.get("hide_price", False)`.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Logo URL validation

For any string, `validate_logo_url` returns None when the trimmed string is empty, returns the trimmed value when it is an https URL with a host of at most 500 characters, and raises ValueError otherwise.

**Validates: Requirements 1.1, 1.2, 1.3**

### Property 2: Rejected tenant update leaves the tenant unchanged

For any tenant and any invalid `logo_url` (non-https scheme or longer than 500 characters), the update responds 422 and the stored tenant document equals its previous value.

**Validates: Requirements 1.3**

### Property 3: Public tenant allowlist

For any tenant document, with or without logo_url, the public tenant response has exactly the keys name, tenant_slug, timezone, currency, theme, provider_label and logo_url.

**Validates: Requirements 1.5, 1.6**

### Property 4: Hidden prices never leave the server

For any service with a mix of hidden and visible options, every public service entry and every booking response has `price` null and `hide_price` true for hidden options and the real price with `hide_price` false for visible options, the serialized JSON contains no hidden price value that is absent from the visible prices, and no `payment_url` key appears in catalog entries.

**Validates: Requirements 3.4, 3.5, 3.7, 4.10**

### Property 5: Legacy services default to visible

For any service document whose duration entries lack `hide_price`, parsing and public serialization treat every option as visible.

**Validates: Requirements 3.1, 3.2**

### Property 6: Booking snapshot keeps the real price

For any service and any chosen option, including hidden ones, the stored booking `price` equals the configured price.

**Validates: Requirements 3.6**

### Property 7: Price summary uses visible prices only

For any list of options, `priceSummary` returns on-request when all are hidden, and otherwise a value derived from the minimum over visible options only (chip for a single option, "from" for several).

**Validates: Requirements 3.10, 3.11**

### Property 8: Payment link conditional rules

For any booking type and any payment link value, validation accepts prepay only with an https link, accepts free with no link or an https link, and rejects any non-empty non-https link.

**Validates: Requirements 4.2, 4.3, 4.4, 4.5**

### Property 9: Booking outcome unchanged

For any booking type, price and payment link, `booking_outcome` returns (pending, link) exactly when the type is prepay and the price is above zero, and (confirmed, None) otherwise; hiding the price does not change the outcome.

**Validates: Requirements 3.13, 4.6, 4.9**

### Property 10: pay_later_url presence

For any service and booking, `pay_later_url` equals the service link when the type is free and a link exists, and is null otherwise.

**Validates: Requirements 4.7, 4.8**

### Property 11: Provider contact validation

For any string, `validate_contact_email` returns None for an empty trimmed string, the trimmed value when it is a valid email of at most 254 characters, and raises ValueError otherwise; `validate_contact_phone` returns None for an empty trimmed string, the trimmed value when it has 3 to 30 characters all from digits, space, `+`, `-`, `(`, `)`, `.`, and raises ValueError otherwise. A provider create or update with a rejected value responds 422 and leaves the stored provider unchanged.

**Validates: Requirements 7.2, 7.3, 7.4, 7.5, 7.6**

### Property 12: Provider contact details stay private

For any provider with any contact_email and contact_phone, every public provider response has exactly the keys id, name, image_url, description and availability, and no public catalog or booking response JSON contains either contact value.

**Validates: Requirements 7.7, 7.8**

### Property 13: Weekly-hours save preserves contact details

For any provider with any stored contact_email and contact_phone and any weekly-hours change, the update request built by the weekly-hours save carries the same contact_email and contact_phone, so the stored values are unchanged afterwards.

**Validates: Requirements 7.11**

## Testing Strategy

- Hypothesis (min 100 examples) for Properties 1 to 6, 8 to 12; tag: **Feature: logo-hideprice-paylink, Property N**. Property 2 and 6 run against the existing in-memory fake repositories used by current router tests.
- fast-check (min 100 runs) for Properties 7 and 13 (Property 13 on the pure function that builds the weekly-hours PUT body).
- Example tests: Details tab contact inputs (types, autocomplete, helper text, saved with "Save details"), logo header render, logo error hiding, preview fallback, hide-price checkbox in each row, duration picker and confirmation text, pay-later link attributes, logo-only tenant update, and updating the existing public allowlist tests.
- Layout (Requirement 5) is verified visually by the user.
