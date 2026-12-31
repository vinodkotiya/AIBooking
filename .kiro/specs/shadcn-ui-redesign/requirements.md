# Requirements Document

## Introduction

Redesign the whole booking app UI with Tailwind CSS v4 and shadcn/ui for a modern look. Scope: landing page, public booking flow (`/book/{slug}` and `/?t=`), admin area (layout and navigation, Providers, ProviderDetail, Bookings, Profile), and auth, loading and error states. Each tenant picks one of three color themes (neutral, wellness, warm) that the public booking pages apply. All screens support light, dark and system color modes. Existing behavior, routes, API calls, accessibility and user-visible texts used by tests stay unchanged.

Decisions: the admin chrome (header, navigation, tables) always uses the `neutral` theme. The Profile page shows a live preview of the selected tenant theme in a preview panel, so an admin sees the effect before visitors do. Dark mode applies everywhere, including admin.

## Glossary

- **Frontend**: The React 18 + Vite 5 single-page application in `frontend`.
- **Backend**: The FastAPI service in `backend`.
- **Tenant_Theme**: One of `neutral`, `wellness`, `warm`, stored as `theme` on the tenant document.
- **Color_Mode**: One of `light`, `dark`, `system`.
- **Effective_Mode**: `light` or `dark`, the result of resolving a Color_Mode against the `prefers-color-scheme` setting.
- **Theme_Provider**: Frontend module that holds the Color_Mode, persists it and applies the `.dark` class on `<html>`.
- **Tenant_Scope**: A wrapper element carrying the `data-theme` attribute that selects the Tenant_Theme CSS variables.
- **Mode_Toggle**: A control in the page header for choosing a Color_Mode.
- **UI_Kit**: The shadcn/ui components in `src/components/ui`.
- **Public_Flow**: The public booking pages.
- **Admin_App**: The signed-in admin pages.
- **Touch_Target**: An interactive control, which must be at least 44px by 44px.

## Requirements

### Requirement 1: shadcn/ui foundation

**User Story:** As a developer, I want shadcn/ui set up for Tailwind v4, React 18 and Vite, so that screens are built from consistent components.

#### Acceptance Criteria

1. THE Frontend SHALL resolve the `@/*` import alias to `src/*` in TypeScript, Vite and Vitest.
2. THE Frontend SHALL provide `components.json`, a `cn()` helper in `src/lib/utils.ts`, and CSS variable tokens in oklch with `@theme inline` in `src/index.css`.
3. THE UI_Kit SHALL contain button, card, input, label, textarea, select, badge, avatar, separator, skeleton, alert, dialog, dropdown-menu, tabs, table, toggle-group, switch and sonner components.
4. THE Frontend SHALL install only dependencies compatible with React 18.
5. WHEN `npm run build` runs, THE Frontend SHALL complete without type errors.

### Requirement 2: Tenant theme on the backend

**User Story:** As a tenant admin, I want to choose a theme for my booking pages, so that they match my business.

#### Acceptance Criteria

1. THE Backend SHALL accept exactly the values `neutral`, `wellness` and `warm` for `theme` in `TenantUpdateIn`.
2. IF `theme` is any other value, THEN THE Backend SHALL respond with status 422 and leave the stored tenant unchanged.
3. WHEN a tenant document has no `theme`, THE Backend SHALL return `neutral` in the admin tenant, `/api/me` and public tenant responses.
4. WHEN an admin updates `theme`, THE Backend SHALL store it and return it in the admin tenant response.
5. THE Backend SHALL include `theme` in `GET /api/public/tenants/{slug}`.
6. THE Backend SHALL keep the public tenant response free of keys outside the public allowlist (`name`, `tenant_slug`, `timezone`, `currency`, `theme`).
7. WHEN `TenantUpdateIn` contains only `theme`, THE Backend SHALL accept the request.

### Requirement 3: Theme and color-mode resolution

**User Story:** As a visitor, I want the page to follow the business theme and my light or dark preference.

#### Acceptance Criteria

1. THE Frontend SHALL map each Tenant_Theme to a `data-theme` value equal to the theme name.
2. IF a tenant theme is absent or unrecognized, THEN THE Frontend SHALL use `neutral`.
3. WHILE Color_Mode is `light` or `dark`, THE Theme_Provider SHALL resolve Effective_Mode to that value.
4. WHILE Color_Mode is `system`, THE Theme_Provider SHALL resolve Effective_Mode from `prefers-color-scheme`.
5. WHEN Effective_Mode changes, THE Theme_Provider SHALL add or remove the `dark` class on `<html>`.
6. WHEN the user selects a Color_Mode, THE Theme_Provider SHALL save it to localStorage.
7. WHEN the Frontend loads, THE Theme_Provider SHALL read the saved Color_Mode and default to `system` if the value is missing or invalid.
8. WHILE Color_Mode is `system`, WHEN the operating system preference changes, THE Theme_Provider SHALL update Effective_Mode.
9. THE Frontend SHALL define light and dark token values for each Tenant_Theme.
10. THE Frontend SHALL show a Mode_Toggle in the header of Admin_App and Public_Flow pages and on the landing page.

### Requirement 4: Public booking flow look

**User Story:** As a customer, I want a clean, card-based booking flow on my phone.

#### Acceptance Criteria

1. WHEN the Public_Flow loads a tenant, THE Public_Flow SHALL wrap its content in a Tenant_Scope using the tenant's theme.
2. THE Public_Flow SHALL render provider choices as cards, services as cards with a price badge, and durations as toggle cards.
3. THE Public_Flow SHALL render the provider header with an Avatar that shows initials when the image is missing or fails to load.
4. THE Public_Flow SHALL render dates as pill buttons, with unavailable dates keeping `aria-disabled="true"`.
5. THE Public_Flow SHALL render time slots in a grid and the booking form with UI_Kit inputs and labels.
6. WHEN a booking is confirmed, THE Public_Flow SHALL show a confirmation card with the booking summary.
7. THE Public_Flow SHALL show a step indicator for the current step.
8. WHILE data loads, THE Public_Flow SHALL show Skeleton placeholders with a status role.
9. IF loading or booking fails, THEN THE Public_Flow SHALL show an Alert with `role="alert"` and the existing message text.
10. THE Public_Flow SHALL keep every Touch_Target at least 44px in height and width.

### Requirement 5: Admin look and theme selection

**User Story:** As a tenant admin, I want a modern admin area and a way to pick my theme.

#### Acceptance Criteria

1. THE Admin_App SHALL use the `neutral` theme for header, navigation and content, independent of the tenant theme.
2. THE Admin_App SHALL render navigation as responsive tabs or a menu that works at 360px width.
3. THE Admin_App SHALL render Providers as cards, ProviderDetail with tabs and tables, and Bookings as a table with status badges.
4. THE Profile page SHALL show a theme selector offering `neutral`, `wellness` and `warm` with a color swatch each.
5. WHEN the admin selects a theme, THE Profile page SHALL show a preview panel inside a Tenant_Scope with that theme.
6. WHEN the admin saves the profile, THE Profile page SHALL send `theme` with the update and show a toast on success or an Alert on failure.
7. THE Admin_App SHALL keep all existing form labels, button names and API calls.

### Requirement 6: Landing and auth screens

**User Story:** As a visitor, I want a polished landing page and clear sign-in states.

#### Acceptance Criteria

1. THE landing page SHALL render a hero, feature cards and sign-in buttons using UI_Kit components.
2. WHILE authentication is loading, THE Frontend SHALL show a centered Skeleton or spinner with a status role.
3. IF authentication or tenant bootstrap fails, THEN THE Frontend SHALL show an Alert with `role="alert"` and the existing retry action.
4. THE Frontend SHALL keep the existing texts "Free Appointment Booking (Pay Later)" and "Pay later".

### Requirement 7: Regression safety

**User Story:** As a maintainer, I want behavior unchanged by the redesign.

#### Acceptance Criteria

1. THE Frontend SHALL keep all routes and API calls unchanged.
2. THE Frontend SHALL keep the texts "Available on:", "No available dates in the next 4 weeks" and "Later dates" and existing button names.
3. WHEN tests need changes because markup changed, THE tests SHALL continue to query by role, label or text.
4. WHEN `npx vitest --run` runs, THE Frontend SHALL pass all tests.
5. WHEN `python -m pytest -q` runs in `backend`, THE Backend SHALL pass all tests.
