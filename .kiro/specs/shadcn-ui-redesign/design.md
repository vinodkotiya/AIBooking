# Design Document: shadcn/ui Redesign

## Overview

The redesign replaces hand-written Tailwind markup with shadcn/ui components on Tailwind v4, React 18 and Vite 5. Behavior, routes and API calls stay the same. Two additions touch logic: a per-tenant `theme` field (backend and Profile page) and a light/dark/system color mode (frontend only).

Key decisions:
- **Admin theme**: the admin chrome always renders `neutral`. The Profile page previews the chosen tenant theme in a `data-theme` scoped panel. This avoids changing the admin look when a tenant picks `warm`, and keeps the admin consistent.
- **Theme scope**: tenant themes are CSS variable overrides under `[data-theme="wellness"]` and `[data-theme="warm"]`, with `.dark [data-theme=...]` variants. The scope wrapper can sit anywhere in the tree, which makes the Profile preview possible.
- **Dark mode**: `.dark` class on `<html>`, set by a small inline script in `index.html` before React mounts (avoids flash) and by `ThemeProvider` afterwards.
- **shadcn CLI**: pin a React 18 compatible release (`npx shadcn@2.x add ...`, with `--legacy-peer-deps` if peer warnings appear). If the CLI is unavailable, copy component sources from the shadcn registry.
- Language: TypeScript (frontend), Python (backend).

## Architecture

```
main.tsx
 └─ ColorModeProvider (mode, effective, setMode)      src/theme/ColorModeProvider.tsx
     └─ AuthProvider > BrowserRouter > App
         ├─ Landing (header with ModeToggle)
         ├─ Admin: AdminLayout (neutral) ─ Providers | ProviderDetail | Bookings | Profile
         │                                              Profile: ThemePicker + <TenantScope theme=draft> preview
         └─ Public: <TenantScope theme=tenant.theme> PublicBookingFlow </TenantScope>
 Toaster (sonner) mounted once in main.tsx
```

## Components and Interfaces

### Foundation
- `tsconfig.json`: `"baseUrl": "."`, `"paths": {"@/*": ["./src/*"]}`. `vite.config.ts`: `resolve.alias` `@` -> `./src` (also used by Vitest).
- `components.json`: style `new-york`, `tailwind.css = src/index.css`, `cssVariables = true`, aliases `@/components`, `@/lib/utils`, `@/components/ui`.
- `src/lib/utils.ts`: `cn(...inputs) = twMerge(clsx(inputs))`.
- `src/index.css`: `@import "tailwindcss"; @import "tw-animate-css"; @custom-variant dark (&:is(.dark *));` then `:root`/`.dark` neutral tokens (oklch), `[data-theme="wellness"]`, `[data-theme="warm"]` and their `.dark` variants overriding `--primary`, `--primary-foreground`, `--accent`, `--ring`, `--secondary`, `--radius`; `@theme inline` maps tokens to `--color-*`.
- Dependencies: `class-variance-authority`, `clsx`, `tailwind-merge`, `lucide-react`, `tw-animate-css`, `sonner`, `@radix-ui/react-{slot,label,select,avatar,separator,dialog,dropdown-menu,tabs,toggle-group,switch}`.

### Theme module (`src/theme/`)
```ts
export const TENANT_THEMES = ["neutral", "wellness", "warm"] as const;
export type TenantTheme = (typeof TENANT_THEMES)[number];
export type ColorMode = "light" | "dark" | "system";

export function resolveTenantTheme(value: unknown): TenantTheme;            // unknown -> "neutral"
export function resolveEffectiveMode(mode: ColorMode, prefersDark: boolean): "light" | "dark";
export function applyEffectiveMode(root: HTMLElement, eff: "light" | "dark"): void; // toggles .dark
export function loadColorMode(storage: Pick<Storage,"getItem">): ColorMode;  // invalid/missing -> "system"
export function saveColorMode(storage: Pick<Storage,"setItem">, mode: ColorMode): void; // key "color-mode"

export function ColorModeProvider(props: { children: ReactNode }): JSX.Element;
export function useColorMode(): { mode: ColorMode; effective: "light" | "dark"; setMode(m: ColorMode): void };
export function ModeToggle(): JSX.Element;          // DropdownMenu: Light / Dark / System, aria-label "Color mode"
export function TenantScope(props: { theme: unknown; className?: string; children: ReactNode }): JSX.Element; // <div data-theme=...>
export function ThemePicker(props: { value: TenantTheme; onChange(t: TenantTheme): void }): JSX.Element; // radio group with swatches
```
`ColorModeProvider` listens to `matchMedia("(prefers-color-scheme: dark)")` changes while mode is `system`.

### Shared UI
- `src/components/AppHeader.tsx`: brand/title slot, right slot, `ModeToggle`.
- `src/components/StepIndicator.tsx`: `Step 2 of 4` text with `aria-current="step"` dots, driven by existing `Step` from `lib/flow`.
- `src/components/LoadingState.tsx` (Skeleton with `role="status"`) and `ErrorAlert.tsx` (`Alert variant="destructive"` with `role="alert"`, optional retry Button).

### Screens
- **Landing**: Hero (gradient text heading, CTA Buttons), FeatureList as Cards with lucide icons, AuthButtons as Buttons, header with ModeToggle. `App.tsx` keeps the `max-w-screen-sm` wrapper only for non-landing routes; admin pages widen to `max-w-5xl` on `md`.
- **Public flow**: `PublicBookingFlow` wraps content in `TenantScope`. ProviderHeader uses Avatar (existing initials logic as `AvatarFallback`). ProviderList and ServiceList use Card buttons with Badge for price. DurationPicker uses `ToggleGroup type="single"` cards. DateStrip uses pill Buttons (keeps `aria-disabled`). SlotPicker uses a 3-column grid of Buttons. BookingForm uses Input, Label, Textarea. Confirmation uses a Card with a summary list. All controls `min-h-11 min-w-11`.
- **Admin**: AdminLayout header + nav as `Tabs`-style links on desktop and `DropdownMenu` below `sm`; Providers as Cards plus a Dialog for create/edit where a form is currently inline; ProviderDetail with `Tabs` (Details, Services, Availability) and `Table`; Bookings `Table` with status `Badge`; Profile form with `Select`, `Switch` where appropriate, `ThemePicker`, preview panel, `sonner` toast on save.
- **Auth screens**: AdminBootstrap and RequireAdmin loading use `LoadingState`, failures use `ErrorAlert` with the existing retry.

### Backend
- `models.py`: `ThemeName = Literal["neutral","wellness","warm"]`; `Tenant.theme: ThemeName = "neutral"`; `TenantUpdateIn.theme: ThemeName | None = None`; `_at_least_one` includes theme.
- `admin_tenant.py`: serializer adds `"theme": doc.get("theme") or "neutral"`; `update_tenant` writes `body["theme"]` when provided.
- `me.py`: tenant payload adds `theme` with the same default.
- `public.py` `get_tenant`: adds `"theme": tenant.get("theme") or "neutral"`.
- `src/api/adminTenant.ts`, `publicApi.ts`, auth/me types: add `theme: TenantTheme`; update payload accepts `theme`.

## Data Models

Tenant document: `theme: "neutral" | "wellness" | "warm"` (optional in storage, default `neutral`). No migration needed. localStorage key `color-mode`: `"light" | "dark" | "system"`.

## Error Handling

- Invalid `theme` returns 422 from pydantic validation before any write.
- Unknown theme from the API on the frontend falls back to `neutral`.
- Invalid or unavailable localStorage falls back to `system` (storage access is wrapped in try/catch).
- Profile save failure keeps the draft theme and shows an `Alert` (`role="alert"`).

## Testing Strategy

- Backend: hypothesis property tests for Properties 1-4; extend existing public allowlist test.
- Frontend: fast-check property tests for Properties 5-7 (minimum 100 runs). Example tests: `TenantScope` sets `data-theme`, ModeToggle changes class, Profile saves `theme`, Avatar fallback, DateStrip `aria-disabled`.
- Existing tests keep querying by role, label and text. Tests are edited only where markup necessarily changes (for example a `button` becoming a `radio` in the duration `ToggleGroup`); each edit is noted in the task.
- Visual quality (spacing, color) is checked manually by the user in task 10.
- Tag format: `Feature: shadcn-ui-redesign, Property N: <title>`.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system. Properties bridge human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Theme validation

For any string `s`, a tenant update with `theme = s` is accepted if and only if `s` is one of `neutral`, `wellness`, `warm`; for any rejected `s` the response is 422 and the stored tenant is unchanged.

**Validates: Requirements 2.1, 2.2**

### Property 2: Default theme

For any tenant document without a `theme` field, the admin tenant, `/api/me` and public tenant responses all return `theme = "neutral"`.

**Validates: Requirements 2.3**

### Property 3: Theme update round trip

For any valid theme `t` (including updates that contain only `theme`), updating a tenant with `t` and then reading the admin tenant and the public tenant returns `theme = t`.

**Validates: Requirements 2.4, 2.5, 2.7**

### Property 4: Public tenant allowlist

For any tenant document, the public tenant response keys are a subset of `name`, `tenant_slug`, `timezone`, `currency`, `theme`.

**Validates: Requirements 2.6**

### Property 5: Tenant theme resolution

For any value `v`, `resolveTenantTheme(v)` is a member of the three themes, equals `v` when `v` is one of them, and equals `neutral` otherwise.

**Validates: Requirements 3.1, 3.2**

### Property 6: Effective mode resolution and class application

For any mode in `light`, `dark`, `system` and any `prefersDark` boolean, `resolveEffectiveMode` returns the mode itself for `light` and `dark` and `dark` if and only if `prefersDark` for `system`; for any result, `applyEffectiveMode` leaves the `dark` class on the root element if and only if the result is `dark`.

**Validates: Requirements 3.3, 3.4, 3.5**

### Property 7: Color mode persistence round trip

For any color mode `m`, `loadColorMode` after `saveColorMode(m)` returns `m`; for any stored string that is not a valid mode, `loadColorMode` returns `system`.

**Validates: Requirements 3.6, 3.7**
