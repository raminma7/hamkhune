# Hamkhuneh (هم‌خونه) — Global Iranian Community Platform — Project Plan

## 1. Project Vision

Build a comprehensive global community and discovery platform specifically for Iranians living outside Iran.

The platform should help people discover Iranian businesses, Persian-speaking professional services, concerts, celebrations, cultural events, and local communities based on their country and city.

The long-term vision is to become the primary destination for Iranians worldwide to discover local services, attend events, support Iranian businesses, and connect with their communities.

The platform must provide value to three main groups:

- Individuals looking for Iranian businesses, services, and events.
- Business owners looking to attract customers and grow their businesses.
- Event organizers looking to promote events and sell tickets.

The platform must be capable of operating internationally without requiring architectural changes for each new country or city.

The current objective is to implement the complete platform before making commercial launch, pricing, marketing, or customer acquisition decisions.

---

## 2. Core Business Principles

- Public browsing must always be free.
- Visitors must be able to browse without registration.
- Basic business listings must remain free.
- Basic event publishing must remain free.
- Revenue must come from optional paid services.
- Business verification must remain independent of paid membership.
- Sponsored content must be clearly identified.
- Support multiple countries, cities, currencies, and timezones.
- All functionality must be available in English and Persian.
- Commercial rules must be configurable by administrators.
- Prioritize security, privacy, reliability, and community trust.
- Implement the complete platform, not only an MVP.
- Do not assume any commercial launch strategy.

---

## 3. Language and Localization

The entire platform must be fully bilingual from the beginning:

- English — Left-to-right (LTR).
- Persian / Farsi — Right-to-left (RTL).

Bilingual support is a mandatory core requirement throughout every implementation phase.

### Localization Requirements

- All public pages must support both languages.
- All user dashboards must support both languages.
- Business owner and event organizer dashboards must support both languages.
- The entire administration dashboard must support both languages.
- Navigation, buttons, forms, labels, and validation messages must be translatable.
- Notifications and email templates must support both languages.
- Users must be able to switch languages at any time.
- Language preferences must persist across sessions.
- Layout direction must automatically adapt to the selected language.
- Business and event content must support separate English and Persian values.
- User-generated content may be submitted in either language without requiring both.
- Categories, countries, cities, and platform-managed content must support both languages.
- Search must work with English and Persian content.
- Persian search must support character normalization and common spelling variations.
- Support localized dates, numbers, currencies, and time formats.
- Support Gregorian and Persian calendar presentation where appropriate.
- Public pages must support multilingual SEO.
- Missing content translations must use an appropriate fallback.
- Do not automatically translate user-generated content without consent.
- Do not hardcode user-facing interface text.

A feature is not considered complete until it works correctly in both languages and layout directions.

---

## 4. User Roles and Permissions

A single account must be able to have multiple roles and manage multiple businesses or events.

Permissions must be enforced at the server level.

### Guest

- Browse businesses and events without registration.
- Search and filter content.
- Select a country and city.
- View business profiles and event details.
- Access publicly available contact information.
- Share businesses and events.

### Registered Member

- Manage personal profile and preferences.
- Save favorite businesses and events.
- Submit reviews and ratings.
- Follow businesses and event organizers.
- Receive relevant notifications.
- Report incorrect or inappropriate content.
- Purchase and manage event tickets.
- Manage personal orders and payment history.

### Business Owner

- Create and manage multiple businesses.
- Claim existing unclaimed business listings.
- Update business information.
- Manage opening hours, services, and contact information.
- Upload images and promotional content.
- Respond to customer reviews.
- Publish special offers.
- Purchase memberships and promotional placements.
- Manage subscriptions and payments.
- View business performance statistics.

### Event Organizer

- Create and manage multiple events.
- Manage organizer profiles.
- Publish free and paid events.
- Add external ticket purchase links.
- Sell tickets directly through the platform.
- Promote events through paid placements.
- Manage attendees and event check-ins.
- View event statistics and financial reports.
- Manage refunds and payouts.

### Administrator

- Manage users, roles, and permissions.
- Manage businesses, organizers, and events.
- Approve and moderate content.
- Manage ownership claims and verification requests.
- Manage reports and reviews.
- Configure pricing, memberships, and commissions.
- Manage advertisements and promotional placements.
- Manage transactions, refunds, and payouts.
- Monitor revenue and platform performance.
- Manage platform-wide settings.

Support granular administrative permissions so responsibilities can be assigned without granting unrestricted access.

---

## 5. Monetization Strategy

The platform must support a flexible freemium business model.

Core discovery features remain free, while businesses and event organizers can purchase optional services.

All commercial features must be configurable and individually enabled or disabled through the administration dashboard.

### 5.1 Free Business Listings

Every eligible business should be able to create a basic listing without payment.

Free listing capabilities may include:

- Business name and description.
- Category and services.
- Location and address.
- Contact information.
- Opening hours.
- Images.
- Website and social media links.
- Customer reviews and ratings.
- Standard search visibility.

Administrators must be able to configure listing limits and available features.

Free listings must not expire simply because the owner does not purchase a membership.

### 5.2 Paid Business Memberships

Support configurable paid membership plans.

Possible membership benefits include:

- Additional images and media.
- Enhanced business profiles.
- Advanced performance statistics.
- Special offers and promotions.
- Increased visibility.
- Additional profile functionality.
- Promotional opportunities.

Requirements:

- Support multiple membership tiers.
- Support monthly and yearly subscriptions.
- Allow administrators to create and modify plans.
- Allow configurable feature limits.
- Associate memberships with individual businesses.
- Support upgrades, downgrades, and cancellations.
- Automatically return expired memberships to the free plan.

Do not create predefined paid membership prices or commercial packages.

### 5.3 Featured Business Placements

Allow businesses to purchase additional visibility in:

- Homepage sections.
- Country pages.
- City pages.
- Category pages.
- Sponsored search results.
- Other configurable promotional areas.

Support configurable placement availability, duration, location targeting, pricing, and display priority.

Sponsored listings must be clearly labeled.

### 5.4 Event Promotion

Allow event organizers to purchase promotional services.

Possible promotional placements include:

- Homepage sections.
- Featured event sections.
- Country-specific pages.
- City-specific pages.
- Category-specific pages.
- Newsletters.
- Relevant user notifications.

Publishing standard events must remain free.

### 5.5 Ticket Sales Commission

The platform must support commission-based revenue from native ticket sales.

Administrators must be able to configure:

- Percentage-based commissions.
- Fixed transaction fees.
- Combined commission models.
- Country-specific commissions.
- Organizer-specific commission agreements.
- Applicable payment processing fees.
- Commission calculation rules.

All applicable fees must be clearly communicated before transactions are completed.

No commission rate should be predefined.

### 5.6 Advertising and Sponsorships

Support additional commercial opportunities:

- Sponsored advertisements.
- Corporate partnerships.
- Newsletter sponsorships.
- Seasonal advertising.
- Sponsored cultural events.
- Location-specific advertising.
- Category-specific advertising.
- Business lead generation where appropriate.

### 5.7 Commercial Configuration

Administrators must be able to configure:

- Membership plans and benefits.
- Membership prices.
- Listing limitations.
- Advertising prices.
- Promotion packages.
- Ticketing commissions.
- Supported currencies.
- Billing intervals.
- Country-specific pricing.
- Discount codes.
- Optional free trials.
- Promotional campaign rules.
- Feature availability.

The platform may support discounts and promotional offers as configurable functionality.

However, no initial offers, automatic discounts, free premium memberships, or early customer incentives should be created or activated by default.

All commercial decisions will be made by the platform owner after development is completed.

---

# Implementation Phases

## Phase 1 — Platform Foundation

Establish the core functionality required by all future modules.

Phase 1 is delivered in two parts so each can be built, tested in both languages and reviewed on its own.

### Phase 1A — Core platform, identity and bilingual interface

- [ ] Repository skeleton, local stack (docker-compose), CI, separate dev/test/production configuration.
- [x] Hamkhuneh design system ported to the web app (tokens, stylesheet, core components, app shell).
- [x] English and Persian localization.
- [x] Automatic RTL and LTR handling.
- [x] Persistent language preferences.
- [x] User registration and authentication.
- [x] Email verification.
- [x] Password recovery.
- [x] Account and profile management.
- [x] Account security and session management.
- [x] Multiple roles per account.
- [x] Granular role-based permissions.
- [x] Email communication infrastructure.
- [x] Administrative activity logging.
- [x] Basic administration functionality (users, roles and permissions, activity log).

### Phase 1B — Platform configuration and shared infrastructure

- [x] Country, region, and city management.
- [x] Currency management.
- [x] Timezone management.
- [x] Media upload and management.
- [x] Platform-wide settings.
- [x] Feature enablement and disablement.
- [x] Content moderation infrastructure.
- [x] Notification infrastructure.
- [x] Administration screens for all of the above.

### Expected Outcome

A secure, bilingual, and extensible foundation capable of supporting all future platform modules and international operation.

---

## Phase 2 — Public Website and Discovery

Build the main public-facing experience.

### Homepage

- [x] Country and city selector.
- [x] Main search functionality.
- [x] Popular business categories.
- [ ] Featured businesses.
- [x] Recently added businesses.
- [ ] Upcoming events.
- [ ] Featured events.
- [x] Popular cities.
- [x] Business registration entry point.
- [ ] Event publishing entry point.
- [x] Configurable homepage content sections.

Administrators should be able to control relevant homepage content and section availability.

> Phase 2 status: the categories, featured and recent businesses, upcoming and featured events sections, and the two entry points exist, can be switched on, off and reordered, and show honest empty states ("Coming soon"). Their boxes stay open until Phases 3 and 4 give them content (and, for featured items, Phase 6 the placements).

### Search and Filtering

Users should be able to search by:

- Business name.
- Event name.
- Organizer name.
- Category.
- Keywords.
- Country.
- Region.
- City.
- Date range.
- Supported languages.
- Verification status.
- Distance where location data is available.

Search requirements:

- [x] English and Persian search.
- [x] Persian text normalization.
- [x] Search suggestions.
- [x] Relevant result ranking.
- [x] Configurable sorting.
- [x] Location-based filtering.
- [x] Search pagination.
- [ ] Clearly labeled sponsored results.
- [x] Appropriate empty-result handling.

Sponsored content must not make unrelated results appear relevant.

> Phase 2 status: sponsored results are a separate, labelled list that only shows items matching the same query and filters, capped by a setting (tested with a stand-in source). The box stays open until Phase 6 provides real paid placements and the label has been seen on real results.

### Geographic Discovery

- [x] Dedicated country pages.
- [x] Dedicated city pages.
- [x] Location-specific business listings.
- [ ] Location-specific events.
- [x] Persistent location preferences.
- [x] Optional location detection with consent.
- [x] Ability to explore other cities without changing saved preferences.
- [ ] Map-based discovery.
- [x] Location-specific search engine optimization.

### Expected Outcome

Visitors can easily discover relevant businesses, services, and events anywhere in the supported geographic locations without creating an account.

---

## Phase 3 — Business Directory

Build a comprehensive directory of Iranian businesses and Persian-speaking professional services.

### Business Categories

Support configurable categories and subcategories, including:

- Restaurants and cafes.
- Grocery stores.
- Healthcare professionals.
- Legal services.
- Immigration services.
- Real estate.
- Beauty and wellness.
- Education.
- Travel services.
- Financial services.
- Professional services.
- Construction and home services.
- Automotive services.
- Retail stores.
- Online businesses.

Administrators must be able to create, edit, translate, reorder, and disable categories.

### Business Profiles

Each business should support:

- [x] Business name.
- [x] English and Persian descriptions.
- [x] Logo and cover image.
- [x] Image gallery.
- [x] Categories and subcategories.
- [x] Products and services.
- [x] Country, city, and address.
- [x] Map location.
- [x] Phone number.
- [x] Email address.
- [x] Website.
- [x] Social media links.
- [x] Opening hours.
- [x] Holiday opening hours.
- [x] Supported languages.
- [x] Service areas.
- [x] Physical, online, or hybrid business type.
- [x] Multiple business locations where applicable.
- [x] Special offers.
- [x] Reviews and ratings.
- [x] Verification status.
- [x] Membership status.
- [x] Business sharing functionality.

### Business Ownership

- [x] Allow owners to create multiple businesses.
- [x] Allow administrators to create unclaimed listings.
- [x] Allow owners to claim existing listings.
- [x] Implement ownership verification.
- [x] Detect and review duplicate listings.
- [x] Support verified ownership transfers.
- [x] Support multiple authorized business managers.
- [x] Support permanent and temporary closure statuses.
- [x] Allow owners to report incorrect business information.

Administrators may create unclaimed listings using appropriate publicly available business information.

Ownership verification must remain independent of paid membership.

### Business Owner Dashboard

- [x] Manage business information.
- [x] Manage business locations.
- [x] Manage images and media.
- [x] Manage opening hours.
- [x] Manage products and services.
- [x] Manage authorized team members.
- [x] Respond to reviews.
- [x] Manage special offers.
- [x] View business statistics.
- [x] Manage memberships. *(Phase 6: the Plan tab; offered once the owner configures plans and a provider)*
- [x] Purchase promotional placements. *(Phase 6: the Promotion tab)*
- [x] View invoices and payment history. *(Phase 6: the Plan tab and `/account/billing`)*

### Reviews and Ratings

- [x] Registered users can submit reviews.
- [x] Users can edit or delete their own reviews.
- [x] Business owners can respond to reviews.
- [x] Users can report inappropriate reviews.
- [x] Administrators can moderate reviews.
- [x] Prevent spam and duplicate reviews.
- [x] Prevent rating manipulation.
- [x] Maintain review moderation history.

Business owners must not be able to directly delete legitimate negative reviews.

### Special Offers

- [x] Create business-specific offers.
- [x] Configure offer start and end dates.
- [x] Configure offer terms and conditions.
- [x] Display active offers on business profiles.
- [x] Automatically expire outdated offers.
- [x] Support optional discount or redemption codes.

### Expected Outcome

A complete business directory where businesses can manage their presence, promote services, build trust, and reach potential customers.

---

## Phase 4 — Events and Cultural Activities

Build a comprehensive event discovery and publishing system.

### Event Categories

- Concerts.
- Nowruz celebrations.
- Yalda celebrations.
- Cultural festivals.
- Parties.
- Exhibitions.
- Workshops.
- Networking events.
- Community gatherings.
- Educational events.
- Theater and artistic performances.
- Sports and recreational events.

Event categories must be configurable and translatable. *(Done: administrators create, translate, reorder and switch off categories; none are seeded.)*

### Event Details

Each event should support:

- [x] Event title.
- [x] English and Persian descriptions.
- [x] Cover image and gallery.
- [x] Event category.
- [x] Organizer information.
- [x] Artists and performers.
- [x] Start and end date.
- [x] Start and end time.
- [x] Local timezone.
- [x] Country and city.
- [x] Venue name and address.
- [x] Map location.
- [x] Event capacity.
- [x] Free or paid event status.
- [x] Ticket prices and currencies.
- [x] External ticket purchase links.
- [x] Native ticketing configuration. *(Phase 7: the event's Ticket sales tab)*
- [x] Age restrictions where applicable.
- [x] Accessibility information.
- [x] Contact information.
- [x] Event cancellation policy.
- [x] Event status.
- [x] Featured promotion status. *(Phase 6: `events.promotion` follows live campaigns)*
- [x] Sharing functionality.

### Event Discovery

- [x] Upcoming events.
- [x] Calendar view.
- [x] Country-based event discovery.
- [x] City-based event discovery.
- [x] Category filters.
- [x] Date filters.
- [x] Free and paid event filters.
- [x] Featured events. *(Phase 6: from live "home" campaigns for events, labelled)*
- [x] Related events.
- [x] Save and share functionality.
- [x] Seasonal event collections.

### Organizer Profiles

- [x] Organizer name and description.
- [x] Profile images.
- [x] Contact information.
- [x] Website and social media links.
- [x] Upcoming events.
- [x] Previous events.
- [x] Verification status.
- [x] Organizer followers.

### Organizer Dashboard

Organizers should be able to:

- [x] Create and edit events.
- [x] Save unpublished drafts.
- [x] Submit events for approval.
- [x] Publish approved events.
- [x] Duplicate previous events.
- [x] Manage recurring events. *(weekly, monthly by day or nth weekday, chosen dates; each date its own event in a series)*
- [x] Reschedule or cancel events. *(also postpone and "back on"; the status always in words)*
- [x] Promote events. *(Phase 6: the event's Promotion tab)*
- [x] Manage external ticket purchase links.
- [x] Manage native ticketing. *(Phase 7: Ticket sales, Attendees and Check-in tabs; Payouts on the organizer)*
- [x] View event performance statistics.
- [x] Manage authorized organizer team members.

Past events should be archived automatically rather than deleted. *(Done: an hourly job; past events keep their page.)*

Canceled, postponed, and rescheduled events must clearly display their current status. *(Done.)*

### Expected Outcome

A complete event discovery and management system supporting cultural activities, concerts, celebrations, and both external and native ticket sales.

---

## Phase 5 — Administration and Trust

Build comprehensive administration and moderation functionality.

### Administration Modules

- [x] Administrative overview.
- [x] User management.
- [x] Role and permission management.
- [x] Business management.
- [x] Event management.
- [x] Organizer management.
- [x] Country and city management.
- [x] Category management.
- [x] Translation management.
- [x] Media management.
- [x] Business ownership claims.
- [x] Verification requests.
- [x] Review moderation.
- [x] User reports.
- [x] Duplicate content management.
- [x] Account suspension.
- [x] Homepage content management.
- [x] Platform settings.
- [x] Feature availability management.
- [x] Administrative activity logs.

### Content Statuses

Support appropriate publishing statuses:

- Draft.
- Pending approval.
- Published.
- Rejected.
- Suspended.
- Archived.

Event lifecycle statuses must be managed separately:

- Upcoming.
- Ongoing.
- Completed.

(Done in Phase 5: every content type uses the six publishing statuses through one moderation core; upcoming, ongoing and completed are computed from an event's dates, and postponed, rescheduled and cancelled are its separate `schedule_status`.)
- Postponed.
- Rescheduled.
- Canceled.

### Moderation and Verification

- [x] Business ownership verification.
- [x] Organizer verification.
- [x] Business approval workflows.
- [x] Event approval workflows.
- [x] Review moderation workflows.
- [x] Configurable moderation requirements.
- [x] Content reporting.
- [x] Rejection reasons.
- [x] Moderation history.
- [x] Appeal or correction requests.
- [x] Suspicious activity management.
- [x] Spam prevention.
- [x] Fraud prevention.

### Administrative Security

- [x] Granular administrative permissions.
- [x] Restricted access to sensitive information.
- [x] Administrative activity tracking.
- [x] Confirmation for destructive actions.
- [x] Audit logs for important changes.
- [x] Secure administrative authentication.

Basic moderation must be implemented alongside business and event publishing rather than postponed entirely to this phase.

### Expected Outcome

Administrators can manage the entire platform, maintain content quality, prevent abuse, and enforce platform policies without directly modifying stored data.

---

## Phase 6 — Monetization and Subscriptions

Implement the complete commercial infrastructure.

### Membership Management

- [x] Configurable free and paid membership plans.
- [x] Multiple membership tiers.
- [x] Configurable membership benefits.
- [x] Configurable feature limitations.
- [x] Monthly and yearly subscriptions.
- [x] Optional free trial functionality.
- [x] Subscription upgrades.
- [x] Subscription downgrades.
- [x] Subscription cancellation.
- [x] Membership expiration.
- [x] Renewal notifications.
- [x] Payment history.
- [x] Invoices.
- [x] Failed renewal handling.
- [x] Configurable grace periods.

Expired premium memberships must return to the free plan without deleting business listings.

### Advertising and Promotions

- [x] Featured business placements.
- [x] Featured event placements.
- [x] Country-specific advertising.
- [x] City-specific advertising.
- [x] Category-specific advertising.
- [x] Homepage advertising.
- [x] Newsletter sponsorships. *(Completed in Phase 8: the `newsletter` placement is sold as package days like the others and shows in each city's edition, labelled; no price is seeded)*
- [x] Configurable campaign durations.
- [x] Placement availability.
- [x] Advertisement approval workflows.
- [x] Advertisement performance statistics.
- [x] Automatic campaign expiration.
- [x] Configurable placement limits.
- [x] Campaign scheduling.

### Discount and Promotion Management

- [x] Configurable discount codes.
- [x] Fixed and percentage-based discounts.
- [x] Usage limitations.
- [x] Expiration dates.
- [x] Eligibility rules.
- [x] Optional trial periods.
- [x] Campaign enablement and disablement.

Do not create or activate any promotional campaigns by default.

### Payment Management

- [ ] Secure payment processing. *(Built for Stripe hosted Checkout: no card data here, signed and idempotent webhooks, idempotency keys; verified only with the stand-in provider. Tick after a run with Stripe test-mode keys)*
- [x] Multiple currencies.
- [x] Payment confirmation.
- [x] Failed payment handling.
- [x] Refund management.
- [x] Transaction records.
- [x] Payment reconciliation.
- [x] Applicable tax and invoicing requirements.
- [x] Prevention of duplicate charges.
- [x] Payment dispute handling.
- [x] Subscription payment management.

Paid features must activate only after verified payment confirmation or an explicitly authorized administrative action.

### Commercial Administration

Administrators must be able to manage:

- Membership plans.
- Feature availability.
- Pricing.
- Billing intervals.
- Advertisements.
- Promotional packages.
- Discounts.
- Subscriptions.
- Refunds.
- Transactions.
- Tax-related configuration.
- Supported currencies.

Do not hardcode commercial prices, membership benefits, fees, or commission rates.

### Expected Outcome

A complete commercial infrastructure capable of generating revenue through subscriptions, advertisements, and paid promotions whenever the platform owner decides to activate them.

---

## Phase 7 — Native Ticketing System

Allow event organizers to sell tickets directly through the platform.

Native ticketing is a required part of the complete platform and must not be treated as an optional future feature.

### Ticket Management

- [x] Multiple ticket types.
- [x] Configurable ticket prices.
- [x] Ticket quantities.
- [x] Early-bird ticket functionality. *(a label plus its own price, quantity and sales dates)*
- [x] VIP ticket functionality. *(the same, with the VIP label)*
- [x] Free and paid tickets.
- [x] Discount codes.
- [x] Sales start and end dates.
- [x] Ticket availability management.
- [x] Purchase limits.
- [x] Ticket reservation expiration.
- [x] Prevention of ticket overselling.
- [x] Configurable ticket fees.
- [x] Event capacity management.
- [x] Sold-out status.

### Customer Experience

- [x] Secure checkout.
- [x] Clear ticket price and fee breakdown.
- [x] Order confirmation.
- [x] Digital tickets.
- [x] Unique QR codes.
- [x] Personal ticket history.
- [x] Ticket delivery by email.
- [x] Downloadable tickets. *(printable ticket and order pages; "Save as PDF" from the print dialog)*
- [x] Cancellation requests.
- [x] Refund requests.
- [x] Event update notifications.
- [x] Event cancellation notifications.

### Organizer Features

- [x] Ticket sales dashboard.
- [x] Attendee management.
- [x] QR code validation.
- [x] Check-in management.
- [x] Prevention of duplicate ticket check-ins.
- [x] Ticket sales reports.
- [x] Attendee exports.
- [x] Revenue reports.
- [x] Refund management.
- [x] Event capacity monitoring.

### Financial Management

- [x] Configurable platform commissions.
- [x] Fixed and percentage-based fees.
- [x] Organizer payouts.
- [x] Organizer identity verification where required. *(done by the provider during payout-account onboarding)*
- [x] Refund calculations.
- [x] Transaction records.
- [x] Payment dispute handling.
- [x] Financial reconciliation. *(ticket payments go through the Phase 6 payments and reconciliation; statements per organizer)*
- [x] Payout status tracking.
- [x] Organizer financial statements.
- [x] Applicable tax and consumer protection requirements. *(Phase 6 tax rates on the quote and receipt, seller named on the receipt, refund policy shown before payment, full refund on cancellation; legal review still needed, see Known issues)*

Actual payment and payout availability must depend on supported countries, providers, and applicable legal requirements.

### Ticketing Security

- [x] Prevent ticket duplication.
- [x] Prevent unauthorized ticket access.
- [x] Prevent duplicate purchases caused by repeated requests.
- [x] Validate ticket ownership.
- [x] Maintain ticket validation history.
- [x] Protect attendee information.
- [x] Handle concurrent purchases safely.

### Expected Outcome

A complete and secure ticketing marketplace supporting ticket sales, customer orders, event attendance, organizer payouts, and configurable commission-based revenue.

---

## Phase 8 — Community and User Engagement

Introduce functionality that encourages users to return and interact with the platform regularly.

### User Engagement

- [x] Favorite businesses.
- [x] Favorite events.
- [x] Follow businesses.
- [x] Follow event organizers.
- [x] Personalized recommendations.
- [x] Upcoming event reminders.
- [x] City-specific notifications.
- [x] Weekly newsletters.
- [x] Business discounts and offers.
- [x] Referral functionality.
- [x] Community announcements.
- [x] Seasonal event collections.
- [x] Local community groups.

### Community Groups

- [x] Country-based groups.
- [x] City-based groups.
- [x] Group membership.
- [x] Group announcements.
- [x] Group discussions.
- [x] Group moderation.
- [x] Community reporting.
- [x] Group privacy settings.
- [x] Administrative controls.

### Notification System

Support notifications for:

- Upcoming events.
- Saved event reminders.
- Event rescheduling and cancellation.
- New events from followed organizers.
- Updates from followed businesses.
- Business offers.
- Ownership claim updates.
- Content approval and rejection.
- Subscription renewals.
- Payment confirmations.
- Ticket purchases.
- Refund and payout updates.
- Administrative announcements.

### Notification Preferences

Users must be able to control:

- Preferred language.
- Preferred countries and cities.
- Favorite categories.
- Event reminders.
- Business promotions.
- Newsletter subscriptions.
- Marketing consent.
- Notification channels.
- Notification frequency.

Marketing communications must respect consent and unsubscribe preferences.

### Expected Outcome

A regularly used community platform rather than a static directory of businesses and events.

---

## Phase 9 — Analytics and Business Intelligence

Build comprehensive analytics for administrators, business owners, and event organizers.

### Platform Analytics

- [x] Total registered users.
- [x] Active users.
- [x] Returning users.
- [x] User retention.
- [x] New businesses.
- [x] New events.
- [x] Active organizers.
- [x] Most popular countries and cities.
- [x] Most popular categories.
- [x] Search behavior.
- [x] Search conversion rates.
- [x] Revenue growth.
- [x] Membership conversion rates.
- [x] Content engagement.

### Business Analytics

- [x] Profile views.
- [x] Contact interactions.
- [x] Phone number clicks.
- [x] Website clicks.
- [x] Map and direction interactions.
- [x] Search appearances.
- [x] Advertisement performance.
- [x] Special offer engagement.
- [x] Favorite counts.
- [x] Follower counts.
- [x] Review statistics.

### Event Analytics

- [x] Event page views.
- [x] External ticket purchase link clicks.
- [x] Saved events.
- [x] Event shares.
- [x] Promotion performance.
- [x] Ticket sales.
- [x] Ticket revenue.
- [x] Attendance statistics.
- [x] Refund statistics.
- [x] Sales conversion rates.

### Financial Analytics

- [x] Monthly recurring revenue.
- [x] Membership revenue.
- [x] Advertising revenue.
- [x] Event promotion revenue.
- [x] Ticketing commission revenue.
- [x] Refund totals.
- [x] Failed payments.
- [x] Organizer payouts.
- [x] Subscription cancellations.
- [x] Revenue by country and city.
- [x] Revenue by commercial feature.

### Reporting

- [x] Configurable date ranges.
- [x] Country and city filters.
- [x] Business and event filters.
- [x] Historical comparisons.
- [x] Exportable reports.
- [x] Appropriate data visualization.
- [x] Role-specific reporting permissions.

### Privacy Requirements

- Collect only necessary analytics data.
- Respect user privacy preferences.
- Prevent unauthorized access.
- Avoid exposing sensitive personal information.
- Business owners must only access their own business analytics.
- Organizers must only access their own event analytics.
- Financial reports must respect currency differences.
- Clearly define how analytics and financial metrics are calculated.

### Metric definitions (Phase 9)

Every metric shows this line in the interface ("How it's calculated" / «چطور حساب می‌شه»); the registry is `apps/api/app/services/analytics_metrics.py` and `npm run i18n` refuses a metric without both labels. Days are counted in the item's city timezone (platform totals in the `analytics.timezone` setting, UTC by default). Money is in minor units, per currency, never added across currencies and never converted. Counts of people (followers, favorites, saves, group posts and comments, ticket buyers seen by administrators) below `analytics.min_count` (5) are shown as "fewer than 5" and small breakdown rows are merged into "Other"; their series are weekly, never daily.

| Key | Metric | How it is calculated | شاخص و نحوه‌ی محاسبه |
|---|---|---|---|
| `users.registered` | Registered members | Accounts with a confirmed email at the end of the range. Staff accounts are included. | **اعضای ثبت‌نام‌کرده**: حساب‌هایی که تا آخر این بازه ایمیلشان رو تأیید کردن. حساب‌های کارکنان هم حساب می‌شن. |
| `users.new` | New members | Accounts created in the range whose email was confirmed, by sign-up day. | **اعضای تازه**: حساب‌هایی که در این بازه ساخته شدن و ایمیلشان تأیید شده، بر اساس روز ثبت‌نام. |
| `users.active` | Active members per day | Signed-in members who used the site on a day, once per member per day, averaged over the range. Staff, Do Not Track and members who opted out are not counted; visits are not stored. | **اعضای فعال در روز**: اعضای واردشده‌ای که اون روز از سایت استفاده کردن، هر نفر یه بار در روز، میانگین روزهای بازه. کارکنان، «ردیابی نکن» و کسانی که شمارش رو خاموش کردن حساب نمی‌شن؛ بازدیدها ذخیره نمی‌شن. |
| `users.mau` | Active members this month | Members active at least once in the calendar month of the range's last day. | **اعضای فعال این ماه**: اعضایی که در ماه آخرین روز بازه دست‌کم یه بار فعال بودن. |
| `users.returning` | Returning members | Members active in the month who had also been active in an earlier month. | **اعضای برگشتی**: اعضای فعال این ماه که در یکی از ماه‌های قبل هم فعال بودن. |
| `users.retention` | Retention | For each month's sign-ups, the share active again 1 to 12 months later. | **ماندگاری**: برای ثبت‌نامی‌های هر ماه، سهم کسانی که ۱ تا ۱۲ ماه بعد دوباره فعال بودن. |
| `businesses.new` | New businesses | Businesses first published in the range, by the day in their city's timezone. | **کسب‌وکارهای تازه**: کسب‌وکارهایی که اولین بار در این بازه منتشر شدن، با روز به وقت شهر خودشان. |
| `events.new` | New events | Events first published in the range, by the day in their city's timezone. | **رویدادهای تازه**: رویدادهایی که اولین بار در این بازه منتشر شدن، با روز به وقت شهر خودشان. |
| `organizers.active` | Active organizers | Organizers with at least one published event that starts or was first published in the range. | **برگزارکننده‌های فعال**: برگزارکننده‌هایی که دست‌کم یه رویداد منتشرشده دارن که در این بازه شروع شده یا اولین بار منتشر شده. |
| `reviews.new` | New reviews | Reviews published in the range. | **نظرهای تازه**: نظرهایی که در این بازه منتشر شدن. |
| `offers.new` | New offers | Business offers created in the range. | **پیشنهادهای تازه**: پیشنهادهای ویژه‌ای که کسب‌وکارها در این بازه ساختن. |
| `posts.new` (hidden below the minimum) | New group posts | Posts written in community groups in the range. Small numbers are hidden. | **پست‌های تازه‌ی گروه‌ها**: پست‌هایی که در این بازه در گروه‌ها نوشته شده. عددهای کوچک نشون داده نمی‌شن. |
| `comments.new` (hidden below the minimum) | New comments | Comments on group posts in the range. Small numbers are hidden. | **کامنت‌های تازه**: کامنت‌هایی که در این بازه زیر پست‌های گروه‌ها نوشته شده. عددهای کوچک نشون داده نمی‌شن. |
| `engagement.views` | Page views | Views of business, event and organizer pages, at most one per visitor and page in 30 minutes. Bots, staff, the item's own team and Do Not Track are not counted. | **بازدید صفحه‌ها**: بازدید صفحه‌ی کسب‌وکارها، رویدادها و برگزارکننده‌ها، برای هر بازدیدکننده و صفحه حداکثر یه بار در ۳۰ دقیقه. ربات‌ها، کارکنان، تیم خودِ صفحه و «ردیابی نکن» حساب نمی‌شن. |
| `engagement.shares` | Shares | Uses of the share button on business, event and organizer pages. | **اشتراک‌گذاری‌ها**: دفعه‌هایی که دکمه‌ی اشتراک‌گذاری در صفحه‌ی کسب‌وکارها، رویدادها و برگزارکننده‌ها زده شده. |
| `engagement.follows` (hidden below the minimum) | New follows | Businesses and organizers followed in the range. Small numbers are hidden. | **دنبال‌کردن‌های تازه**: کسب‌وکارها و برگزارکننده‌هایی که در این بازه دنبال شدن. عددهای کوچک نشون داده نمی‌شن. |
| `engagement.favorites` (hidden below the minimum) | New favorites | Businesses added to favorites in the range. Small numbers are hidden. | **علاقه‌مندی‌های تازه**: کسب‌وکارهایی که در این بازه به علاقه‌مندی‌ها اضافه شدن. عددهای کوچک نشون داده نمی‌شن. |
| `engagement.saves` (hidden below the minimum) | New saves | Events saved in the range. Small numbers are hidden. | **ذخیره‌های تازه**: رویدادهایی که در این بازه ذخیره شدن. عددهای کوچک نشون داده نمی‌شن. |
| `places.views` | Views by place | Page views of the businesses and events of each city or country (the item's place, not the visitor's). | **بازدید بر اساس مکان**: بازدید صفحه‌ی کسب‌وکارها و رویدادهای هر شهر یا کشور (مکانِ خودِ صفحه، نه بازدیدکننده). |
| `categories.views` | Views by category | Page views of businesses and events, counted once for each of their categories. | **بازدید بر اساس دسته**: بازدید صفحه‌ی کسب‌وکارها و رویدادها، برای هر دسته‌ی اون‌ها یه بار. |
| `search.searches` | Searches | First pages of results shown on the search page. Bots, staff and Do Not Track are not counted. | **جستجوها**: صفحه‌ی اول نتیجه‌ها در صفحه‌ی جستجو. ربات‌ها، کارکنان و «ردیابی نکن» حساب نمی‌شن. |
| `search.zero` | Searches with no results | Searches that found nothing. | **جستجوهای بی‌نتیجه**: جستجوهایی که چیزی پیدا نکردند. |
| `search.clicks` | Result clicks | Clicks on businesses and events listed by a search, within 30 minutes of it. | **کلیک روی نتیجه‌ها**: کلیک روی کسب‌وکارها و رویدادهایی که یه جستجو نشون داده، تا ۳۰ دقیقه بعد از آن. |
| `search.converted` | Searches with a click | Searches whose results got at least one click. | **جستجوهای منجر به کلیک**: جستجوهایی که دست‌کم روی یکی از نتیجه‌هایشان کلیک شده. |
| `search.conversion` | Search conversion | Searches with at least one result click divided by searches. | **نرخ تبدیل جستجو**: جستجوهای منجر به کلیک تقسیم بر همه‌ی جستجوها. |
| `search.terms` | Search terms | Normalized search words with their counts only. Terms that look like an email, a link or a phone number are never kept; terms below the minimum are not shown. | **عبارت‌های جستجو**: کلمه‌های جستجوشده، یکدست‌شده و فقط با تعدادشان. عبارت‌هایی که شبیه ایمیل، لینک یا شماره تلفن باشن هیچ‌وقت نگه داشته نمی‌شن؛ عبارت‌های کمتر از حداقل نشون داده نمی‌شن. |
| `business.views` | Profile views | Views of the business page, at most one per visitor in 30 minutes. Your team, bots, staff and Do Not Track are not counted. | **بازدید صفحه**: بازدید صفحه‌ی کسب‌وکار، برای هر بازدیدکننده حداکثر یه بار در ۳۰ دقیقه. تیم خودت، ربات‌ها، کارکنان و «ردیابی نکن» حساب نمی‌شن. |
| `business.contacts` | Contact interactions | Phone, website and directions clicks added together. | **تماس‌ها و پیگیری‌ها**: جمع کلیک‌های تلفن، وب‌سایت و مسیریابی. |
| `business.calls` | Phone clicks | Taps on the phone number on the business page. | **کلیک تلفن**: دفعه‌هایی که روی شماره‌ی تلفن صفحه زده شده. |
| `business.website` | Website clicks | Clicks on the website link on the business page. | **کلیک وب‌سایت**: کلیک روی لینک وب‌سایت در صفحه‌ی کسب‌وکار. |
| `business.directions` | Directions clicks | Clicks on the map directions link. | **کلیک مسیریابی**: کلیک روی لینک مسیریابی نقشه. |
| `business.shares` | Shares | Uses of the share button on the business page. | **اشتراک‌گذاری‌ها**: دفعه‌هایی که دکمه‌ی اشتراک‌گذاری صفحه زده شده. |
| `business.search_impressions` | Search appearances | Times the business was listed on a first page of search results. | **دیده‌شدن در جستجو**: دفعه‌هایی که کسب‌وکار در صفحه‌ی اول نتیجه‌های جستجو آمده. |
| `business.search_clicks` | Clicks from search | Clicks on the business in search results. | **کلیک از جستجو**: کلیک روی کسب‌وکار در نتیجه‌های جستجو. |
| `business.search_ctr` | Search click rate | Clicks from search divided by search appearances. | **نرخ کلیک در جستجو**: کلیک از جستجو تقسیم بر دیده‌شدن در جستجو. |
| `business.campaign_impressions` | Ad impressions | Times the business's promotion campaigns were shown. | **نمایش تبلیغ**: دفعه‌هایی که کمپین‌های تبلیغی کسب‌وکار نشون داده شده. |
| `business.campaign_clicks` | Ad clicks | Clicks on the business's promotion campaigns. | **کلیک تبلیغ**: کلیک روی کمپین‌های تبلیغی کسب‌وکار. |
| `business.campaign_ctr` | Ad click rate | Ad clicks divided by ad impressions. | **نرخ کلیک تبلیغ**: کلیک تبلیغ تقسیم بر نمایش تبلیغ. |
| `business.offer_views` | Offer views | Times an active offer was shown on the business page. | **بازدید پیشنهادها**: دفعه‌هایی که یه پیشنهاد فعال در صفحه‌ی کسب‌وکار دیده شده. |
| `business.offer_code_reveals` | Offer codes shown | Taps on Show code under an offer. | **کدهای تخفیف نمایش‌داده‌شده**: دفعه‌هایی که «نمایش کد» زیر یه پیشنهاد زده شده. |
| `business.favorites` (hidden below the minimum) | Favorites | Members who have the business in their favorites now. Below the minimum it says only "fewer than". | **علاقه‌مندی‌ها**: اعضایی که الان این کسب‌وکار در علاقه‌مندی‌هایشانه. زیر حداقل فقط «کمتر از» نوشته می‌شه. |
| `business.followers` (hidden below the minimum) | Followers | Members who follow the business now. Below the minimum it says only "fewer than". | **دنبال‌کننده‌ها**: اعضایی که الان این کسب‌وکار رو دنبال می‌کنن. زیر حداقل فقط «کمتر از» نوشته می‌شه. |
| `business.new_favorites` (hidden below the minimum) | New favorites | Favorites added in the range, shown by week. Small numbers are hidden. | **علاقه‌مندی‌های تازه**: علاقه‌مندی‌های اضافه‌شده در این بازه، هفته به هفته. عددهای کوچک نشون داده نمی‌شن. |
| `business.new_followers` (hidden below the minimum) | New followers | Follows in the range, shown by week. Small numbers are hidden. | **دنبال‌کننده‌های تازه**: دنبال‌کردن‌های این بازه، هفته به هفته. عددهای کوچک نشون داده نمی‌شن. |
| `business.reviews` | New reviews | Published reviews written in the range. | **نظرهای تازه**: نظرهای منتشرشده‌ای که در این بازه نوشته شدن. |
| `business.rating` | Average rating | The average of all published reviews' stars (1 to 5). | **میانگین امتیاز**: میانگین ستاره‌های همه‌ی نظرهای منتشرشده (۱ تا ۵). |
| `business.reply_rate` | Reply rate | Reviews written in the range that have your reply, divided by reviews written in the range. | **نرخ پاسخ**: نظرهای این بازه که پاسخ تو رو دارن، تقسیم بر همه‌ی نظرهای این بازه. |
| `event.views` | Page views | Views of the event page, at most one per visitor in 30 minutes. Your team, bots, staff and Do Not Track are not counted. | **بازدید صفحه**: بازدید صفحه‌ی رویداد، برای هر بازدیدکننده حداکثر یه بار در ۳۰ دقیقه. تیم خودت، ربات‌ها، کارکنان و «ردیابی نکن» حساب نمی‌شن. |
| `event.ticket_clicks` | Ticket link clicks | Clicks on the external ticket link. | **کلیک لینک بلیت**: کلیک روی لینک بیرونی خرید بلیت. |
| `event.click_rate` | Ticket link click rate | Ticket link clicks divided by page views. | **نرخ کلیک لینک بلیت**: کلیک لینک بلیت تقسیم بر بازدید صفحه. |
| `event.saves` (hidden below the minimum) | New saves | Times the event was saved in the range. Small numbers are hidden. | **ذخیره‌های تازه**: دفعه‌هایی که رویداد در این بازه ذخیره شده. عددهای کوچک نشون داده نمی‌شن. |
| `event.saved_now` (hidden below the minimum) | Saved by | Members who have the event saved now. Below the minimum it says only "fewer than". | **ذخیره‌شده توسط**: اعضایی که الان این رویداد رو ذخیره کردن. زیر حداقل فقط «کمتر از» نوشته می‌شه. |
| `event.shares` | Shares | Uses of the share button on the event page. | **اشتراک‌گذاری‌ها**: دفعه‌هایی که دکمه‌ی اشتراک‌گذاری صفحه‌ی رویداد زده شده. |
| `event.search_impressions` | Search appearances | Times the event was listed on a first page of search results. | **دیده‌شدن در جستجو**: دفعه‌هایی که رویداد در صفحه‌ی اول نتیجه‌های جستجو آمده. |
| `event.search_clicks` | Clicks from search | Clicks on the event in search results. | **کلیک از جستجو**: کلیک روی رویداد در نتیجه‌های جستجو. |
| `event.campaign_impressions` | Promotion impressions | Times the event's promotion campaigns were shown. | **نمایش تبلیغ**: دفعه‌هایی که کمپین‌های تبلیغی رویداد نشون داده شده. |
| `event.campaign_clicks` | Promotion clicks | Clicks on the event's promotion campaigns. | **کلیک تبلیغ**: کلیک روی کمپین‌های تبلیغی رویداد. |
| `event.orders` (hidden below the minimum) | Paid orders | Ticket orders paid in the range (free orders included). | **سفارش‌های پرداخت‌شده**: سفارش‌های بلیتی که در این بازه پرداخت شدن (سفارش‌های رایگان هم). |
| `event.tickets_sold` (hidden below the minimum) | Tickets sold | Tickets in orders paid in the range, by ticket type. | **بلیت‌های فروخته‌شده**: بلیت‌های سفارش‌هایی که در این بازه پرداخت شدن، بر اساس نوع بلیت. |
| `event.gross` (hidden below the minimum) | Ticket sales | What buyers paid for tickets in the range, per currency (currencies are never added together). | **فروش بلیت**: مبلغی که خریدارها در این بازه برای بلیت پرداختن، جدا برای هر ارز (ارزها هیچ‌وقت با هم جمع نمی‌شن). |
| `event.commission` (hidden below the minimum) | Platform commission | The platform's commission on those sales, minus refunded commission, per currency. | **کمیسیون پلتفرم**: کمیسیون پلتفرم از این فروش‌ها، منهای کمیسیون برگشتی، جدا برای هر ارز. |
| `event.net` (hidden below the minimum) | Your share | Sales minus commission and refunds, per currency. | **سهم تو**: فروش منهای کمیسیون و بازپرداخت‌ها، جدا برای هر ارز. |
| `event.checked_in` (hidden below the minimum) | Checked in | Tickets scanned at the door (all of the event's tickets, whatever the range). | **ورودی‌ها**: بلیت‌هایی که دمِ در اسکن شدن (همه‌ی بلیت‌های رویداد، جدا از بازه). |
| `event.attendance_rate` | Attendance | Checked-in tickets divided by valid tickets. | **نرخ حضور**: بلیت‌های اسکن‌شده تقسیم بر بلیت‌های معتبر. |
| `event.refunded_tickets` (hidden below the minimum) | Refunded tickets | Tickets refunded (all of the event's tickets, whatever the range). | **بلیت‌های بازپرداخت‌شده**: بلیت‌هایی که پولشان برگشته (همه‌ی بلیت‌های رویداد، جدا از بازه). |
| `event.refund_amount` (hidden below the minimum) | Refunded amount | Money refunded to buyers in the range, per currency. | **مبلغ بازپرداخت**: پولی که در این بازه به خریدارها برگشته، جدا برای هر ارز. |
| `event.refund_requests` (hidden below the minimum) | Refund requests | Refund requests made in the range, by their status. | **درخواست‌های بازپرداخت**: درخواست‌های بازپرداختی که در این بازه ثبت شده، بر اساس وضعیت. |
| `event.conversion` | Sales conversion | Paid orders divided by page views. | **نرخ تبدیل فروش**: سفارش‌های پرداخت‌شده تقسیم بر بازدید صفحه. |
| `organizer.views` | Organizer page views | Views of the organizer's own page, at most one per visitor in 30 minutes. | **بازدید صفحه‌ی برگزارکننده**: بازدید صفحه‌ی خودِ برگزارکننده، برای هر بازدیدکننده حداکثر یه بار در ۳۰ دقیقه. |
| `organizer.followers` (hidden below the minimum) | Followers | Members who follow the organizer now. Below the minimum it says only "fewer than". | **دنبال‌کننده‌ها**: اعضایی که الان برگزارکننده رو دنبال می‌کنن. زیر حداقل فقط «کمتر از» نوشته می‌شه. |
| `finance.mrr` | Monthly recurring revenue | Paid memberships live on the day, monthly price (yearly ÷ 12), per currency. Trials and memberships granted by administrators are excluded. | **درآمد ماهانه‌ی تکرارشونده**: عضویت‌های پولیِ فعال در اون روز با قیمت ماهانه (سالانه ÷ ۱۲)، جدا برای هر ارز. دوره‌ی آزمایشی و عضویت‌هایی که مدیرها دادن حساب نمی‌شن. |
| `finance.revenue` | Revenue | Memberships, advertising, event promotion and ticket commission, per currency. No exchange-rate conversion. | **درآمد**: عضویت، تبلیغ، تبلیغ رویداد و کمیسیون بلیت، جدا برای هر ارز. بدون تبدیل نرخ ارز. |
| `finance.membership` | Membership revenue | Successful payments for memberships, renewals and upgrades. | **درآمد عضویت**: پرداخت‌های موفق عضویت، تمدید و ارتقا. |
| `finance.advertising` | Advertising revenue | Successful payments for business promotion campaigns. | **درآمد تبلیغات**: پرداخت‌های موفق کمپین‌های تبلیغی کسب‌وکارها. |
| `finance.event_promotion` | Event promotion revenue | Successful payments for event promotion campaigns. | **درآمد تبلیغ رویداد**: پرداخت‌های موفق کمپین‌های تبلیغی رویدادها. |
| `finance.ticket_commission` | Ticketing commission | Commission on paid ticket orders minus refunded commission. | **کمیسیون بلیت‌فروشی**: کمیسیون سفارش‌های بلیت پرداخت‌شده منهای کمیسیون برگشتی. |
| `finance.refunds` | Refunds | Money refunded in the range, per currency. | **بازپرداخت‌ها**: پولی که در این بازه برگشت داده شده، جدا برای هر ارز. |
| `finance.failed_payments` | Failed payments | Payments that failed in the range. | **پرداخت‌های ناموفق**: پرداخت‌هایی که در این بازه ناموفق بودن. |
| `finance.failed_amount` | Failed payment amount | The amount of those failed payments, per currency. | **مبلغ پرداخت‌های ناموفق**: مبلغ همین پرداخت‌های ناموفق، جدا برای هر ارز. |
| `finance.payouts_paid` | Organizer payouts paid | Payouts sent to organizers in the range, per currency. | **تسویه‌های پرداخت‌شده به برگزارکننده‌ها**: تسویه‌هایی که در این بازه برای برگزارکننده‌ها فرستاده شده، جدا برای هر ارز. |
| `finance.payouts_pending` | Organizer payouts pending | Payouts scheduled, held or on their way now, per currency. | **تسویه‌های در انتظار برگزارکننده‌ها**: تسویه‌هایی که الان زمان‌بندی‌شده، نگه‌داشته یا در راه هستن، جدا برای هر ارز. |
| `finance.new_subscriptions` | New paid memberships | Paid memberships started in the range (trials excluded). | **عضویت‌های پولی تازه**: عضویت‌های پولی که در این بازه شروع شدن (بدون دوره‌ی آزمایشی). |
| `finance.cancellations` | Membership cancellations | Paid memberships cancelled in the range. | **لغو عضویت‌ها**: عضویت‌های پولی که در این بازه لغو شدن. |
| `finance.cancellation_rate` | Cancellation rate | Cancellations divided by paid memberships live at the start of the range. | **نرخ لغو**: لغوها تقسیم بر عضویت‌های پولیِ فعال در اول بازه. |
| `finance.membership_conversion` | Membership conversion | New paid memberships in the range divided by published businesses that had no paid membership at its start. | **نرخ تبدیل عضویت**: عضویت‌های پولی تازه‌ی این بازه تقسیم بر کسب‌وکارهای منتشرشده‌ای که اول بازه عضویت پولی نداشتن. |

### Expected Outcome

Provide measurable value to businesses and organizers while helping administrators understand platform activity and financial performance.

---

## Phase 10 — Internationalization and Geographic Management

Ensure the complete platform can operate across multiple countries without requiring custom development for each location.

### Geographic Management

- [ ] Enable or disable individual countries.
- [ ] Enable or disable individual cities.
- [ ] Manage geographic hierarchies.
- [ ] Support country-specific categories where needed.
- [ ] Support localized country and city names.
- [ ] Support country-specific address formats.
- [ ] Support international phone number formats.
- [ ] Support location-specific content.

### Commercial Localization

- [ ] Country-specific currencies.
- [ ] Country-specific membership prices.
- [ ] Country-specific advertisement prices.
- [ ] Country-specific ticketing fees.
- [ ] Country-specific tax configuration.
- [ ] Country-specific payment availability.
- [ ] Country-specific feature availability.
- [ ] Country-specific commercial policies.

### International Operation

- [ ] Correct timezone handling.
- [ ] Localized date and time presentation.
- [ ] International payment compatibility.
- [ ] Geographic access restrictions where required.
- [ ] Country-specific legal document support.
- [ ] Configurable regional requirements.

The platform must not assume a specific initial country, city, currency, or commercial market.

### Expected Outcome

An internationally capable platform with geographic and commercial configuration managed through the administration dashboard.

---

## Phase 11 — Security, Privacy and Compliance

Implement comprehensive security and privacy functionality throughout the entire platform.

Security must be addressed during every phase, with this phase providing a complete final review.

### Security

- [ ] Secure authentication.
- [ ] Session management.
- [ ] Rate limiting.
- [ ] Abuse prevention.
- [ ] Input validation.
- [ ] Secure media uploads.
- [ ] Protection against unauthorized resource access.
- [ ] Protection against common application vulnerabilities.
- [ ] Secure handling of sensitive information.
- [ ] Secure payment confirmation.
- [ ] Administrative audit logs.
- [ ] Suspicious activity monitoring.
- [ ] Account recovery protection.

### Privacy

- [ ] Privacy policy management.
- [ ] Terms and conditions management.
- [ ] Cookie preferences.
- [ ] Marketing consent management.
- [ ] Personal data export.
- [ ] Account deletion requests.
- [ ] Data retention configuration.
- [ ] Consent history.
- [ ] Notification preference management.
- [ ] Location permission management.

### Compliance

- [ ] Support applicable GDPR requirements.
- [ ] Support applicable consumer protection requirements.
- [ ] Support country-specific legal requirements.
- [ ] Support applicable tax and invoicing requirements.
- [ ] Support payment provider compliance requirements.
- [ ] Support organizer verification requirements.
- [ ] Support configurable refund and cancellation policies.

Legal and financial requirements must be validated before commercial activation in each applicable jurisdiction.

### Expected Outcome

A secure and privacy-conscious platform with the necessary controls for international operation.

---

## Phase 12 — Testing and Production Readiness

Complete all testing, integration, and operational requirements.

### Functional Testing

- [ ] User authentication.
- [ ] Account management.
- [ ] User roles and permissions.
- [ ] Business registration and management.
- [ ] Business ownership claims.
- [ ] Event publishing and management.
- [ ] Search and filtering.
- [ ] Reviews and ratings.
- [ ] Administration workflows.
- [ ] Membership management.
- [ ] Subscription management.
- [ ] Advertising and promotions.
- [ ] Payment processing.
- [ ] Native ticketing.
- [ ] Refunds and payouts.
- [ ] Community functionality.
- [ ] Notifications.
- [ ] Analytics and reporting.

### Technical Testing

- [ ] Unit testing.
- [ ] Integration testing.
- [ ] End-to-end testing.
- [ ] Authorization testing.
- [ ] Security testing.
- [ ] Performance testing.
- [ ] Concurrent transaction testing.
- [ ] Data integrity testing.
- [ ] Payment failure testing.
- [ ] Error recovery testing.
- [ ] Mobile and desktop testing.
- [ ] Accessibility testing.

### Bilingual Testing

- [ ] English language testing.
- [ ] Persian language testing.
- [ ] LTR layout testing.
- [ ] RTL layout testing.
- [ ] Multilingual search testing.
- [ ] Translation completeness.
- [ ] Language fallback testing.
- [ ] Localized email testing.
- [ ] Localized notification testing.
- [ ] Currency and date formatting testing.

### Production Readiness

- [ ] Data backup procedures.
- [ ] Data recovery procedures.
- [ ] Error monitoring.
- [ ] Security monitoring.
- [ ] Application logging.
- [ ] Performance monitoring.
- [ ] Search engine optimization.
- [ ] Multilingual SEO.
- [ ] Sitemap management.
- [ ] Deployment procedures.
- [ ] Environment configuration.
- [ ] Operational documentation.
- [ ] Administrator documentation.
- [ ] Business owner documentation.
- [ ] Event organizer documentation.
- [ ] Final integration verification.

### Expected Outcome

A complete, tested, secure, bilingual, and production-ready platform containing all functionality described in this project plan.

Production readiness does not mean automatic commercial activation or public launch.

---

# Commercial Launch Restrictions

The current objective is development and implementation only.

The following decisions will be made separately by the platform owner after development is completed:

- Initial launch countries.
- Initial launch cities.
- Commercial launch date.
- Customer acquisition strategy.
- Membership pricing.
- Membership benefits.
- Advertising pricing.
- Event promotion pricing.
- Ticketing commission rates.
- Promotional offers.
- Free trial availability and duration.
- Early customer incentives.
- Marketing strategy.
- Corporate partnership strategy.
- Geographic expansion strategy.

Do not make assumptions about these decisions.

Do not create predefined commercial campaigns, initial customer offers, automatic discounts, or special early membership benefits.

Do not activate paid services using invented prices or commission rates.

Development must provide the necessary functionality and configuration controls without deciding the commercial strategy.

---

# Full Implementation Scope

This project must not be limited to an MVP.

All implementation phases are required parts of the complete platform:

- Platform foundation.
- Public discovery.
- Business directory.
- Events and cultural activities.
- Administration and moderation.
- Memberships and subscriptions.
- Advertising and promotions.
- Native ticketing.
- Organizer payouts.
- Community functionality.
- User engagement.
- Analytics and reporting.
- International operation.
- Security and privacy.
- Production readiness.

Do not skip or postpone planned functionality based on assumed market demand.

Do not require commercial validation before implementing planned features.

The platform owner will determine which completed features should be commercially available and when they should be activated.

---

# Development Guidelines

## Planning

- Do not select or assume a technology stack.
- Technical requirements will be provided separately.
- Inspect the existing project before making architectural decisions.
- Identify dependencies between implementation phases.
- Break each phase into smaller actionable tasks.
- Identify potential conflicts or missing requirements.
- Avoid unnecessary complexity and overengineering.
- Do not introduce unrelated features.

## Implementation

- Implement one phase at a time.
- Implement shared functionality in the appropriate foundational phase.
- Build reusable and maintainable modules.
- Keep commercial rules configurable.
- Do not hardcode pricing or commissions.
- Do not hardcode categories, countries, or cities.
- Do not hardcode user-facing interface text.
- Maintain full English and Persian compatibility.
- Ensure all features support RTL and LTR.
- Validate all user inputs.
- Enforce authorization on the server side.
- Protect sensitive and financial information.
- Maintain clear resource ownership boundaries.
- Include loading, empty, success, and error states.
- Preserve existing working functionality.
- Avoid unrelated changes.
- Maintain consistent data structures and business rules.
- Ensure future modules integrate correctly with existing functionality.

## Quality and Security

- Include appropriate automated tests.
- Test authorization and resource ownership.
- Test all payment-related functionality carefully.
- Handle errors and edge cases.
- Prevent unauthorized access.
- Prevent duplicate operations where appropriate.
- Protect uploaded files and personal information.
- Maintain data integrity.
- Respect privacy and consent requirements.
- Test every feature in both English and Persian.
- Do not use mock functionality as a replacement for completed features.
- Clearly document any external service requirements.

## Configuration

- All commercial features must be individually configurable.
- Administrators must be able to enable or disable features.
- Unconfigured paid services must remain inactive.
- No commercial pricing should be invented during development.
- No promotional campaigns should be automatically activated.
- Use development-only test data when necessary.
- Do not include fake businesses, events, or transactions in production data.
- Keep development, testing, and production configurations separate.

## Progress Management

- Use this PLAN.md as the main project roadmap.
- Keep task checkboxes updated.
- Mark tasks as completed only after implementation and verification.
- Document important technical decisions.
- Record incomplete tasks and known issues.
- Record technical debt.
- Record external dependencies and requirements.
- Summarize completed work at the end of each phase.
- Report blockers and unresolved requirements.
- Request approval before moving to the next major phase.

Do not mark a feature as complete unless it is functional, tested, secure, and available in both supported languages.

---

# Platform Success Metrics

The platform must support measuring the following metrics after commercial activation.

## Community Growth

- Registered users.
- Monthly active users.
- Returning users.
- Active countries and cities.
- User retention.
- Community engagement.

## Business Growth

- Total business listings.
- Claimed businesses.
- Verified businesses.
- Active business owners.
- Business profile engagement.
- Free-to-paid conversion rates.
- Membership retention.

## Event Growth

- Active event organizers.
- Published events.
- Event engagement.
- External ticket purchase clicks.
- Native ticket sales.
- Repeat organizer activity.
- Event attendance.

## Financial Performance

- Monthly recurring revenue.
- Membership revenue.
- Advertising revenue.
- Event promotion revenue.
- Ticketing commission revenue.
- Customer acquisition cost.
- Customer lifetime value.
- Subscription cancellation rates.
- Revenue by country and city.
- Revenue by commercial feature.

These metrics are reporting capabilities, not predefined commercial targets.

---

# Final Acceptance Criteria

The project is considered complete when:

- All implementation phases have been completed.
- All required modules are fully functional.
- The entire platform supports English and Persian.
- All functionality works correctly in RTL and LTR.
- User roles and permissions are properly enforced.
- Businesses and organizers can manage their resources independently.
- Administrators can manage the platform without code changes for supported configuration tasks.
- Memberships, subscriptions, advertising, and promotions are functional.
- Native ticketing, refunds, and organizer payouts are implemented.
- Commercial rules are configurable.
- No predefined launch offers or commercial prices are active.
- Geographic expansion does not require architectural changes.
- Security and privacy requirements have been addressed.
- Automated and manual testing has been completed.
- Required documentation is available.
- External dependencies and jurisdiction-specific limitations are documented.
- The platform is ready for production deployment.
- The platform owner retains full control over commercial activation and launch decisions.

---

# Long-Term Goal

Build the leading global digital ecosystem connecting Iranian communities, businesses, professional services, and cultural events worldwide.

The platform should be capable of becoming a sustainable and profitable international business while keeping its core discovery services free and accessible to everyone.

The development objective is to deliver the complete product and its commercial capabilities.

All pricing, marketing, promotional, customer acquisition, and launch decisions remain under the control of the platform owner.

---

# Implementation Record

This section is kept up to date by every development session. Read it before starting work.

## Phase status

| Phase | Scope | State |
|---|---|---|
| 1A | Core platform, identity, bilingual interface | Done (one item open: see Known issues) |
| 1B | Geography, currencies, timezones, media, settings, feature flags, moderation and notification infrastructure | Done (merged with 1A) |
| 2 | Public website and discovery | Built; the map waits for a tile provider (setup guide in README) |
| 3 | Business directory | Done; memberships, promotion and invoices are Phase 6 hooks (see Notes for Phase 4) |
| 4 | Events and cultural activities | Done; featured promotion is a Phase 6 hook and native ticketing Phase 7 (see Notes for Phase 5) |
| 5 | Administration and trust | Done; text messages and native ticketing still need their providers and phases (see Notes for Phase 6) |
| 6 | Monetization and subscriptions | Built and off until configured; real Stripe not yet exercised, newsletter placement is a hook for Phase 8 (see Notes for Phase 7) |
| 7 | Native ticketing | Built and off until configured (commission rule, Connect, feature switch); real Stripe Connect not yet exercised (see Notes for Phase 8) |
| 8 | Community and user engagement | Built; marketing mail, the newsletter, referral rewards and browser push stay off until configured (see Notes for Phase 9) |
| 9 | Analytics and business intelligence | Built; first-party counts only, exchange-rate totals not available until a rate source is configured (see Notes for Phase 10) |
| 10–12 | See the phases above | Not started |

## Technical decisions

- **Stack** (chosen by the platform owner: the same as the Verity project):
  - `apps/api`: Python 3.12+, FastAPI, SQLAlchemy 2 (async), Alembic, PostgreSQL 16, Redis (rate limits and the SAQ job queue).
  - `apps/web`: Next.js 15 (App Router), TypeScript, React 19.
  - The browser only talks to Next.js; `/api/*` is proxied to FastAPI so the session cookie stays first-party.
  - Local stack: `docker-compose.yml` (Postgres, Redis, Mailpit, API, worker, web). CI: GitHub Actions (ruff + pytest, lint + typecheck + i18n check + build, Playwright end-to-end).
- **Platforms:** web first (responsive). A mobile app comes in a later phase and will reuse the same API.
- **Design system:** the **Hamkhuneh** design system artifact (https://claude.ai/artifact/YYP2RB8NJP4X39eE8JwfPn) is the source of truth. `apps/web/src/design/tokens.json` is copied from it unchanged; `npm run tokens` generates `tokens.css`. `hamkhuneh.css` is its component stylesheet; `src/components/ui.tsx` ports its components to typed React with the same `hk-` classes. Screens the design system does not have yet are built only from its tokens and rules (`app.css`).
- **Languages:** Persian (`fa`, RTL) and English (`en`, LTR). Every URL is prefixed (`/fa/...`, `/en/...`). The chosen language is stored in the `hk_lang` cookie and, for signed-in users, on the account; the account wins. With no choice yet, the browser's `Accept-Language` decides, never the country. The API returns stable error codes; the web app translates them. Persian digits and the Solar Hijri calendar (with Gregorian) in Persian; Gregorian in English.
- **Accounts:** one account holds many roles. Roles are rows; permissions are a catalogue in code (`apps/api/app/services/permissions.py`). Every protected route checks a permission on the server. Resource-level access (managers of one business, members of one organizer team) will be separate membership tables in Phases 3 and 4.
- **Sessions:** an opaque random token in an `httpOnly`, `SameSite=Lax` cookie; only its SHA-256 is stored. Passwords use Argon2id.
- **Commerce:** nothing commercial is seeded or activated. The first administrator is created from environment variables only.
- **Places and money as data (1B):** countries, regions, cities, currencies and timezones are rows administrators add, with names in both languages as columns (`name_en`, `name_fa`). Nothing is seeded. Timezones can only be IANA names from the server's database. Public lists show only enabled rows whose parents are enabled; rows in use can't be deleted (disable instead).
- **Registries in code, values in the database (1B):** platform settings and feature switches (`apps/api/app/services/registry.py`), notification kinds and categories (`services/notifications.py`) and moderation statuses, transitions and reasons (`services/moderation.py`) are defined in code so the server knows types and rules; `npm run i18n` reads these files and requires a label in both languages for each key. Paid features are refused (`commercial_not_configured`) until Phase 6 implements `commercial_ready()`.
- **Files (1B):** a `Storage` interface with a local backend (`HK_MEDIA_ROOT`, a private volume on the API server, decided with the owner). Types are detected from content; images are re-encoded (no EXIF/GPS); PDFs with active content are refused and are always private downloads. An S3-compatible backend can be added behind the same interface.
- **Moderation (1B):** one status column (`ModeratedMixin`) and one `transition()` for every content type, registered in `MODERATABLE`; history in `moderation_events`, reports in `content_reports`. Media is the first type.
- **Notifications (1B):** in-app rows rendered by the web app from kind + params; email through the existing templates and queue; every email recorded in `email_log`.
- **Search (2, owner's choice):** PostgreSQL only, no separate service. `search_documents` is a derived index filled through the `SEARCHABLE` registry (`apps/api/app/services/search.py`), like `MODERATABLE`: each kind says how to load an item *only if public* and how to describe it. Text is normalized in Python (`services/textnorm.py`: Arabic → Persian letters, alef forms, harakat, tatweel, bidi controls, Persian/Arabic digits, ZWNJ both as a space and joined) and matched with `pg_trgm` (word similarity, typo-tolerant) plus a `simple` tsvector; ranking = title similarity ×3 + text similarity + full-text rank + exact/prefix bonus + editorial weight. Queries re-check that every place is enabled. Places are indexed today; changes are indexed in the same transaction.
- **Sponsored results (2):** a separate list, never mixed into the ranking; Phase 6 adds sources to `SPONSORED_SOURCES`; only items that match the same query and filters are shown, at most `search.sponsored_per_page`.
- **Home page (2):** sections are a registry in code (`services/homepage.py`), their on/off and order are rows (`homepage_sections`); popular cities are the administrators' ordered picks, then (once content exists) the cities with most published items. Content sections read the search index, so new kinds appear without changes here.
- **Saved place (2):** the `hk_place` cookie (`ca/toronto`) on the device and `home_country_id`/`home_city_id` on the account; the account wins after sign-in, like the language. Only the visitor sets it (picker, "Make this my city", "Use my location"); place pages and search filters explore without changing it. A saved place that is disabled later is ignored (its still-public country is kept).
- **Location detection (2, owner's choice):** only after the visitor presses "Use my location": the browser's position → nearest public city (`GET /api/geo/nearest`), nothing stored. Fallback by internet address (`POST /api/geo/locate`) from a local MaxMind-format database (`HK_GEOIP_DB`), offered only when the `discovery.ip_location` setting is on (off by default) and the file exists; the address isn't stored or logged.
- **Map (2, owner's choice):** MapLibre GL (BSD-3), loaded only on pages with a map; the tile style URL is the `map.style_url` setting, empty by default (the map then says it isn't available and the places stay listed).
- **Directory (3, owner's choices):** ownership is proven by a code texted to the listing's phone (Twilio, off until `HK_SMS_BACKEND=twilio` and its keys are set) or by documents a reviewer checks; the phone method is only for unclaimed listings whose number an administrator entered (`phone_by_admin`), never a number the claimant typed. New businesses and reviews wait for a moderator while `directory.business_pre_approval` / `directory.review_pre_approval` are on (both on by default); edits to published businesses go live. The average rating shows from `directory.rating_min_reviews` (3) published reviews. Verification is separate from the plan (`businesses.plan` is always "free" until Phase 6).
- **Directory data (3):** `app/models/directory.py`, migration `0004`. Categories two levels deep, nothing seeded. A business has its own name (never translated, plus `name_alt` in the other script) and both-language texts; locations (primary one drives search and the map), weekly and dated hours in the city's timezone, services, service areas, gallery (`business_media`). Per-business access in `business_members` (owner / manager); `services/directory.managed()` answers 404 to anyone else unless they hold `directory.manage`. Invitations and transfers are hashed single-use tokens (7 days). Duplicates (pg_trgm on the normalized name in the same city, phone digits, website host) are flagged for administrators. Daily counters (`business_stats_daily`) hold no personal data.
- **Directory in search and moderation (3):** `business` and `category` register themselves in `SEARCHABLE` and `business`, `review`, `review_reply`, `offer` in `MODERATABLE` (`services/directory.py`, `services/reviews.py`); adapters gained `on_change` (re-index the business, notify), `summary` and `on_report`. `search_documents.attributes` carries `mode:*`, `status:*`, `offer:active`; "open now" is a SQL subquery on each location's hours in its city's timezone, and result cards recompute it in the browser from `data.hours`. Permanently closed businesses leave search but keep their page.
- **Reviews (3):** one live review per person and business (partial unique index), author account older than `directory.review_min_account_hours`, business members refused, rate-limited; repeated text or more than two links always waits for a moderator; every edit keeps a `review_revisions` row; the author deletes (archives) their own; businesses reply (one public reply) or report, never delete.
- **Offers (3):** shown only between `starts_at` and `ends_at`; the hourly `expire_offers` job archives ended ones. Optional code. Moderators can suspend an offer.
- **Background jobs (3):** "Rebuild search index" now runs as the `reindex_search` job; `refresh_geoip` (weekly, only with MaxMind keys) downloads, checks and swaps the GeoLite2 file.
- **Events (4, owner's choices):** new events and organizers wait for a moderator while `events.event_pre_approval` / `events.organizer_pre_approval` are on (both on by default); edits and date changes of published events go live. Organizer verification = documents a reviewer checks **plus** a code texted to the organizer's phone while text messages are configured (otherwise documents only, and the reviewer sees "phone not checked"); never tied to a plan. Recurrence: weekly, monthly (day or nth/last weekday), chosen dates, at most `events.recurrence_max` (52) per call. An event is past when its end (or start + `events.default_duration_hours`, 3) has passed; postponed events wait. Saving needs an account. Followers and savers are told in the app and by email (category `events`, email on by default, can be switched off). Organizers are separate profiles with teams; one person can run several.
- **Events data (4):** `app/models/events.py`, migration `0005`. Times are UTC instants plus the city's IANA zone; organizers type local wall-clock times (`starts_local`), times skipped by daylight saving are refused, recurrences keep the local time across changes. `schedule_status` (scheduled, rescheduled, postponed, cancelled) and `phase` (upcoming, past) are separate from the moderation status. Prices are the organizer's own, in an enabled currency they choose, displayed as entered (no fees, nothing sold). Ticket links are external and counted. Per-organizer access in `organizer_members` (`services/events.managed_organizer/managed_event`, 404 for others; `events.manage` for administrators); invitations and transfers are hashed tokens; `event_organizer` is given automatically. Daily counters hold no personal data.
- **Events in search, moderation and jobs (4):** `event` and `organizer` in `SEARCHABLE` (feature "events") and `MODERATABLE`; attributes `price:free|paid`, `schedule:*`, `collection:<slug>`. The search date filter now uses each item's local day (`data.tz`). Follower notices are a background job started after the commit (`notifications.AfterCommit`, carried in the same list as emails); `archive_past_events` runs hourly. Seasonal collections = automatic rule (categories within an event-date window) + administrators' additions, pins and exclusions + organizers' tags (approved by administrators when the collection says so), shown only inside their display window.
- **Dates on the web (4):** `lib/jalali.ts` uses ICU's Solar Hijri arithmetic (unit-checked against the browser's calendar from 1990 to 2080; the API's `services/jalali.py` is the same, for emails). `DatePicker` (Solar Hijri in Persian with Gregorian days beside, Gregorian in English) replaced every browser date input. Event dates are formatted in the event's own timezone; Persian dates are built from parts (Node's ICU orders them differently from browsers). Calendar addresses always hold a Gregorian day.
- **Administrator sign-in (5, owner's choice):** an emailed six-digit code at every sign-in of an account holding `admin.access` (`services/mfa.py`, `login_codes`, `sessions.mfa_at`); until it is entered the session holds no administrative permission (`rbac.effective_permissions`, 403 `mfa_required`). The most sensitive actions (roles, account suspension, settings, features, moderation rules, revealing personal data) use `require_fresh()`: a new code when the last one is older than 15 minutes (403 `step_up_required`; the web app's `StepUpDialog` asks and retries). Codes: hashed, per session, 10 minutes, five tries, `HK_RL_MFA` per account.
- **Moderation configuration (5):** reasons are rows (`moderation_reasons`, keys `c_<slug>`, both languages, per content type and action: reject, suspend, report, appeal); while a type and action has none, the built-in `REASONS` apply. Nothing is seeded. Requirements per content type (`moderation_rules`): pre-approval (still the settings), minimum account age, back to review after N reports (a SYSTEM transition `published → pending`), hold flagged accounts, note required. Custom labels travel with notifications (`reason_labels`).
- **Appeals (5, owner's choices):** owners and authors of rejected or suspended content, rejected business claims or organizer verifications, and suspended accounts (`POST /auth/appeal` with email and password, no session) appeal once per decision within `moderation.appeal_days` (30); any reviewer with `appeals.review` plus that kind's permission decides. Upheld = the decision is undone (reviewer transition with history, account reactivated, or the request back in its queue); denied = final, with a reason.
- **Trust (5, owner's choice: flag, hold, rate-limit):** `services/trust.py` records signals (sign-up bursts per network, repeated text, many links, many reports, many rejections, failed sign-in and phone codes) in `risk_signals`, flags accounts (`users.risk_flagged_at`): their new content waits for review and their limits (and a flagged network's sign-ups) are divided by `trust.rate_factor`. Nothing suspends automatically. Addresses are kept only as HMAC hashes (`HK_SECRET_KEY`) for `trust.retention_days`; loopback addresses are ignored. Thresholds are settings in the `trust` group.
- **Personal data (5, owner's choice):** emails, phones and addresses are masked in every administration response (`services/privacy.py`); `pii.reveal` (super administrators) shows one value after a fresh code and writes `pii.revealed`.
- **Translations (5, owner's choice):** interface overrides are rows (`translation_overrides`) served by `GET /api/i18n/{locale}/overrides` and merged over the bundled dictionaries by the root layout (refreshed every 60 seconds); `npm run i18n` writes `apps/api/app/data/messages.json` (keys, placeholders, plural) so the API refuses unknown keys and changed placeholders. Content translations use the `TRANSLATABLE` registry (categories, collections, places, currencies, timezone labels, custom roles, moderation reasons) and re-index search.
- **Event lifecycle (5, owner's choice):** computed, never stored: `events.lifecycle()` and an SQL clause for filters.
- **SEO (2):** server-rendered place pages with localized titles and descriptions, canonical URL and `fa`/`en`/`x-default` hreflang on every public page (`src/lib/seo.ts`); `/sitemap.xml` (both languages with alternates, every public country and city) and `/robots.txt`.

- **Payments (6, owner's choices):** Stripe hosted Checkout (one-off and subscriptions; renewals, retries and card changes stay with Stripe, Customer Portal), through a thin `httpx` client (`services/payments/stripe.py`) with an idempotency key on every write. Our database is the price source (inline `price_data`), so no product sync. Nothing activates from the return page: only verified webhooks (`t=,v1=` HMAC-SHA256, five-minute window, constant-time compare, stored by event id and processed once) or an audited administrator grant with a fresh code. `HK_PAYMENT_BACKEND` = `none` (default) | `stripe` | `fake` (refused in production; signs Stripe-shaped events through the same handler, `/api/dev/checkout/{id}`). Money is `BigInteger` minor units with the currency's decimals; currencies whose Stripe and ISO decimals differ are refused (`currency_not_supported_by_provider`).
- **Catalogue (6, owner's choices):** explicit price rows (plan × month/year × currency, optional country); no price for the buyer's currency → not offered there. Memberships are for businesses only. At most one free plan; its limits (`services/entitlements.py` `LIMITS`) apply to businesses without a subscription; with no free plan nothing is limited (earlier behaviour). Items over a limit are hidden publicly by position, never deleted. `commercial_ready(db, key)` = a provider is configured and an enabled offer with an enabled price exists; features can't be switched on before that. Ticketing stays false (Phase 7).
- **Renewals (6, owner's choice):** a failed renewal puts the subscription in `past_due` with `grace_until` (`billing.grace_days`, 7); benefits stay during grace; then Stripe is told to cancel and the business returns to the free plan with everything kept. Upgrades are immediate (prorated by Stripe); downgrades and interval changes wait for the period end. An open dispute pauses the benefits; a won dispute resumes them, a lost one ends the subscription. Trials once per business (plan's or a discount code's).
- **Promotions (6, owner's choices):** fixed packages (placement × subject × days × price rows); pay first, then a moderator approves (`MODERATABLE["campaign"]`); rejection refunds in full (or gives the promotion days back). Placements in code (`PLACEMENTS`: home, country, city, category, search, newsletter-hook) with `max_live` per placement and target as the slot limit; a slot is held for `billing.slot_hold_minutes` while checkout is open. Plans may give promotion days per period (`promotion_credits`), booked without payment. Any number of campaigns per business within the limits. Featured and sponsored items are always labelled; impressions and clicks are counted per day in Redis and moved to `campaign_stats_daily` by the hourly job, with no personal data.
- **Tax and invoices (6, owner's choice):** manual tax rates per country (optional region), inclusive or exclusive, off by default; our own sequential invoice numbers (row-locked counter per prefix and year, `billing.invoice_prefix`, seller details from settings); refunds issue credit notes. Invoices are printable pages in the buyer's language.
- **Refunds (6, owner's choice):** `billing.refund` for super administrators and administrators, with a fresh code; full or partial; optional end of the benefit; audited.

- **Native ticketing (7, owner's choices):**
  - Stripe Connect Express with destination charges: the buyer pays the platform's account, the organizer's share is transferred to their connected account, and the commission is the `application_fee`. The organizer is the seller and Hamkhuneh the intermediary (`on_behalf_of`); receipts name the organizer as seller, "sold via Hamkhuneh".
  - Commission is a configurable rule (percent plus an optional fixed amount per paid ticket) at three scopes — organizer, country, everywhere — the most specific enabled one wins. Nothing is seeded. Ticketing counts as a paid feature: `commercial_ready("ticketing")` needs a provider with Connect, an enabled rule and the switch.
  - Who pays the service fee (the commission) is chosen per event by the organizer: added on top for the buyer, or taken from the price.
  - Refund policy per event: none, or requests until N days before the event; the organizer approves or declines (approving a money refund needs a fresh code). Free tickets cancel at once. A cancelled event refunds every paid ticket in full automatically. Administrators can refund any order with `billing.refund` and a fresh code; Phase 6's payment refund refuses ticket payments (`use_ticket_refund`).
  - Sign-in is required to get tickets; tickets can't be transferred; attendee names are optional per event.
  - Stock: the event's ticketing row is locked first, then ticket types by id, so concurrent orders can't oversell; reservations hold stock for `ticketing.hold_minutes` and expire (a payment that arrives after expiry is refunded). Orders are idempotent per (buyer, key); checkout reuses one payment per order.
  - Tickets: a QR code carrying an HMAC-signed payload (`HK_SECRET_KEY`) and a short typed code. Check-in is online only, once per ticket, with every scan (ok, duplicate, invalid, wrong event, cancelled, undone) kept in a history.
  - Payouts: one per event and currency, scheduled `ticketing.payout_delay_days` after the event ends and sent by the worker; a dispute on the event holds them. Administrators with `payouts.manage` and a fresh code can hold, release and retry. Payouts are only offered in the countries the provider supports (`CONNECT_COUNTRIES`); elsewhere the screens say "not available".
  - Attendee data is masked in the administration (`ticket_order`, `ticket` reveal targets with `pii.reveal`).

- **Community and engagement (8, owner's choices):**
  - Favorites (a private list, no notices) and follows (updates and offers) are separate, for businesses; saved events and organizer follows from Phase 4 stay as they were.
  - Groups: members propose country or city groups (`group.create`), moderators approve them in the moderation queue (`community.group_pre_approval`). Public (anyone reads, anyone joins), closed (members read; joining is a request the group's admins decide) or private (404 for everyone else; only by an emailed, single-use, 7-day invitation for one address). Owner, admins and members per group in `group_members`; only the owner makes admins and hands the group over.
  - Posts are text and links with one level of comments and pinned announcements. They publish first and are reviewed when reported (`auto_hold_reports`); new accounts (`min_account_hours`, 24 by default for posts and comments), flagged accounts and suspicious or repeated text are held; `community.post_pre_approval` turns on review-first. Reports use the Phase 5 queue and reasons; group admins can also hide, pin and close. Rate limits on groups, posts, comments, joins and invitations.
  - Consent: double opt-in everywhere (a signed, expiring link in an email; recorded with the text version, source and address), withdrawal in one press. Marketing mail (offers from followed businesses, the newsletter) is its own stream with a `List-Unsubscribe` header and RFC 8058 one-click, and is sent only when the sender's name and postal address are set (`newsletter.sender_name`, `newsletter.sender_address`; CASL, CAN-SPAM). Transactional mail never carries marketing. Mandatory categories (security, tickets) can't be switched off; push is never their only channel.
  - Notifications: every kind goes through `notify()` to in-app, email and browser push (opt-in per device; RFC 8291 encryption and RFC 8292 VAPID with our own code, `HK_VAPID_*`; without the keys the screens say "not available"). Frequency: instant, daily or weekly summary of optional notices (digests at `engagement.digest_hour` local time). Every send is idempotent through `delivery_markers`.
  - Reminders: the day before for savers (on by default) and ticket holders (always, via `ticketing.holders`), and optionally a week before; once per person, event and start time, in the city's time zone.
  - Newsletter: built per city each week from that week's events, new businesses, live offers, seasonal collections and sponsored items, plus an optional bilingual editor's note; sent on `newsletter.weekday` at `newsletter.hour` local time; an empty edition is skipped; one edition per place and week (unique key, `NULLS NOT DISTINCT`). Sponsorship is the Phase 6 `newsletter` placement sold as package days (at most three a week).
  - Recommendations and feed use only the member's own choices (places, categories, follows, favorites, saved events) and, only if they turn it on, their viewing history (kept `engagement.history_days`, 90; clearable). Each suggestion says why. With no choices the list is empty and says so.
  - Referrals: an invitation link; an optional reward of promotion days (Phase 6 credits) once the new member confirms their email, off until `referrals.reward_days` and `referrals.reward_placement` are set; same-person checks.
  - Announcements can be limited to a country or city as well as roles and languages, and are kept in an `announcements` table for the feed.

- **Analytics (9, owner's choices):**
  - First-party only: no third-party script, tracker or analytics cookie. Counting happens on the server in the existing beacons (business, offer, event, organizer, search click) and in the search route; `services/analytics.countable()` drops requests with `DNT: 1` or `Sec-GPC: 1`, bots (no browser user agent or a crawler, preview or headless one), staff (anyone holding `admin.access`, also while their sign-in code is pending), members who switched off "Include my visits in anonymous statistics" (`member_settings.analytics`, on by default) and the item's own team (business or organizer members). A view or click is counted once per visitor and item in 30 minutes, keyed in Redis by an HMAC of address and browser that changes every day (nothing stored in the database). Viewing history and delivery markers are never sources.
  - Storage is aggregate only: the daily counter tables (Phase 3–6 ones plus `search_impressions`, `search_clicks`, `offer_stats_daily`), `analytics_counters` (platform counts by day and dimension), `analytics_cohorts` (sign-up month × active month → number), `analytics_search_terms` (normalized terms with counts; terms that look like an email, a link or a long number are never kept) and the rolled-up facts `analytics_daily` / `analytics_monthly`. Busy counts go to a Redis buffer first (`analytics_flush`, every 10 minutes, rename-then-upsert so each count moves once).
  - Active = a signed-in member who used the site that day (only `users.last_active_on` is kept, updated atomically once a day); returning = active in a month and in an earlier month; retention = monthly sign-up cohorts, months 1–12. Search conversion = searches with at least one result click ÷ searches (a random search id lives 30 minutes in Redis; only the search page asks to be counted, `track=1`).
  - Days: each item's city timezone; platform totals in the `analytics.timezone` setting (UTC by default).
  - Rollup: `analytics_rollup(day_from, day_to)` deletes and recomputes `analytics_daily` for a day range from the source tables (new members, published businesses and events, reviews, offers, posts, comments, follows, favorites, saves, views and shares by city and category, revenue by feature, refunds, failed payments, payouts, subscriptions started and cancelled, MRR snapshot), so running it twice gives the same rows; hourly for the last 3 days, and an administrator can recalculate up to 400 past days (`analytics.read` + fresh code, audited `analytics.recalculated`). `analytics_purge` (nightly) folds daily rows older than `analytics.daily_retention_days` (800) into `analytics_monthly` and deletes search terms older than `analytics.search_terms_days` (90); reports read both.
  - Small counts: identity-linked metrics (marked `sensitive` in the registry) are never shown below `analytics.min_count` (5): "fewer than 5", breakdown rows merged into "Other", series weekly. An organizer's own ticket sales are not hidden in their own event view (they see their orders already, Phase 7).
  - Money: per currency in minor units; currencies are never added and never converted ("not available: no exchange-rate source is configured"). MRR = live paid subscriptions (yearly ÷ 12, rounded), trials and administrators' grants excluded.
  - Access: owners and managers see only their businesses (`business_members`), organizer teams only their organizers and events (`organizer_members`); anyone else 404. Administration reports need `analytics.read`, the finance report `analytics.financial` (administrative permissions already need the emailed sign-in code), exports `analytics.export` with a fresh code. Every export (owners' too) is rate-limited (`HK_RL_EXPORT`, 10 per 10 minutes) and audited `analytics.exported` with its filters. `administrator` has all three permissions; moderators none.
  - Reports: one JSON shape (`range`, `compare`, `granularity` day/week/month by length, `metrics`, `series`, `breakdowns`, `notes`) for every screen; comparisons with the previous period or the same period last year; at most two years. The browser builds the CSV from the same report (UTF-8 with a byte-order mark, ASCII digits, money in major units with its code, formulas made inert).
  - Charts: hand-made SVG with tokens only (current period firuzeh solid, comparison lajvard dashed, legend in words), a summary label and a data table beside every chart, mirrored time axis in right-to-left with Persian digits and Solar Hijri labels; cohort grid in one hue with the percentage written in each cell.

## Progress log

- 2026-12-01 — Phase 1 split into 1A and 1B. Phase 1A built and verified:
  - **API** (`apps/api`): registration with emailed single-use confirmation links; sign-in and sign-out; password recovery; email change confirmed from the new inbox; profile (name, language); session list and sign-out of single or all other devices; Redis rate limits and lockout after five wrong passwords; same answer for existing and unknown addresses; Argon2id; hashed session and link tokens; foreign-origin writes refused. Roles and permissions: catalogue in code, six system roles, custom roles, many roles per account, `require(...)` on every protected route, anti-escalation rules. Activity log for admin actions and security events. Bilingual email templates (Persian digits), queued through SAQ with retries. Alembic migration `0001`.
  - **Web** (`apps/web`): Hamkhuneh tokens and stylesheet, typed component ports, self-hosted fonts; `/fa` and `/en` routes with `lang`/`dir`, language negotiation (cookie, then browser, never country), language switch saved on device and account; Rooz/Shab theme switch; home placeholder with the slogan; sign-up, sign-in, confirm email, forgot and reset password, confirm new email; account profile and security (password, devices); administration overview, users (search, filters, detail, roles, suspend with confirmation), roles and permissions (custom roles in both languages), activity log (filters by kind, person, dates). Loading, empty, success and error states throughout.
  - **Verified:** 43 API tests (auth, enumeration safety, token expiry and reuse, lockout, sessions, cross-account access, RBAC escalation attempts, audit content, email language); ruff; ESLint; TypeScript; `npm run i18n` (273 messages, identical keys and placeholders); production build; 11 Playwright end-to-end tests in Persian and English against the real API, worker and Redis queue; screenshots checked in both directions, both themes and at phone width (no horizontal scroll). GitHub Actions CI green on all three jobs.

- 2026-12-01 — Phase 1B built and verified (owner approved the start; files stay on the API server's private volume; images and PDFs accepted):
  - **API:** geography (countries, optional regions, cities with address names, coordinates and timezones; enable/disable; hierarchy rules; public lists of enabled places), currencies, IANA timezones with live UTC offsets; typed platform settings (sign-ups open, upload limits, per-person space, review before publishing, report limit, notification email switch, contact email) with `GET /api/config`; feature switches with optional country limits, `require_feature()` on the server, paid features locked; media uploads (content detection, Pillow re-encoding, PDF active-content check, size, quota and rate limits, private documents, owner-only changes, admin list with uploader); moderation (statuses, transition table for owners and reviewers, reasons, history, queue, reports with duplicate and daily limits, resolve with suspension, dismiss); notifications (in-app list, unread count, mark read, preferences with mandatory account security, announcements fanned out by the worker, email log with sent/failed and attempts). Overview shows items waiting for review and open reports. Eleven new permissions in the catalogue and system roles. Alembic migration `0002`.
  - **Web:** administration screens for countries and cities (with country page, regions and cities), currencies, timezones, settings, features, files, moderation queue with history, reports, announcements with bilingual preview and the email log; account screens for notifications, notification settings and my files (upload, space used, status and reasons, descriptions in both languages); a notification bell in the header; a public page for a published file with a Report dialog. Activity log filters and labels for every new action. Everything in Persian and English (686 messages).
  - **Verified:** 89 API tests (46 new: hierarchy and visibility rules, validation, in-use protection, IANA-only timezones, settings validation and public subset, sign-ups closed, features and paid lock, `require_feature`, real JPEG/PNG/WebP with EXIF/GPS removed, disguised files, unsafe PDFs, private documents, ownership (404 for others), size and quota, every transition for owners and reviewers, reasons, history, reports, preferences, mandatory notices, announcement fan-out, email log on failure; 401/403 for guests, members and moderators); ruff; `alembic upgrade`, `alembic check` and downgrade/upgrade on an empty database; ESLint; TypeScript; `npm run i18n`; production build; 19 Playwright tests (8 new) in Persian and English against the real API, worker and Redis; uploads of 9.9 MB pass through the Next.js proxy and 12 MB is refused cleanly; screenshots in both directions and both themes; no horizontal scroll at 390px on any new screen in either language.
- 2026-12-01 — Fonts committed: the PR's first web CI run failed when Google Fonts gave `next/font` a bad response during the build. The four faces (six subset files, 300 KB, with their OFL licences) now live in `apps/web/public/fonts` and `src/design/fonts.css`, written by `scripts/fetch-fonts.mjs`; the Persian and English pages preload their first face, and font files are cached as immutable. The build no longer needs the network for fonts.

- 2026-12-01 — Phase 2 built and verified (owner approved the start; PostgreSQL search, MapLibre with a configurable style, popular cities picked by administrators, location by browser with an IP fallback only where legal):
  - **API:** searchable-content registry and `search_documents` (migration `0003`, `pg_trgm`); Persian/English normalization; `GET /api/search` (query, kind, country, region, city, dates, languages, categories, verified, distance with radius, five sorts, pages, facets, separate sponsored list) and `/api/search/suggest`, both rate-limited; home page section registry with admin order and switches, admin-picked popular cities; `GET /api/discover/home`, `/discover/map`, `/discover/sitemap`; public country and city detail, nearest city, consent-only IP location; saved place on the account (`PUT /api/me/location`); permissions `homepage.manage`, `search.manage`; settings `map.style_url`, `search.sponsored_per_page`, `discovery.ip_location`; search rebuild from the admin screen; places re-indexed on every change and on start.
  - **Web:** new home page (night hero with the search, place button and quick links; sections in the administrators' order with empty states; entry points for businesses and organizers; the slogan); search page (filters, sort, near me, map toggle, sponsored block, pagination, three kinds of empty state; everything in the address); suggestions as a keyboard-accessible combobox; place picker (country, city, "Use my location" with an explanation first, IP option when allowed); place chip in the header and discovery links (businesses and events links appear with their features); countries page, country and city pages (server-rendered, "Make this my city", listings, map, other cities, breadcrumbs); map page; sitemap and robots; administration "Home page and search"; "My city" on the account.
  - **Verified:** 122 API tests (33 new: normalization table; search in both languages, with Arabic letters, ZWNJ variants and typos; exact matches first; filters, sorts, pages, facets; disabled places, regions and countries never appear, including after toggles and renames; unavailable kinds return nothing; sponsored items must match and are capped; suggestions; rate limit; public country/city pages; nearest city; IP location needs the file and the setting and stores nothing; saved place validation and fallback; home sections without content; popular cities; reordering and hiding with audit rows; 401/403 for guests, members and moderators; reindex). ruff; `alembic upgrade`, `alembic check`, downgrade/upgrade on an empty database. ESLint, TypeScript, `npm run i18n` (883 messages), production build. 24 Playwright tests (5 new) against the real API, worker and Redis: Persian search with ZWNJ/alef and Arabic-letter variants, suggestions by keyboard, canonical and hreflang, saving and exploring cities, empty states, map-off state, sitemap; English filters, picker, disabled city; admin sections and popular cities; the account's city on a new device; "Use my location" with browser permission. Screenshots of home, search, city, places and map in Persian and English, Rooz and Shab, 1280 and 390 px, plus the admin screen: no horizontal scroll anywhere.

- 2026-12-01 — Phase 3 built and verified (owner approved the start; phone code by Twilio plus documents and manual review; businesses and reviews reviewed before publishing by default; rating from 3 reviews; RTL map plugin and setup guides for map tiles and GeoLite2):
  - **API:** categories (admin CRUD, translate, reorder, disable, delete only when unused); businesses (create, profile in both languages, locations, weekly and holiday hours, services, service areas, logo/cover/gallery from the owner's uploads, social links, languages, in person/online/hybrid, closure statuses, submit/archive/restore); unclaimed listings by administrators; claims by SMS code or documents; verification requests; administrators' claims queue, verification and owner assignment; duplicate detection and queue; managers by email invitation; ownership transfer with acceptance; reviews with moderation, history, protections and replies; reports of wrong information and of reviews; offers with dates, terms, codes and automatic expiry; statistics; search registration with open-now, language, mode, offer, verified and distance filters; sitemap entries; notifications and emails in both languages; five new permissions and the `business_owner` role filled; settings group `directory`; migration `0004`.
  - **Web:** directory front door, category pages and business pages (server-rendered, JSON-LD `LocalBusiness`, Open Graph), BusinessCard rows in search, home and place pages, business filters on the search page, review and claim panels, report dialogs, share; owner dashboard (overview with completeness ring and statistics, profile, locations and hours, photos, services and areas, reviews, offers, team and transfer, verification, plan); "List your business" with a duplicate check; my reviews; invitation and transfer pages; administration of categories, businesses, claims and duplicates; moderation queue by content type; footer attribution for GeoLite2 when on; MapLibre RTL text plugin served from `public/vendor`.
  - **Verified:** 161 API tests (39 new: categories, approval on and off, drafts and closed businesses kept out of search, search in both languages and scripts, every business filter, open now across timezones, holidays and overnight hours, 404 for another owner on every route, 401/403, unclaimed listings, media ownership, duplicates, statistics, phone claims with wrong codes, attempts and resend, documents with private files, rejection with reasons, verification, managers and invitations, transfers, administrator assignment, reviews with approval, minimum, suspicious text, manipulation rules, rate limit, history, author deletion, owner reply and no deletion, reports, feature switch, offers with dates, codes, expiry job and suspension). ruff; `alembic upgrade`, `alembic check`, downgrade/upgrade. ESLint, TypeScript, `npm run i18n` (1437 messages), production build. 28 Playwright tests (4 new) against the real API, worker and Redis: Persian category creation, listing a business, hours, review queue, search with Persian-speaking, open-now and online filters, city and category pages; English offer with a code, review, reply without deletion, share, offers and verified filters; claims by SMS code and by documents; manager invitation and transfer. Screenshots of 12 directory screens in Persian and English, Rooz and Shab, 1280 and 390 px: no horizontal scroll anywhere.

- 2026-12-02 — Phase 4 built and verified (owner approved the start; events and organizers reviewed before publishing; verification by documents plus a phone code; weekly, monthly and chosen-date recurrence; past = after the end; saving for members; follower and saver notices in the app and by email; collections by rule, administrators and organizers' tags; organizers as separate profiles with teams):
  - **API:** event categories; organizers (profile, images, linked business, submit/archive/restore, team invitations, transfer, verification with documents and a texted code, statistics, follows); events (all fields of the plan in both languages, local times in the city's zone, performers, display prices in chosen currencies, external ticket links, gallery, venue linked to a business location, drafts, submit and publish, duplicate, recurrence, reschedule/postpone/cancel/back on, collection tags, statistics, saves); public pages, related events, calendar by local day, collections, organizer pages; search, home, map, place pages and sitemap through the registry; hourly archive; notices; Phase 6/7 hooks only; four new permissions, settings group `events`, migration `0005`.
  - **Web:** Solar Hijri date picker (closes the 1A item); events front door, event page (status banner, both calendars, local time, JSON-LD `Event` with `eventStatus`), organizer page, category, collection, country and city event pages, calendar, event filters in search; organizer dashboard and event editor; saved events, following, invitations and transfers; administration of categories, collections and their events, all events and organizers, verification; DateTile, EventCard and display-only TicketTier ported from the design system. Notifications now fill in every stored value (this also fixes business names missing from Phase 3 notices).
  - **Verified:** 209 API tests (48 new: categories, approval on and off, organizer must be published, DST and skipped times, every field, currencies and decimals, reschedule/postpone/cancel/restore with in-app and Persian email notices, saving and following need sign-in, follower notice only once, duplicate, weekly/monthly nth/last/chosen-date recurrence and the cap, another organizer gets 404 on 26 routes, managers vs owners, transfer, administrators, nothing paid can be switched on, Persian/Arabic-letter search, category/price/local-day filters, calendar by local day and multi-day events, related events, home/map/sitemap, statistics, archive with the default length and postponed events, collections by rule/tags/approval/pins/exclusions/windows, verification with and without text messages, private documents). ruff; `alembic upgrade`, `alembic check`, downgrade/upgrade. ESLint, TypeScript, `npm run i18n` (1919 messages), `npm run test:unit` (Solar Hijri against Intl, 90 years), production build. 32 Playwright tests (4 new) against the real API, worker and Redis: Persian organizer and event with the Solar Hijri picker, moderation, the event page in the city's time from a Tokyo browser, search filters, calendar, collection and city pages; English saving, following, notices, cancel/back on/reschedule, recurrence, duplicate, ticket link statistics; team invitation and verification with a texted code; 13 new screens in Persian and English, Rooz and Shab, 1280 and 390 px with no horizontal scroll (screenshots checked by eye; fixes made for the hero title colour, the date picker on phones and its month name, the venue block, the ticket button and the timezone note's direction).

- 2026-12-02 — Phase 5 built and verified (owner approved the start; emailed codes for administrators with step-up; content and interface translations; reasons and requirements per content type; appeals by owners within 30 days decided by any reviewer; signals that flag, hold and rate-limit; masked personal data with a reveal permission; computed event lifecycle):
  - **API:** migration `0006`; two-step administrator sign-in and step-up; configurable reasons (CRUD, public choices and labels) and rules per content type with auto-hold after reports; appeals for content, claims, verifications and suspended accounts; abuse signals with flags, holds, stricter limits, unflagging and a daily purge; masking everywhere in the administration and a logged reveal; interface overrides and the content translation hub; computed event lifecycle with an administration filter; overview counts for every queue; an administration reviews list and a suspensions view; claim and verification rejections use the configurable reasons; five new permissions given to moderator and administrator.
  - **Web:** sign-in code page, step-up dialog, account appeal page for suspended accounts; administration navigation in groups (with a menu on phones); new screens: overview with every queue, appeals, suspicious activity, moderation rules and reasons, translations (interface and content), suspensions, reviews, organizers; events list with separate moderation, date and lifecycle filters; masked values with a Reveal button; "Appeal this decision" on businesses, organizers, events, offers, replies, reviews, files, claims and verifications, and "My appeals"; reason pickers load the reasons for each type and action; "Happening now" on event pages; administrators' text overrides reach every page.
  - **Verified:** 231 API tests (22 new: codes, expiry, attempts, member routes unaffected, step-up, masking and reveal, roles' new permissions, custom reasons per type and action with fallback, rules, auto-hold, minimum account age, appeals for files, claims and accounts with windows, duplicates, ownership 404 and decider permissions, signals for bursts (public addresses only), repeated text, failed codes, unflagging, overrides with placeholder and plural checks and ETag, content hub with re-indexing, lifecycle at its boundaries, overview, reviews and suspensions lists, 401/403 on new routes). ruff; `alembic upgrade`, `alembic check`, downgrade/upgrade. ESLint, TypeScript, `npm run i18n` (2280 messages), `npm run test:unit` (Solar Hijri, override lookup), production build. 37 Playwright tests (5 new) against the real API, worker and Redis: Persian code page with a wrong code; a custom reason in a rejection, a Persian appeal and its approval; an interface text changed, seen by visitors, placeholders protected and reset; a category's Persian description from the content hub; failed codes raising a signal and lifting the flag; 10 new screens in Persian and English, Rooz and Shab, 1280 and 390 px with no horizontal scroll (screenshots checked by eye; the overview's linked cards overlapped and were fixed).

- 2026-12-03 — Phase 6 built and verified (owner approved the start; Stripe hosted, manual tax and own invoices, explicit price rows, businesses only, refunds for administrators, fixed ad packages paid first then reviewed, several promotions with plan credits, benefits kept during grace, newsletter as a hook for Phase 8):
  - **API:** migration `0007` (plans, prices, subscriptions, customers, placements, packages, campaigns and daily statistics, promotion credits, discount codes and redemptions, tax rates, payments, refunds, disputes, invoices and counters, webhook events, reconciliation issues); provider layer (Stripe over `httpx`, stand-in provider); webhook handler for 12 Stripe event types; memberships (offers, quote, checkout, change, cancel and resume, portal, grace and expiry, renewal notices, trials); promotions (offers with targets, availability, slot holds, checkout, credits, review, live sources for the home page, search and place listings, statistics, click beacon); discounts (percent or fixed, durations, eligibility, limits, dates, trial days); tax and invoices; refunds and credit notes; disputes; nightly reconciliation; administration routes for all of it with four new permissions (`billing.read`, `billing.configure`, `billing.grant`, `billing.refund`; campaigns are reviewed in the moderation queue); new settings group `billing`; notification kinds for payments, renewals, grace, refunds, disputes and campaigns; trust signals for repeated failures and disputes; hourly and daily jobs. Nothing is seeded or switched on.
  - **Web:** business Plan tab (plans, prices in the buyer's currency, interval switch, discount code, checkout dialog, current subscription with grace and pause banners, change, cancel, resume, payments) and new Promotion tab (packages, where it shows, free start days, checkout or plan days, campaigns with their state and statistics); organizer and event promotion tabs; `/account/billing` (all payments), printable invoice pages and the return page that waits for the confirmation; administration group "Commerce" (overview, plans and prices, placements and packages, discounts, tax, subscriptions with grant/extend/end, payments with refunds, disputes and reconciliation, campaigns, invoices); Featured/Sponsored labels; ~455 new labels in both languages.
  - **Verified:** 259 API tests (28 new: nothing offered until configured, permissions and fresh codes, activation only from the provider, 404 for other owners, failed checkout and renewal grace then free plan keeping everything, renewals, cancel/resume/upgrade/downgrade, trials once, audited grants, refunds with credit notes, renewal notices, signatures and replays, duplicate checkouts refunded, disputes, discounts with eligibility, limits, expiry and trials, tax inclusive and exclusive, invoice numbers, reconciliation, placements and slot limits and holds (an ended campaign frees its slot at once), rejection refunds, plan promotion days, event promotions, country/city/category/search listings); ruff; ESLint; TypeScript; i18n check; unit tests; production build; Playwright `billing.spec.ts` in Persian (administrator creates a plan and price through the screens, owner subscribes through the stand-in checkout, invoice) and English (placement and package, purchase, review, featured on the home page with the label, statistics, failed payment, refund with credit note); screenshots of every commerce screen in both languages, both themes, at 1280 and 390 pixels with no horizontal scroll, checked by eye.

- 2026-12-03 — Phase 7 built and verified (owner approved the start and chose: Connect Express with destination charges, fee payer and refund policy per event, automatic full refund on cancellation, organizer as seller, sign-in required, signed QR plus typed code with online check-in, payouts N days after the event, optional names, no transfers):
  - **API:** migration `0008` (event ticketing settings, ticket types, discount codes and redemptions, orders, order items, tickets, check-in scans, refund requests, commission rules, payout accounts, payouts); `services/ticketing.py` (quote with discount, fee and tax; reserve with row locks; checkout through the Phase 6 payment path with `application_fee` and destination; confirmation, receipts and credit notes; hold expiry; refunds, requests and automatic refunds on cancellation; check-in with signed QR; payout accounts, scheduling, sending, webhooks and disputes; statements); routes for buyers, organizers (owner or manager; money actions owner-only with a fresh code) and administrators; Connect webhook endpoint with its own secret; three permissions (`ticketing.read`, `ticketing.configure`, `payouts.manage`), five settings, eleven notification kinds with emails.
  - **Web:** ticket box on the event page (steppers, names, discount code, full breakdown before paying); My tickets, order page with QR codes, printable ticket, refund or cancel request; organizer event tabs Ticket sales (settings, types, codes, dashboard with capacity), Attendees (requests, search, CSV, refunds) and Check-in (camera with BarcodeDetector or jsQR, typed code, history with undo); organizer Payouts tab (account onboarding, payouts, statement with CSV); administration Ticket sales (readiness, commission rules, masked orders with refunds, payouts, payout accounts).
  - **Verified:** 285 API tests (26 new: readiness and step-up, price math, free tickets and QR check-in including duplicates, forged codes and undo, paid breakdown, receipt, commission and destination, idempotency under concurrency and duplicate webhooks, no overselling with parallel buyers, holds and late payments, limits, dates and discounts, 401/403/404 cases, refund windows, partial and administrator refunds, cancellation and reschedule notices, masking and reveal, payout accounts by country, Connect signatures, payouts, statements, holds and disputes); web lint, typecheck, i18n (the check now also reads `t(cond ? "a" : "b")`), unit tests and build; Playwright in Persian and English with the stand-in provider (payout onboarding with step-up, selling setup, purchase, QR codes, typed check-in with duplicate refusal, refund request and approval, organizer refund, masked administrator orders); screenshots of the new screens at 390px in both directions and both themes, checked by eye.
  - **Also fixed along the way:** on phones the account and administration layouts stretched the menu row on short pages (a large empty gap); the end-to-end helper now reads sign-in codes from Persian mail (Persian digits); the old "native ticketing soon" panels now link to the new tabs; the screen-fit test names the element that sticks out when a page scrolls sideways.

- 2026-12-04 — Phase 8 built and verified (owner approved the start and chose: members propose groups and moderators approve; public, closed and private groups; posts publish first and are reviewed when reported, with new and flagged accounts held and a review-first switch; text and links with one level of comments and pinned announcements; double opt-in everywhere; a per-city newsletter with an optional bilingual note, sponsorship sold as package days; reminders the day before plus an optional week before; an invitation link with an optional promotion-day reward, off until configured; favorites separate from follows; viewing history off until turned on, kept 90 days; opt-in browser push built now, keys added later):
  - **API:** migration `0009` (business favorites and follows, member settings, consent records, push subscriptions, viewing history, delivery markers, digest items, newsletter notes and editions, referral codes and referrals, announcements, community groups, members, invitations, posts, comments); `services/engagement.py` (feed, recommendations with reasons, reminders, city notices, digests, follower notices, referrals, history), `services/consent.py` (double opt-in with signed tokens, records, unsubscribe tokens), `services/push.py` (RFC 8291 encryption and RFC 8292 VAPID with a test transport), `services/newsletter.py`, `services/community.py`; routers `engagement`, `community` (members, group admins, administrators) and `admin_newsletter`; marketing stream with `List-Unsubscribe` and one-click; new notification kinds, settings, permissions (`group.create`, `community.manage`, `newsletter.manage`, `referrals.read`), moderation adapters for groups, posts and comments with default trust rules; the Phase 6 `newsletter` placement is now available; announcements can target a country or city; sign-up takes a referral code; development-only `POST /api/dev/jobs/{name}`.
  - **Web:** favorite and follow on business pages; viewing beacon (signed-in members only); account pages For you, Favorites, Following (businesses added), My groups and Invite friends; notification settings rebuilt (channels with push, this device's push, frequency, reminders, language, places, interests, consent with records, history); groups (list with search and place, propose, group page with join, request, leave and posting, post page with comments, edits, reports and group-admin actions, manage page with requests, roles, bans, invitations, settings and hand-over, invitation page); unsubscribe and consent-confirmation pages; administration Community groups (list and detail with masked emails), Newsletter (status and why not, editor's notes, preview, editions), Referrals, announcement place targeting and sent list; header link to groups when the feature is on; service worker for push; about 520 new labels in both languages.
  - **Verified:** 313 API tests (28 new: favorites and follows, follower offers only with consent and on the marketing stream, operating-status notices, double opt-in and withdrawal, unsubscribe page and one-click, mandatory categories, settings, reminders once and rescheduled and in Persian, ticket-holder reminders, daily digests, newsletter skipped when empty and sent once, administrator 403s, push round trip and endpoint allowlist, history, referrals with and without a reward, markers; groups with feature and permission checks, approval and rejection with reasons, private 404 and closed members-only, joins, invitations, bans and transfer with audit, posts, comments, announcements and hiding, reports and visibility, new-account and repeated-text holds, rate limits, anonymous access; recommendations with reasons, the feed by place, city notices once at the city's hour); ruff; `alembic upgrade`, downgrade, `alembic check`; ESLint, TypeScript, `npm run i18n` (3761 messages), unit tests, production build; Playwright in Persian and English (double opt-in through the email link, preferences, favorite and follow, an offer email and its unsubscribe link, a day-before reminder in Persian, proposing and approving a group, joining, posting, commenting, reporting and hiding, private group 404) plus the new screens in both directions and both themes at 1280 and 390 px with no horizontal scroll (screenshots checked by eye).

- 2026-12-04 — Phase 9 built and verified (owner approved the start and chose: active = signed-in accounts that used the site that day, returning = active in a month and an earlier month, staff not counted; monthly sign-up cohorts for months 1–12; search conversion = searches with at least one result click; `analytics.min_count` 5; daily rows kept `analytics.daily_retention_days` 800 then folded into monthly totals; platform day in `analytics.timezone` (default UTC), city figures in each city's zone; Do Not Track, Global Privacy Control or the member's opt-out count nothing; the `administrator` role gets `analytics.read`, `analytics.financial` and `analytics.export`):
  - **API:** migration `0010` (`users.last_active_on`, `member_settings.analytics`, search columns on the business and event daily counters, `offer_stats_daily`, `analytics_counters`, `analytics_cohorts`, `analytics_daily`, `analytics_monthly`, `analytics_search_terms`); `services/analytics.py` (`countable()` refuses DNT, GPC, bots, staff, the item's own team and opted-out members; 30-minute de-duplication in Redis with a daily salt, nothing personal stored; Redis buffer flushed by the `analytics_flush` job; activity once a day per account, returning months and cohorts); `services/analytics_metrics.py` (metric registry, sensitive metrics suppressed below the minimum and small rows merged into "Other"); `services/analytics_reports.py` (owner, organizer, event and administrator reports with ranges, previous-period and last-year comparisons, country and city filters, per-currency money, no conversion); jobs `analytics_rollup` (delete-then-insert per day, idempotent, recalculation of a past range), `analytics_flush`, `analytics_purge`; routes for owners and organizers (404 for others), administrator reports behind the three new permissions (finance needs MFA, export a fresh code, every export audited and rate-limited by `HK_RL_EXPORT`); search counts only when the search page asks (`track=1`) and result clicks convert once per search id; offer views and code reveals.
  - **Web:** `charts.tsx` (time chart with a dashed comparison line, legend in words, crosshair tooltip on hover and tap, mirrored in right-to-left, Solar Hijri dates and Persian digits, a data table beside every chart; bar lists; cohort table), `analytics.tsx` (presets, date range, comparison, country and city, CSV export with localized headers, BOM and a formula guard, metric cards with "How it's calculated", direction with a word, "fewer than N"); business dashboard and organizer Analytics tabs, the event editor's Stats tab rebuilt; administration group Analytics (overview with recalculation, members and retention, content, places, search, finance, any business, organizer or event); the "Include my visits in anonymous statistics" switch in notification settings; offers reveal their code on a button; the search page reports result clicks.
  - **Verified:** 326 API tests (13 new in `test_analytics.py`: not counted with DNT, GPC, bots, staff, own team or opt-out; city days; de-duplication; search conversion once per id and terms below the minimum hidden; activity, returning and cohorts; rollup twice gives identical rows and recalculation follows a source change; suppression; currencies apart; finance by feature, refunds, failed payments, payouts, cancellations; purge into monthly totals; 401/403/404, MFA and fresh-code cases; exports audited; places filtered by city); web lint, typecheck, i18n (4049 messages), unit tests (15, CSV builder and chart scales) and build; Playwright 52 tests in both languages including `analytics.spec.ts` (owner, organizer, administrator with dates, city, comparison and CSV, member 403/404) and the analytics screens at 390 and 1280 px, light and dark, with no sideways scroll (contact sheets checked by eye).
  - **Also fixed along the way:** a report could be fetched before the filters in the address were read, and a late answer could replace a newer one (`useData` now keeps only the latest answer); the Playwright user agent is a normal desktop one, since "HeadlessChrome" is (rightly) not counted.

## Known issues and technical debt

- 2026-12-04 — `opentelemetry-api` is pinned below 1.46 in `apps/api/pyproject.toml`: 1.46.0 changed `get_logger()` and fastapi 0.165.1's telemetry middleware fails on every request with it. Lift the pin once a fastapi release follows.

- **Not verified here:** `docker compose up` and the Docker images (no Docker daemon in the build container), and delivery to a real SMTP server (the memory backend and the worker queue were tested). CI on GitHub Actions is green (API, web and Persian/English end-to-end jobs). The Phase 1A box "Repository skeleton, local stack, CI" stays open only until `docker compose up` has been run once.
- The Persian copy was written during development in the informal Hamkhuneh voice; have a native editor review it before launch.
- The header shows "My account" whenever a session cookie exists, even an expired one; the account page then sends the visitor to sign-in.
- The home page is a placeholder (what Hamkhuneh is, the slogan, the way in) until Phase 2.
- Business owner and Event organizer roles have no permissions yet; Phases 3 and 4 add them (and resource-level membership tables).
- Files are kept on the API server's volume (`HK_MEDIA_ROOT`): back it up with the database. Running more than one API server, or a CDN, needs the S3-compatible storage backend (not built yet).
- PDF checks are pattern-based (active-content keywords, hex-escaped names); content hidden in compressed object streams isn't inspected, and there is no virus scanner. PDFs are therefore always private downloads with a sandboxing CSP.
- Only in-app and email notification channels exist; push comes with the mobile app. Notification frequency (digests) and marketing consent are Phase 8 and 11.
- Announcements are sent to every matching account at once; there is no scheduling or cancelling yet.
- Moderation and report reasons are configurable since Phase 5; the built-in list in code remains the fallback.
- The bell polls the unread count every minute; there is no live push.
- Countries have one default currency; several currencies per country and per-country commercial settings belong to Phase 10.
- `docker compose up` (with the new media volume) is still unverified here (no Docker daemon).
- Administrator two-factor is an emailed code (owner's choice): only as strong as the administrator's mailbox. Authenticator apps or passkeys can be added behind the same `mfa_at` session flag.
- Account deletion and personal data export are Phase 11.
- **Map tiles (2):** no tile provider is chosen, so `map.style_url` is empty and maps show "not available yet". Choose a provider (MapTiler, Stadia, Protomaps/self-hosted, …), set the style URL and check Persian labels: Persian place names on vector tiles may need MapLibre's RTL text plugin (`setRTLTextPlugin`, not added yet). The map with real tiles is unverified.
- **IP location (2):** off by default. Before switching on `discovery.ip_location`: get a GeoLite2 (or other) database and accept its licence (MaxMind requires an account, attribution and updates within 30 days), set `HK_GEOIP_DB`, keep the file updated, and confirm the legal basis (an IP address is personal data under GDPR; it is used only on the visitor's request and not stored) and mention it in the privacy policy (Phase 11).
- Search runs in PostgreSQL with `pg_trgm` (a trusted extension; the database owner can create it). Distances use the haversine formula in SQL, without PostGIS; fine for city-sized result sets, revisit with many thousands of items per query.
- "Rebuild search index" runs as a background job since Phase 3.
- Search pages are client-rendered (results aren't in the server HTML); the place pages, which carry the SEO, are server-rendered.
- The home page shows content sections even while their features are off (as "Coming soon"); administrators can hide them.
- The header shows the place with a server call per page view (uncached so disabled places disappear at once).
- **Directory (3):**
  - Only a business's primary location is in search and on the map; other locations are listed on its page. Indexing each location separately is left for later.
  - The business page is rendered for visitors; owners preview a draft from their dashboard's data, not on the public page (which answers "not found" until it is published).
  - Phone claims need Twilio credentials and sender registration in some countries; untested against the real provider here (the memory backend was used).
  - Twilio and GeoLite2 downloads were not exercised against the real services from this container.
  - "Open now" ignores daylight-saving edge cases inside an interval that crosses the change (rare).
  - Duplicate detection is heuristic (similar name in the same city, phone, website); confirming archives one listing but doesn't merge reviews or owners.
  - Business statistics are simple daily counters (views, calls, website, directions, shares); richer analytics are Phase 9.
  - Reviewer and owner moderation actions are in the activity log, but the reasons for review rejections are the shared fixed list (configurable reasons: Phase 5).
  - The Persian copy of the directory needs a native editor's review, like the rest.

- **Events (4):**
  - Public event and organizer pages are rendered on the server without the visitor's session, so a draft is previewed from the dashboard, not on its public page (as for businesses).
  - The calendar and search show upcoming events only; past events are on organizer pages and their own pages.
  - Times are typed with the browser's own time field (digits follow the browser); dates use the new Solar Hijri picker.
  - Recurring dates are created at once (at most `events.recurrence_max`), not generated forever; "apply to the series" changes details, not dates.
  - Follower and saver notices go to everyone in one background job in batches of 500; there is no digest (Phase 8).
  - The phone step of organizer verification needs Twilio (like Phase 3 claims); without it, verification is by documents only.
  - Prices are shown as organizers entered them, in their chosen currency; nothing converts or checks them.
  - Venue maps use the shared map setting; without a tile provider events are listed and linked to OpenStreetMap search for directions.
  - Event statistics are simple daily counters; richer analytics are Phase 9.
  - The Persian copy of the events screens needs a native editor's review, like the rest.

- **Administration and trust (5):**
  - The step-up dialog is tested by the API tests (aged sessions); the end-to-end tests can't age a session, so the dialog itself was only checked by hand.
  - Interface overrides reach pages within a minute (Next.js data cache); the bundled dictionaries are still shipped to browsers, with the overrides on top.
  - Network signals use the client address the trusted proxies report; set `HK_TRUSTED_PROXIES` correctly or every visitor looks like the proxy. Loopback addresses are never counted.
  - Signals never suspend; holds and stricter limits stay until someone lifts the flag. Thresholds are first guesses: tune the `trust.*` settings with real traffic.
  - Masking covers the administration's lists and details; data exports and account deletion (Phase 11) must apply the same rule.
  - Appeals for an event whose date has passed restore its publishing status only; dates aren't changed.
  - The Persian copy of the Phase 5 screens needs a native editor's review, like the rest.

- **Commerce (6):**
  - Real Stripe was not exercised from this container: every test uses the stand-in provider, which sends Stripe-shaped, signed events through the same code. Before going live, run a purchase, a renewal, a failed card, a refund and a dispute with Stripe test-mode keys on a staging server (README, "Payments (Stripe)").
  - ~~The newsletter placement is a hook only~~: done in Phase 8 (sold as package days, shown in each city's edition).
  - Tax rates are manual; there is no automatic tax calculation or tax-registration check. Have an accountant confirm the invoice contents for each country before charging.
  - The region of a tax rate can only be chosen when it is created.
  - In the promotion dialog, "Next" does nothing until the free start days have loaded (a second or so).
  - Currencies whose decimals differ between Stripe and ISO 4217 are refused rather than converted.
  - Campaign statistics are daily counters; richer analytics are Phase 9.
  - The Persian copy of the commerce screens needs a native editor's review, like the rest.

- **Ticketing (7):**
  - Real Stripe Connect was not exercised from this container: every test uses the stand-in provider. Before going live, run onboarding, a paid order, a refund, a dispute and a payout with Stripe test-mode keys on a staging server (README, "Ticket sales (Stripe Connect)").
  - Free tickets also need ticketing to be "ready" (provider with Connect, a commission rule and the switch), because ticketing is registered as a paid feature. A free-only mode would need its own switch.
  - With destination charges the platform's account pays Stripe's processing fees; set the commission with that in mind.
  - Fees, tax and the seller/intermediary wording on receipts need an accountant's and a lawyer's review per country before charging.
  - Check-in needs a connection (no offline list); the camera scanner uses BarcodeDetector where the browser has it and jsQR otherwise.
  - The Persian copy of the ticketing screens needs a native editor's review, like the rest.
  - `npm audit` reports advisories in `next` and `postcss` that were there before this phase; upgrade them in a separate change.

- **Community and engagement (8):**
  - Browser push was tested with a stand-in transport and our own RFC 8291 encryption round trip; it has not been sent to a real browser's push service from this container. After setting the VAPID keys, turn it on in a real browser and use "Send a test".
  - The newsletter, offers by email and referral rewards are off until configured (sender name and postal address, the switch, the reward days and placement). Have a lawyer confirm the consent texts and the sender details for each country (CASL, GDPR, CAN-SPAM).
  - Recommendations are rule-based (places, categories, follows, saved items, optional history) rather than learned; good enough to start, revisit with Phase 9 data.
  - Groups have no images or attachments by design; links are shown as text, not previews.
  - The group-admin "hide" buttons for a post and a comment share a label; screen readers get them in context only.
  - The Persian copy of the new screens needs a native editor's review, like the rest.

- **Phase 9 (analytics):**
  - Counting changed on the existing beacons: a view or click is now counted once per visitor and item in 30 minutes, and bots, staff, the item's own team, Do Not Track and Global Privacy Control are dropped, so new numbers are lower than the Phase 3–8 counters for the same traffic. Rows written before this phase used UTC days, not the city's.
  - Platform totals built from the per-item counter tables add each item's own local days (a Tokyo event's Monday and a Toronto business's Monday are the same "Monday"). Active members and searches are platform-wide only (searches can be filtered by city, not by country); the screens say so.
  - MRR rows per city use the platform's day. Attendance and refunded tickets are an event's whole life, not the chosen range.
  - New followers and favorites are counted from the rows that exist now; an unfollow removes a past day's count when recalculated.
  - The chart colours come from the fixed design tokens: the palette check passes colour-vision and contrast in both themes but not the lightness and chroma bands, so every series also has a dash pattern, a legend in words and its table.
  - The CSV is built in the browser from the audited export response; very large item lists (an organizer with hundreds of events) make a long file and a slow page.
  - The Persian copy of the analytics screens and metric definitions needs a native editor's review, like the rest.

## Notes for Phase 10

- Analytics already splits by country and city (city timezone days, place filters, revenue by city per currency). New geographic levels (regions in reports, per-country launch dates) should add a `dim` or a column to `analytics_daily` through `analytics_rollup`, then recalculate the past range from the administration.
- A total across currencies needs an exchange-rate source chosen by the owner (provider, update rhythm, which rate a past day uses); until then the screens keep saying "not available" and nothing converts.
- `analytics.timezone` is the platform's day; if Phase 10 adds per-country reporting days, reuse the city-zone pattern in `services/analytics_rollup.py`.
- Analytics labels (metric names and their "how it's calculated" lines) live in `en.json`/`fa.json` like every label; any new language must add them, and `npm run i18n` lists the missing ones.

## Notes for Phase 9 (kept for reference)

- Engagement data available for analytics: follows and favorites per business, saved events, campaign and newsletter impressions, newsletter editions with recipients, referrals, group membership and posts. Analytics must stay aggregate and must not expose who follows, saved, joined or opened what; viewing history is personal and may only feed the member's own suggestions.
- Delivery markers (`delivery_markers`) record what was sent to whom for idempotency; they are purged after 400 days and are not an analytics source.

## Notes for Phase 8 (kept for reference)

- **Obligation from Phase 6:** complete the `newsletter` placement (it exists in `PLACEMENTS` with `available=False`; the admin screen shows it as unavailable) when the newsletter is built, and make it sellable.
- Ticketing notifications are in the mandatory `tickets` category; Phase 8 preferences must keep ticket, refund and event-change notices on.
- Event reminders for ticket holders can use `ticketing.holders(db, event_id)`.
- Group or community features that show attendance must not reveal attendee lists; they are private to the organizer (and masked for administrators).

## Notes for Phase 7 (kept for reference)

- Ticketing stays off: `commercial_ready(db, "ticketing")` and `events.ticketing_state()` answer "not available" until Phase 7 implements them; the display-only `TicketTier` remains.
- Reuse the Phase 6 money path for ticket sales: `Payment` (add a `ticket` kind), the provider layer (`services/payments/`, hosted Checkout, idempotency keys), the webhook handler and its `webhook_events` table, invoices and credit notes, refunds with `billing.refund` and a fresh code, disputes and reconciliation. Organizer payouts (Stripe Connect or similar) and commissions are new and must stay unset until the owner configures them.
- Prices are explicit rows in minor units with the currency's decimals (`lib/money.ts`, `services/billing.py`); keep that rule for ticket tiers.
- **Phase 8 obligation:** complete the `newsletter` placement (it exists in `PLACEMENTS` with `available=False`; the admin screen shows it as unavailable).

## Notes for Phase 6 (kept for reference)

- Commercial features stay locked: `commercial_ready()` still answers no; `FEATURED_SOURCES`, `SPONSORED_SOURCES`, `promotion_state()`, `ticketing_state()` and the dashboards' "not available yet" cards are the hooks.
- New paid features need permissions in the catalogue (they are administrative, so they get the sign-in code automatically) and, for refunds or payouts, `require_fresh()`.
- Invoices and payment data must go through `services/privacy.py` masking in the administration and get their own `pii.reveal` targets.
- Moderation reasons can be defined per content type for adverts and promotions once those types join `MODERATABLE`; appeals work for any registered type.
- Add `audit.action.*` labels and `trust` signals (e.g. payment failures) through the same registries.

## Notes for Phase 5 (kept for reference)

- The moderation queue already holds `event` and `organizer` (with reports and history); Phase 5's configurable reasons and requirements should cover them, and the organizer verification queue (`/admin/events/verification`) alongside business claims.
- Content statuses: events have three independent states — moderation (`status`), date (`schedule_status`) and `phase`; keep them separate in any new admin views.
- Phase 6 hooks: `events.promotion`, `promotion_state()`, `FEATURED_SOURCES` (no `event` source, so "Featured events" stays unavailable), the dashboard's Promotion tab. Phase 7: `events.native_ticketing`, `ticketing_state()`, the display-only `TicketTier` (the design's stepper and `Ticket` stub belong there).
- `notifications.AfterCommit` starts background jobs after a commit; reuse it for any fan-out.

## Notes for Phase 4 (kept for reference)

- Register `event` and `organizer` in `SEARCHABLE` (feature "events") and in `MODERATABLE` the way `app/services/directory.py` and `app/services/reviews.py` do it: loaders return None unless published and in a public place; adapters with `on_change` re-index. The search page already hides business filters unless `kind=business`; add event filters the same way.
- Organizer teams follow `business_members`: a membership table checked by a helper like `directory.managed()` (404 for everyone else), invitations and transfers as hashed tokens. Give the `event_organizer` role the dashboard permission and add it automatically like `directory.sync_role()`.
- Reuse the dashboard frame (`components/owner.tsx`: tabs as `/[id]/[[...tab]]`), `MediaPicker`, `ReportDialog`, the hours helpers (`lib/hours.ts`) for event times in the city's timezone, and the Persian date picker still owed by Phase 1A.
- Venues can link to businesses (a business location) where it helps.
- Phase 6 hooks: `directory.membership()` (plan, `paid_available`), `businesses.plan`, `FEATURED_SOURCES` / `SPONSORED_SOURCES` (empty), and the dashboard's "Plan" tab with "not available yet" cards for paid plans, promotion and invoices.

## Notes for Phase 3 (kept for reference)

- Register `business` and `category` in `SEARCHABLE` (`apps/api/app/services/search.py`) with `feature="directory"`: the loader must return None unless the business is `published` and its city is public; put names in both languages, the description and keywords in `text`, `languages`, `category_keys`, `verified`, coordinates, and display fields (image id, rating) in `data`. Call `search.index(db, "business", id)` in every route and moderation transition that changes a business, in the same transaction.
- The home sections "Categories", "Featured businesses" and "Recently added businesses", the country/city listings, map pins, suggestions and filters then work without further changes. "Featured" needs a source in `FEATURED_SOURCES` (`services/homepage.py`); paid placements are Phase 6.
- The "List your business" entry point links to sign-up or the account; point it at the new business form.
- Add search filters for business-specific facts (open now, online, services) through `Filters` and the search page.
- `search.kind.business`, `search.kind.category` labels already exist in both languages.

## Notes for Phase 2 (kept for reference)

- New permissions, audit actions, settings, features, notification kinds and moderation reasons all need labels in both dictionaries; `npm run i18n` reads the Python registries and fails on a missing one.
- Discovery must use only enabled places: the public `/api/geo/...` routes already apply the "enabled with enabled parents" rule; reuse it (or its query) rather than reading the tables directly.
- Gate new public modules with `require_feature("directory")` / `require_feature("events")` on the server and hide their navigation using `GET /api/config`; the switches exist and are off by default.
- Content that needs review should use `ModeratedMixin` and register an `Adapter` in `MODERATABLE`; the queue, history, reports and owner notifications then work for it. Only `published` items may appear in public lists.
- Images for businesses and events are `media` rows: link them by id, show only published public ones, and use `alt_fa` / `alt_en`.
- Show times in the city's timezone (each city has one) and dates with the existing formatters (Solar Hijri plus Gregorian in Persian).
- Notify through `notify()` + `send_outgoing()` after the commit; add a kind to `KINDS` (and an email template if it emails).

## External dependencies and requirements

- PostgreSQL 16, Redis 7, an SMTP server for email (Mailpit in development).
- Fonts (Lalezar, Vazirmatn, Inter, Bricolage Grotesque; SIL Open Font License) are committed in `apps/web/public/fonts` and served by the app itself. Neither visitors' browsers nor the build call Google. To refresh them, run `node scripts/fetch-fonts.mjs` (needs fonts.googleapis.com, fonts.gstatic.com and raw.githubusercontent.com), then update the two preload paths in `src/app/[locale]/layout.tsx` if the file versions changed.
- Python 3.12+ and Node.js 22.
