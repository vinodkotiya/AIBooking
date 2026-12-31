# Implementation Plan: shadcn/ui Redesign

## Overview

Foundation first (alias, deps, tokens, base components), then the backend `theme` field, then the theme/dark-mode module, then the screens in groups that touch separate files, then checkpoints, a local visual check and deploy. Frontend commands run from `frontend`, backend commands from `backend`. Property tests use the tag `Feature: shadcn-ui-redesign, Property N: <title>` and run at least 100 examples (hypothesis in the backend, fast-check in the frontend). When markup changes force a test edit, keep queries by role, label or text and list the change in the task notes of the commit message.

## Tasks

- [x] 1. Frontend foundation
  - [x] 1.1 Add dependencies, alias, `components.json` and `cn()`
    - `npm i class-variance-authority clsx tailwind-merge lucide-react tw-animate-css sonner` and the needed `@radix-ui/react-*` packages (slot, label, select, avatar, separator, dialog, dropdown-menu, tabs, toggle-group, switch)
    - Add `@/*` path in `tsconfig.json` (`baseUrl`, `paths`) and `resolve.alias` in `vite.config.ts` (also used by Vitest)
    - Create `components.json` (new-york, cssVariables) and `src/lib/utils.ts` with `cn()`
    - _Requirements: 1.1, 1.2, 1.4_

  - [x] 1.2 Add theme tokens to `src/index.css` and no-flash script to `index.html`
    - `@import "tw-animate-css"`, `@custom-variant dark`, neutral `:root`/`.dark` oklch tokens, `[data-theme="wellness"]` and `[data-theme="warm"]` overrides with `.dark` variants, `@theme inline` mapping; keep `overflow-x: hidden`
    - Inline script in `index.html` reads `color-mode` from localStorage and sets `.dark` before mount
    - _Requirements: 1.2, 3.9_

  - [x] 1.3 Add shadcn/ui components to `src/components/ui`
    - Use the shadcn CLI pinned to a React 18 compatible version; if it fails, copy the sources
    - button, card, input, label, textarea, select, badge, avatar, separator, skeleton, alert, dialog, dropdown-menu, tabs, table, toggle-group, switch, sonner
    - Ensure `npx tsc --noEmit` passes
    - _Requirements: 1.3, 1.5_

- [x] 2. Backend theme field
  - [x] 2.1 Add `theme` to models and routers
    - `ThemeName` Literal, `Tenant.theme` default `neutral`, `TenantUpdateIn.theme` and the at-least-one rule
    - `admin_tenant.py` serializer and update, `me.py` payload, `public.py` `get_tenant`, each defaulting to `neutral`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7_

  - [x]* 2.2 Write property test for theme validation
    - **Property 1: Theme validation**
    - **Validates: Requirements 2.1, 2.2**

  - [x]* 2.3 Write property test for default theme
    - **Property 2: Default theme**
    - **Validates: Requirements 2.3**

  - [x]* 2.4 Write property test for theme update round trip
    - **Property 3: Theme update round trip**
    - **Validates: Requirements 2.4, 2.5, 2.7**

  - [x]* 2.5 Write property test for public tenant allowlist
    - **Property 4: Public tenant allowlist**
    - **Validates: Requirements 2.6**

- [x] 3. Theme and color-mode module
  - [x] 3.1 Create `src/theme/` module
    - `themes.ts` (`TENANT_THEMES`, `resolveTenantTheme`), `colorMode.ts` (`resolveEffectiveMode`, `applyEffectiveMode`, `loadColorMode`, `saveColorMode`, try/catch around storage)
    - `ColorModeProvider` (matchMedia listener while `system`), `useColorMode`, `ModeToggle` (DropdownMenu, aria-label "Color mode"), `TenantScope`, `ThemePicker` (radio group with swatches)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.10_

  - [x]* 3.2 Write property test for tenant theme resolution
    - **Property 5: Tenant theme resolution**
    - **Validates: Requirements 3.1, 3.2**

  - [x]* 3.3 Write property test for effective mode resolution and class application
    - **Property 6: Effective mode resolution and class application**
    - **Validates: Requirements 3.3, 3.4, 3.5**

  - [x]* 3.4 Write property test for color mode persistence
    - **Property 7: Color mode persistence round trip**
    - **Validates: Requirements 3.6, 3.7**

  - [x] 3.5 Wire providers, types and shared components
    - `main.tsx`: wrap in `ColorModeProvider`, mount sonner `Toaster`
    - Add `theme: TenantTheme` to `PublicTenant`, admin tenant and me types and the update payload in `src/api/*`
    - Create `AppHeader`, `StepIndicator`, `LoadingState` (role=status), `ErrorAlert` (role=alert, optional retry)
    - _Requirements: 3.10, 4.7, 4.8, 4.9, 6.2, 6.3_

  - [x]* 3.6 Write example tests for the theme module
    - `TenantScope` sets `data-theme`; `ModeToggle` selection sets `.dark` and storage; `system` follows a mocked `matchMedia` change
    - _Requirements: 3.1, 3.5, 3.8_

- [x] 4. Checkpoint - foundation and theme
  - Run `npx tsc --noEmit` and `npx vitest --run` in `frontend`; ensure all tests pass, ask the user if questions arise.

- [x] 5. Landing page
  - [x] 5.1 Restyle `src/pages/landing/*`
    - Hero, FeatureList as Cards with lucide icons, AuthButtons, PlaceholderNotice as Alert, header with `ModeToggle`
    - Keep "Free Appointment Booking (Pay Later)" and button names
    - _Requirements: 6.1, 6.4, 3.10_

  - [x] 5.2 Update landing tests if markup changed
    - _Requirements: 7.2, 7.3_

- [x] 6. Public booking flow
  - [x] 6.1 Restyle flow shell and list steps
    - `PublicBookingFlow` (TenantScope with tenant theme, header with ModeToggle, StepIndicator, Back button, loading Skeletons, error Alerts), `ProviderHeader` (Avatar with initials fallback), `ProviderList`, `ServiceList` (Cards with price Badge), `Confirmation` (summary Card)
    - Keep exported message constants and texts such as "Pay later"
    - _Requirements: 4.1, 4.2, 4.3, 4.6, 4.7, 4.8, 4.9, 4.10_

  - [x] 6.2 Restyle selection and form steps
    - `DurationPicker` (ToggleGroup cards), `DateStrip` (pill Buttons, keep `aria-disabled`, "Available on:", "No available dates in the next 4 weeks", "Later dates"), `SlotPicker` (grid), `BookingForm` (Input, Label, Textarea)
    - _Requirements: 4.2, 4.4, 4.5, 4.10, 7.2_

  - [x] 6.3 Update public flow tests where markup changed
    - Note each edit (for example duration options now `radio` role) in the commit message
    - _Requirements: 7.2, 7.3_

- [x] 7. Admin shell, auth screens and Providers
  - [x] 7.1 Restyle `AdminLayout`, `Providers`, auth states and `App.tsx` width
    - Neutral chrome, responsive nav (tabs on `sm`+, DropdownMenu below), Providers as Cards, `AdminBootstrap` and `RequireAdmin` using `LoadingState` and `ErrorAlert`; `App.tsx` widens admin pages to `max-w-5xl` on `md`
    - _Requirements: 5.1, 5.2, 5.3, 5.7, 6.2, 6.3, 3.10_

  - [x] 7.2 Update `AdminLayout`, `Providers` and `AdminBootstrap` tests where markup changed
    - _Requirements: 7.3_

- [x] 8. ProviderDetail
  - [x] 8.1 Restyle `ProviderDetail.tsx`
    - Tabs for sections, Tables for services and availability, Dialog for destructive confirmations only if the page already confirms, Switch for active flags; keep labels and button names
    - _Requirements: 5.3, 5.7_

  - [x] 8.2 Update `ProviderDetail.test.tsx` where markup changed
    - _Requirements: 7.3_

- [x] 9. Bookings and Profile
  - [x] 9.1 Restyle `Bookings.tsx`
    - Table with status Badges, filters with Select/Label, empty state, Skeleton and Alert states
    - _Requirements: 5.3, 5.7_

  - [x] 9.2 Restyle `ProfilePage.tsx` and add theme selection
    - Card form with Input, Label, Select; `ThemePicker` bound to draft state initialised from `tenant.theme`; preview panel inside `TenantScope`; send `theme` on save; toast on success, `ErrorAlert` on failure
    - _Requirements: 5.4, 5.5, 5.6, 5.7_

  - [x] 9.3 Update `ProfilePage.test.tsx`
    - Keep existing assertions; add a test that selecting a theme and saving sends `theme` in the update call
    - _Requirements: 5.6, 7.3_

- [x] 10. Frontend checkpoint
  - From `frontend` run `npx tsc --noEmit`, `npx vitest --run` and `npm run build`; ensure all pass, ask the user if questions arise.

- [x] 11. Backend checkpoint
  - From `backend` run `.\.venv\Scripts\python -m pytest -q`; ensure all tests pass, ask the user if questions arise.

- [~] 12. Local visual check (user)
  - Restart the backend so the `theme` field is served (API on :8000); Vite on :5173 hot-reloads
  - Check landing, `/book/{slug}` and `/?t=` flow, admin Providers, ProviderDetail, Bookings and Profile at 360px and desktop width, in light, dark and system mode, with each of the three themes
  - Report issues to fix before deploy

- [ ] 13. Deploy
  - [~] 13.1 Commit and push after user approval
    - Stage the changed files by name and commit; the pending booking-date-availability deploy (task 6.1 of that spec) ships in the same push
    - Ask the user for approval before pushing to `main`; the push triggers the GitHub Actions deploy
    - _Requirements: 7.4, 7.5_

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP
- Property tests validate the universal properties in design.md; example tests cover UI behavior
- Admin chrome stays on the `neutral` theme; Profile previews the tenant theme

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1"] },
    { "id": 1, "tasks": ["1.2", "2.2", "2.3", "2.4", "2.5"] },
    { "id": 2, "tasks": ["1.3"] },
    { "id": 3, "tasks": ["3.1"] },
    { "id": 4, "tasks": ["3.2", "3.3", "3.4", "3.5"] },
    { "id": 5, "tasks": ["3.6", "5.1", "6.1", "6.2", "7.1", "8.1", "9.1", "9.2"] },
    { "id": 6, "tasks": ["5.2", "6.3", "7.2", "8.2", "9.3"] },
    { "id": 7, "tasks": ["13.1"] }
  ]
}
```
