# Requirements Document

## Introduction

Four small changes: the admin area takes on the look of the public booking page, customers no longer see a price for hidden-price bookings, the provider booking counter becomes a public popularity figure, and the "Already have a booking?" box appears only on the first two steps of the booking flow. Stack: FastAPI and Cosmos DB backend, React 18, Vite, Tailwind and shadcn frontend. Admin pages keep the neutral theme. Interactive controls are at least 44px high.

## Glossary

- **Admin_Shell**: The layout component (`AdminLayout`) that wraps every page under `/admin`.
- **Admin_Header**: The header bar at the top of the Admin_Shell.
- **Admin_Nav**: The navigation links Providers (tenant provider label, pluralized), Bookings and Profile.
- **Booking_Page**: The public booking flow at `/book/{slug}`.
- **Booking_Flow**: The ordered steps of the Booking_Page. Step 1 is the first visible step.
- **Lookup_Box**: The "Already have a booking?" card.
- **Confirmation_Screen**: The screen shown after a booking is created.
- **Manage_Page**: The public page at `/manage/{token}`.
- **Customer_Email**: Any booking email sent to the customer (audience `customer`).
- **Staff_Email**: Any booking email sent to the admin or provider (audiences `admin` and `provider`).
- **Hidden_Price_Booking**: A booking whose `hide_price` value is true.
- **Provider_Card**: One provider entry in the Booking_Page provider list.
- **Public_API**: The unauthenticated routes under `/api/public`.
- **Booking_Count**: The provider `booking_count` number, edited by the admin on the provider page.
- **Admin_Bootstrap**: The component (`AdminBootstrap`) that loads the signed-in admin's account (`/api/me`, and onboarding for a new user) before the Admin_Shell renders.

## Requirements

### Requirement 1

**User Story:** As a business admin, I want the admin area to look like my booking page, so that the whole product feels consistent.

#### Acceptance Criteria

1. THE Admin_Shell SHALL render a muted page background, an Admin_Header, and page content inside a centered container with the same horizontal padding as the Booking_Page.
2. THE Admin_Header SHALL display the text "Admin Dashboard".
3. WHERE the tenant has a name, THE Admin_Header SHALL display the business name; WHERE the tenant has a logo URL, THE Admin_Header SHALL display the logo before the business name.
4. IF the logo image fails to load, THEN THE Admin_Header SHALL hide the logo and keep the business name.
5. THE Admin_Header SHALL display the signed-in user's email address.
6. THE Admin_Header SHALL display a "Sign out" button and the existing color-mode toggle.
7. WHEN the admin activates "Sign out", THE Admin_Shell SHALL call the MSAL `logoutRedirect` function with the site origin as `postLogoutRedirectUri`.
8. THE Admin_Shell SHALL keep the neutral theme and SHALL NOT apply the tenant theme.
9. THE Admin_Shell SHALL render each routed admin page unchanged inside the content container.

### Requirement 2

**User Story:** As a business admin on a phone, I want a navigation that fits my screen, so that I can reach every admin page with one hand.

#### Acceptance Criteria

1. WHILE the viewport is at least the `sm` breakpoint, THE Admin_Shell SHALL display the Admin_Nav as horizontal tabs below the Admin_Header.
2. WHILE the viewport is below the `sm` breakpoint, THE Admin_Shell SHALL display the Admin_Nav through an "Admin menu" button in the Admin_Header.
3. THE Admin_Shell SHALL mark the tab of the current route as active.
4. THE Admin_Shell SHALL render every Admin_Nav link, the "Sign out" button and the "Admin menu" button with a minimum height of 44px and a minimum width of 44px.
5. WHILE the viewport is 320px wide, THE Admin_Header SHALL show no horizontal page scroll.

### Requirement 3

**User Story:** As a customer, I want no price shown on my booking when the provider hides prices, so that I see only what the provider chose to show.

#### Acceptance Criteria

1. WHEN a Hidden_Price_Booking is rendered, THE Confirmation_Screen SHALL omit the Price row and the Currency row.
2. WHEN a booking response has a `null` price, THE Confirmation_Screen SHALL omit the Price row and the Currency row.
3. WHEN a booking is not a Hidden_Price_Booking and has a price, THE Confirmation_Screen SHALL display the Price row from the booking response price and SHALL NOT read any price from the service list.
4. WHEN a Hidden_Price_Booking is rendered, THE Manage_Page SHALL omit the Price row.
5. WHEN a Customer_Email is rendered for a Hidden_Price_Booking, THE email template SHALL omit the Price row and SHALL NOT include the text "Price on request" or any amount.
6. WHEN a Staff_Email is rendered for a Hidden_Price_Booking, THE email template SHALL include the Price row with the real amount.
7. THE Public_API booking-creation response and the manage details response SHALL return a `null` price for a Hidden_Price_Booking.

### Requirement 4

**User Story:** As a business admin, I want to show a booking count on each provider, so that customers see how popular the provider is.

#### Acceptance Criteria

1. THE Public_API provider list SHALL include `booking_count` for each provider as an integer of 0 or more; a missing stored value SHALL be returned as 0.
2. THE Public_API provider list SHALL NOT include `display_order`.
3. WHERE a provider's `booking_count` is greater than 0, THE Provider_Card SHALL display the count with a small icon and the label "{n} bookings", using "1 booking" when the count is 1.
4. IF a provider's `booking_count` is 0 or missing, THEN THE Provider_Card SHALL omit the count.
5. THE provider detail page SHALL display the helper text "Shown on the booking page to show popularity." under the "Booking count" input.

### Requirement 5

**User Story:** As a customer who already booked, I want the booking lookup near the start of the flow only, so that later steps stay focused on choosing a time.

#### Acceptance Criteria

1. WHILE the Booking_Flow shows the provider step or the service step, THE Booking_Page SHALL display the Lookup_Box.
2. WHILE the Booking_Flow starts at the service step because the tenant has one provider, THE Booking_Page SHALL display the Lookup_Box on the service step only.
3. WHILE the Booking_Flow starts at the duration step because the tenant has one provider and that provider has one service, THE Booking_Page SHALL display the Lookup_Box on the duration step only.
4. WHILE the Booking_Flow shows the slot step, the details step or the Confirmation_Screen, THE Booking_Page SHALL NOT display the Lookup_Box.
5. WHILE the Booking_Flow shows the duration step and a service step precedes it, THE Booking_Page SHALL NOT display the Lookup_Box.

### Requirement 6

**User Story:** As a business admin whose session fails to load, I want a clear way to sign in again, so that I am not stuck on an error.

#### Acceptance Criteria

1. IF loading the admin account (the `/api/me` request or the onboarding request) fails, THEN THE Admin_Bootstrap SHALL show the message "Your session could not be loaded. Please sign in again." instead of "We could not set up your account. Please try again."
2. WHILE the Admin_Bootstrap shows the session error, THE Admin_Bootstrap SHALL display a primary "Sign out" button and a secondary "Retry" button, each with a minimum height of 44px.
3. WHEN the admin activates "Sign out", THE Admin_Bootstrap SHALL call the MSAL `logoutRedirect` function with `postLogoutRedirectUri` set to `window.location.origin + "/"`, which returns the admin to the home page to sign in again.
4. WHEN the admin activates "Retry", THE Admin_Bootstrap SHALL repeat the account load.
5. WHEN the account load succeeds, THE Admin_Bootstrap SHALL keep the existing behavior: the onboarding request for a user without a tenant, and the re-login handling of an expired session (401).
