# Design Document

## Overview

Four small changes, no new routes or data fields. Language: Python (backend) and TypeScript (frontend).

1. `AdminLayout.tsx` is restyled to match the public booking page. Sign-out already exists (`instance.logoutRedirect` in `AdminLayout`); it moves into the new header.
2. A hidden price produces no Price row on the Confirmation screen, the Manage page and customer emails. Staff emails keep the real price.
3. `_public_provider` returns `booking_count`; `ProviderList` shows it.
4. `LookupBox` renders only on the first two steps, decided by a pure function in `pages/public/lib/flow.ts`.

## Architecture and Components

### 1. Admin shell (`frontend/src/pages/admin/AdminLayout.tsx`)

Current state: `AppHeader` with a small timezone line, `Sign out` button, a mobile `Admin menu` dropdown and a desktop `nav`, on a `bg-background` page. `App.tsx` wraps admin pages in `max-w-screen-sm md:max-w-5xl`.

New structure (neutral theme; no `TenantScope`):

```tsx
<div className="min-h-screen w-full bg-muted/40 text-foreground">
  <AppHeader
    className="sticky top-0 z-10"
    title={
      <div className="flex min-w-0 flex-col">
        <HeaderTitle name={tenant?.name ?? "Admin Dashboard"} logoUrl={logoUrl} />  {/* name + logo */}
        <span className="truncate text-xs text-muted-foreground">Admin Dashboard</span>
      </div>
    }
    right={<>
      <span data-testid="admin-email" className="hidden max-w-[12rem] truncate text-sm text-muted-foreground md:inline">{email}</span>
      <AdminMenu /* sm:hidden, existing dropdown, also shows email and Sign out */ />
      <Button variant="outline" className="min-h-11 min-w-11" onClick={signOut}>Sign out</Button>
    </>}
  />
  <div className="mx-auto w-full max-w-md overflow-x-hidden p-4 sm:max-w-3xl md:max-w-5xl">
    <nav aria-label="Admin" className="hidden gap-1 pb-3 sm:flex">...tabs (existing linkClass)...</nav>
    <main className="min-w-0"><Outlet /></main>
  </div>
</div>
```

Decisions:

- The text "Admin Dashboard" is always present. When a tenant name exists, the title line shows the logo and name, and "Admin Dashboard" is the second line; with no tenant name yet, `HeaderTitle` shows "Admin Dashboard" alone and the subtitle is omitted, so the text is never duplicated.
- `HeaderTitle` is exported from `PublicBookingFlow.tsx` today. Reuse it by moving it to `src/components/HeaderTitle.tsx` (re-export from `PublicBookingFlow.tsx` so `ManagePage.tsx` imports keep working).
- Logo and name come from `me.tenant` (`/api/me` already returns `logo_url`; add `logo_url?: string | null` to `MeTenant`). The existing `/admin/tenant` fallback fetch stays and its `TenantInfo` gains `logo_url`.
- Email: `me?.email`. On mobile (below `md`) the email appears inside the "Admin menu" dropdown as a disabled label item, so the header does not overflow at 320px.
- The timezone line (`data-testid="tenant-timezone"`) moves to a small muted line under the nav on `sm` and up, so the existing information and tests are kept.
- Sign-out handler is unchanged: `instance.logoutRedirect({ postLogoutRedirectUri: window.location.origin })`.
- `App.tsx`: for `kind === "admin"` return `element` directly (the shell owns its width), like landing, booking and manage.
- The shell adds no logic to admin pages; `Outlet` renders as before.

### 2. Hidden price

Rule: a price is shown to a customer only when `hide_price` is false and `price` is not null.

Backend `app/email/templates.py`:

```python
def _price_text(data, audience):
    if audience == "customer" and data.hide_price:
        return None          # omit the Price row entirely
    if data.price is not None:
        return format_price(data.price, data.currency)
    return None
```

`_rows` already skips the row when `_price_text` returns `None`, so text and HTML both drop it. Other customer-visible text (subject, headline, payment note) does not contain a price today; the implementation checks `templates.py` for any other `data.price` use and applies the same rule. `notify.build_email_data` already sets `hide_price` from the booking or the service duration entry; no change. The manage-links email lists no price.

Backend public routes need no change: `create_booking` returns `"price": None if hide_price else str(price)` and manage details return `price_str = None` when hidden. Tests cover both.

Frontend:

- `Confirmation.tsx`: build the rows from a small pure helper `priceRows(booking, bookingType)` in `src/lib/confirmation.ts` returning `[]` when `booking.hide_price || booking.price === null`, otherwise the Price row (with the pay-later note) and the Currency row. The price comes only from `booking.price`; `PublicBookingFlow` does not pass `durationPrice` to `Confirmation`, so the service-list price is never used. `pay_later_url` button is unchanged.
- `ManagePage.tsx` line with `<Row label="Price">`: render only when `d.price !== null && !d.hide_price`.
- `formatPrice(null)` keeps its "Price on request" output for the duration list, which is a separate screen and unchanged.

### 3. Public booking count

Backend `public.py`:

```python
def _public_provider(doc):
    return {
        "id": str(doc["_id"]),
        "name": doc.get("name") or "",
        "image_url": doc.get("image_url"),
        "description": doc.get("description") or "",
        "availability": _safe_availability(doc),
        "booking_count": _count(doc.get("booking_count")),
    }
```

`_count(v)` returns `int(v)` when `v` is an int (not bool) and at least 0, else 0. `display_order` stays out.

Frontend:

- `publicApi.ts`: `PublicProvider.booking_count?: number`.
- `src/pages/public/lib/bookingCount.ts`: `bookingCountLabel(n?: number | null): string | null` returns `null` for missing, non-integer or values below 1; `"1 booking"` for 1; `"{n} bookings"` otherwise.
- `ProviderList.tsx`: under the availability lines, when the label is not null, render `<span className="flex items-center gap-1 text-xs text-muted-foreground"><Users className="size-3 shrink-0" aria-hidden="true" />{label}</span>` (lucide `Users`).
- `ProviderDetail.tsx`: add `<p className="text-xs text-muted-foreground">Shown on the booking page to show popularity.</p>` under the `pd-count` input. The private-field helper text on other inputs stays.

### 4. Lookup box visibility

`flow.ts` gains:

```ts
/** The Lookup box shows on the provider and service steps; when the flow starts at duration
 *  (one provider and one service) it shows on that first step only. */
export function showLookup(step: Step, steps: Step[]): boolean {
  if (step === "provider" || step === "service") return true;
  return step === "duration" && steps[0] === "duration";
}
```

`resolveFlow` already puts `duration` first only when there is one provider and one service. `PublicBookingFlow.tsx` passes `lookupSlug` through `{...lookup}` in each case today; replace the four spread uses with `lookupSlug={showLookup(step, steps) ? slug : undefined}` on the provider, service, duration and slot `Shell`s (slot and details pass nothing). While services are still loading for a single provider, `steps` starts with `service`, so the box shows on the service step, then on duration only if it became the first step.

### 5. Session error recovery (`frontend/src/auth/AdminBootstrap.tsx`)

Today any failure of `/me` or `/onboarding` sets `{ phase: "error", message: "We could not set up your account. Please try again." }` and renders `ErrorAlert` with a Retry action. The load logic, the onboarding call for a user without a tenant and the 401 handling in `apiRequest` stay unchanged.

Change:

- The error message becomes "Your session could not be loaded. Please sign in again."
- The error screen renders the message (as an alert) with two buttons in a row: a primary "Sign out" (default variant) and a secondary "Retry" (outline variant), both `min-h-11`.
- "Sign out" calls `instance.logoutRedirect({ postLogoutRedirectUri: window.location.origin + "/" })` with `instance` from `useMsal()` (same pattern as `AdminLayout.tsx`), which returns the admin to the home page.
- "Retry" keeps `setAttempt((n) => n + 1)`, which repeats the load.

Testing: example tests only (message text, Sign out call arguments, Retry re-calls the load). No property applies because the behavior does not vary over an input space.

## Data Models

No new stored fields. Changed shapes:

- `GET /api/public/{slug}/providers` item: adds `booking_count: int` (>= 0).
- `MeTenant` (frontend type): adds `logo_url?: string | null` (already in the `/api/me` response).
- `PublicProvider` (frontend type): adds `booking_count?: number`.

## Error Handling

- Missing, negative or non-integer stored `booking_count`: the public route returns 0; the card hides the count.
- Logo load failure in the admin header: `HeaderTitle` hides the image and keeps the name.
- `/admin/tenant` failure: the header shows "Admin Dashboard" without a business name.
- Sign-out failure is handled by MSAL; no extra handling.

## Testing Strategy

- Property tests: Hypothesis (backend) and fast-check (frontend), at least 100 runs each, tagged `Feature: admin-ui-tweaks, Property N`.
- Example tests: admin shell header content, Sign out call, 44px classes, helper text, flow wiring.
- Updated tests: `test_prop_provider_order_counter.py` (line asserting `booking_count` is absent from public responses becomes: present, `display_order` absent); `test_prop_email_templates_v2.py` and `test_prop_email_templates.py` (customer assertions for "Price on request" become "Price row absent"); `confirmation.logo.test.tsx` ("shows Price on request" becomes "no Price row"); `AdminLayout.test.tsx` (link list stays the same; add header assertions).

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Confirmation price rows

For any booking response, the Confirmation screen shows a Price row and a Currency row if and only if `hide_price` is not true and `price` is not null; when shown, the Price row value is derived only from `booking.price`.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 2: Manage page price row

For any manage details value, the Manage page shows a Price row if and only if `hide_price` is not true and `price` is not null.

**Validates: Requirements 3.4**

### Property 3: Email price by audience

For any booking email data and any audience, a customer email for a hidden-price booking contains no Price row, no "Price on request" text and no formatted amount in text or HTML; a staff email (admin or provider) for the same data contains the formatted real price; for a visible price every audience contains the formatted price.

**Validates: Requirements 3.5, 3.6**

### Property 4: Hidden price never leaves the public API

For any booking created through the Public API or read through the manage details route, when the stored or selected `hide_price` is true the response `price` is null.

**Validates: Requirements 3.7**

### Property 5: Public provider allowlist includes the count

For any stored provider document, `_public_provider` returns `booking_count` equal to the stored value when it is a non-negative integer and 0 otherwise, and never returns `display_order`.

**Validates: Requirements 4.1, 4.2**

### Property 6: Booking count label

For any integer `n`, `bookingCountLabel(n)` is `null` when `n < 1`, `"1 booking"` when `n == 1`, and `"{n} bookings"` when `n > 1`; for any missing, null or non-integer input it is `null`.

**Validates: Requirements 4.3, 4.4**

### Property 7: Lookup box visibility

For any provider count and service count, `showLookup(step, resolveFlow(...).steps)` is true for the provider step and the service step, true for the duration step only when the duration step is the first step of the plan, and false for the slot, details and confirmation steps.

**Validates: Requirements 5.1, 5.2, 5.3, 5.4, 5.5**
