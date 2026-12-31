# Design Document: booking-cards-availability

## Overview

Backend adds a per-provider `availability` summary and a tenant `provider_label`. Frontend adds pure helpers (availability formatter, label helpers, flow resolver, price summary), a `Collapsible` UI primitive, redesigned provider and service cards, the single-service shortcut, a Profile field, and label usage in the admin Providers page and navigation. Languages: Python (FastAPI, Pydantic) and TypeScript (React 18, Vitest, fast-check, Hypothesis).

Weekday numbering is 0 = Monday … 6 = Sunday, matching `WeeklyWindowModel.weekday`. Stored weekly hours are already tenant-local times, so no timezone conversion is needed; the tenant timezone is shown once as a caption.

## Architecture

```mermaid
flowchart LR
  A[Admin Profile] -- PUT provider_label --> B[admin_tenant.py]
  B --> C[(tenant doc)]
  C --> D[public.py GET tenant / providers]
  D -- availability groups, provider_label --> E[PublicBookingFlow]
  E --> F[ProviderList / ServiceList cards]
  E --> G[lib/flow.ts resolver]
  E --> H[DurationPicker + service card]
```

## Components and Interfaces

### Backend

`app/domain/availability.py` (new, pure):

```python
def group_availability(weekly_hours: list[dict]) -> list[dict]:
    """Return [{'days': [int], 'start': 'HH:MM', 'end': 'HH:MM'}].
    One group per distinct (start, end); days ascending and unique.
    Sorted by (days[0], start). Unparseable/invalid entries are skipped."""
```

`app/domain/models.py`:
- `validate_provider_label(v: str) -> str`: strip; length 1–30; at least one letter; every char is a letter, space, hyphen, apostrophe (`'` or `’`); else `ValueError`.
- `Tenant.provider_label: str = "Provider"` (validated).
- `TenantUpdateIn.provider_label: str | None`; the "at least one field" check includes it.

`app/routers/public.py`:
- `_public_provider(doc)` adds `"availability": group_availability(doc.get("weekly_hours") or [])`.
- Tenant response adds `"provider_label": tenant.get("provider_label") or "Provider"`.
- `admin_tenant._serialize` and `me.serialize_tenant` add `provider_label`; `update_tenant` copies it into the body when provided.
- Cosmos queries keep `query_items(query=..., parameters=..., ...)` keyword form (no query changes are needed).

### Frontend

| Module | Contents |
| --- | --- |
| `src/lib/providerLabel.ts` | `DEFAULT_PROVIDER_LABEL`, `withArticle(label)` → "a consultant"/"an advisor", `pluralize(label)`, `lower(label)` |
| `src/pages/public/lib/availability.ts` | `formatAvailability(groups): string[]`, `formatDays(days)`, `formatTime("HH:MM")` |
| `src/pages/public/lib/flow.ts` | adds `resolveFlow` (below) |
| `src/pages/public/lib/pricing.ts` | `priceSummary(durationPrices, currency)` → `{kind:"chip", durationMinutes, price}` or `{kind:"from", price}` |
| `src/components/ui/collapsible.tsx` | shadcn-style wrapper over `@radix-ui/react-collapsible` |
| `src/components/DescriptionDisclosure.tsx` | collapsed-by-default description with "More"/"Less" toggle, `whitespace-pre-line`, `aria-expanded`; renders nothing for empty text |
| `steps/ProviderList.tsx` | Provider_Card grid |
| `steps/ServiceList.tsx` | Service_Card grid; exports `ServiceCard` for reuse |
| `PublicBookingFlow.tsx` | label usage, early service fetch, single-service shortcut |
| `ProfilePage.tsx` | Provider label input and preview |
| `Providers.tsx`, `AdminLayout.tsx` | plural label title, "Add {label}" button, nav link |

API types: `PublicTenant.provider_label: string`, `PublicProvider.availability: AvailabilityGroup[]`, `AvailabilityGroup = { days: number[]; start: string; end: string }`; admin `TenantDoc` and tenant API type gain `provider_label`.

#### Card structure (provider and service share it)

The card is a `Card` whose root is not a button. It contains:
1. A header row: Avatar (or service image) + text block (name, availability lines or badge/price) + a "Select" `Button` (min 44×44) on the right. The header text block is also wrapped in a button-like click target covering name and photo; on activation it calls `onSelect`.
2. Below the header, `DescriptionDisclosure`: a separate toggle button (min 44 px, `aria-expanded`, `aria-controls`) and a content region with `whitespace-pre-line`. The toggle handler calls `stopPropagation`, and the disclosure sits outside the select click target, so toggling never selects.

Grid: `grid grid-cols-1 gap-3 sm:grid-cols-2`. The page container widens from `max-w-md` to `max-w-md sm:max-w-2xl` on the provider and service steps so two columns fit.

#### Flow resolver

```ts
export interface FlowInput { providerCount: number; serviceCount: number | null } // null = not loaded
export interface FlowPlan {
  steps: Step[];                 // for the step indicator
  skipService: boolean;          // serviceCount === 1
  backFromDuration: Step | null; // null = no Back control
}
export function resolveFlow(i: FlowInput): FlowPlan;
```

Rules: `provider` is included iff `providerCount > 1`. `service` is omitted iff `serviceCount === 1`. `backFromDuration` is `"service"` when the service step is shown, otherwise `"provider"` when `providerCount > 1`, otherwise `null`. While `serviceCount` is `null` the service step is kept in `steps`.

Service loading moves to the moment a provider is selected (the existing effect already runs on the `service` step; the step stays `service` showing a loading state). When the fetch resolves with exactly one service, the flow sets `service` and moves to `duration`. Because a single-service provider is auto-advanced, Back from duration goes to `provider`, not `service`. For a single provider the first step is already `service`, so the same auto-advance applies.

#### Label usage

Customer-facing strings are built from `lower(label)`: heading `Choose {withArticle(label)}`, the empty and error states that mention providers, and the booking summary row label. The admin Providers page title is `pluralize(label)`, create button `Add {lower(label)}`, card title `New {lower(label)}`, empty text `No {lower(pluralize(label))} yet.`

## Data Models

Availability_Group (JSON): `{ "days": [0,1,2], "start": "11:00", "end": "17:00" }`.

Tenant document gains `provider_label: str` (absent in old documents is read as "Provider"; no migration). Public provider response keys: `id, name, image_url, description, availability`. Public tenant keys: `name, tenant_slug, timezone, currency, theme, provider_label`.

## Error Handling

- Invalid `provider_label` → 422 from Pydantic validation before any read-modify-write; stored tenant untouched. The Profile page shows the field error from `ValidationError.fieldErrors`.
- A weekly-hours entry that cannot be parsed is skipped by `group_availability` instead of failing the whole provider list.
- Service load failure on the service step keeps the existing error alert.
- Missing `provider_label` or `availability` in a response (older API during rollout) falls back to "Provider" and an empty list ("No set hours").

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Availability grouping is exact and unique

For any list of valid weekly windows, the set of (weekday, start, end) triples obtained by expanding the groups returned by `group_availability` equals the set of input windows, and no weekday appears twice within groups that share the same start and end.

**Validates: Requirements 1.2, 1.3, 1.5**

### Property 2: Availability groups are ordered

For any list of valid weekly windows, every group's `days` is strictly ascending and the groups are sorted by (first day, start).

**Validates: Requirements 1.4**

### Property 3: Public responses expose only allowlisted keys

For any provider document (including extra `weekly_hours`, `buffer_minutes`, `tenant_id`) and any tenant document, the public provider object has exactly the keys `id, name, image_url, description, availability`, and the public tenant object has exactly `name, tenant_slug, timezone, currency, theme, provider_label`; `provider_label` is "Provider" when unset.

**Validates: Requirements 1.1, 1.6, 6.6, 8.3**

### Property 4: Provider label validation

For any string `s`, `validate_provider_label(s)` succeeds iff the trimmed value has 1–30 characters, contains at least one letter, and consists only of letters, spaces, hyphens, and apostrophes; on success it returns the trimmed value.

**Validates: Requirements 6.2, 6.4**

### Property 5: Rejected label leaves the tenant unchanged

For any invalid `provider_label` submitted through the tenant update endpoint, the response is 422 and the stored tenant document is identical to its value before the request.

**Validates: Requirements 6.3**

### Property 6: Day formatting is lossless and canonical

For any non-empty subset of weekdays, expanding the string produced by `formatDays` (parsing "All week days", "A–B" ranges and comma lists) yields exactly the original subset; the string is "All week days" iff the subset has seven days, uses a range only for runs of three or more consecutive days, and lists days in ascending order.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**

### Property 7: Time formatting round trip

For any minute-of-day value, `formatTime` produces a 12-hour string with an AM or PM suffix that parses back to the same hour and minute, and contains ":" only when the minute is not zero.

**Validates: Requirements 2.5**

### Property 8: One availability line per group

For any list of availability groups, `formatAvailability` returns one line per group, and returns `["No set hours"]` for the empty list.

**Validates: Requirements 2.6, 2.7**

### Property 9: Price summary matches the duration options

For any non-empty list of duration prices, `priceSummary` returns a chip when there is exactly one option and a "from" summary equal to the minimum price otherwise.

**Validates: Requirements 4.2, 4.3**

### Property 10: Flow resolution from counts

For any provider count ≥ 1 and any service count (including not yet loaded), `resolveFlow` includes `provider` iff the provider count is above one, omits `service` iff the service count is exactly one, and sets `backFromDuration` to `"service"` when the service step is shown, else `"provider"` when the provider step exists, else `null`.

**Validates: Requirements 5.1, 5.3, 5.4, 5.5, 5.6**

### Property 11: Article and plural helpers

For any valid label, `withArticle` returns "an" followed by the lowercase label when the first letter is A, E, I, O, or U (any case) and "a" otherwise; `pluralize` returns the label unchanged when it ends in "s" or "S" and the label plus "s" otherwise.

**Validates: Requirements 7.1, 7.5**

### Property 12: Disclosure toggle never selects

For any provider or service card, activating the description toggle flips `aria-expanded` and does not call `onSelect`.

**Validates: Requirements 3.3, 3.7, 4.5**

## Testing Strategy

- **Property tests** (min 100 iterations each): Hypothesis for properties 1–5 (`backend/tests`), fast-check for properties 6–12 (frontend, `*.property.test.ts[x]`). Tag each with `Feature: booking-cards-availability, Property N: ...`.
- **Unit and example tests**: Provider_Card and Service_Card rendering (photo, initials fallback, availability lines, collapsed default, `whitespace-pre-line`, empty description, select action), single-service shortcut in `PublicFlow.test.tsx`, Profile field and preview, admin Providers label usage, public endpoints via the existing test client.
- **Existing tests to update** (note each change in the commit message): `steps.test.tsx` and `steps.property.test.tsx` (card markup no longer a single button; use the Select button and the name target), `PublicFlow.test.tsx` (heading text "Choose a provider" stays valid with the default label; flows where a provider has one service now skip to duration), `flow.test.ts` / `flow.property.test.ts` (kept; new resolver tests added), tests asserting the public tenant and provider key sets (add `provider_label`, `availability`), admin `Providers` tests (title stays "Providers" by default), `ProfilePage` tests (payload now includes `provider_label`).
- UI rendering and layout are checked by example tests and the user's local visual check, not by property tests.
