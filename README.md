# Hamkhuneh (هم‌خونه)

The global community and discovery platform for Iranians living outside Iran: Iranian businesses, Persian-speaking professionals, concerts, celebrations and cultural events, by country and city. Fully bilingual: Persian (right to left) and English (left to right).

The product plan, phase by phase, with what is done and what is next, is [`PLAN.md`](PLAN.md).

| Phase | Scope | State |
|---|---|---|
| 1A | Accounts, email confirmation, password recovery, sessions, roles and permissions, bilingual interface and email, activity log, basic administration | Done |
| 1B | Countries, regions and cities; currencies; timezones; media; platform settings; feature switches; moderation and notification infrastructure | Done |
| 2 | Public home page, Persian/English search, country and city pages, saved city, location detection, map, sitemap | Done (the map needs a tile provider) |
| 3 | Business directory: categories, business pages, owner dashboard, claims and verification, managers and transfers, reviews, offers | Done (paid memberships, promotion and invoices are Phase 6) |
| 4 | Events: categories, organizers and teams, event pages in the city's time, Solar Hijri date picker, calendar, collections, recurrence, reschedule/postpone/cancel, saves, follows, verification | Done (featured promotion is Phase 6, native ticketing Phase 7) |

## Layout

```
apps/api   FastAPI · SQLAlchemy 2 (async) · Alembic · PostgreSQL · Redis (rate limits, SAQ job queue)
apps/web   Next.js 15 (App Router) · TypeScript · React 19 · the Hamkhuneh design system
PLAN.md    the product plan and the implementation record
```

## Run it

With Docker:

```bash
docker compose up --build
```

The app is at http://localhost:3000, and every email it sends is at http://localhost:8025 (Mailpit). The first super administrator is `admin@example.com` / `Admin-pass-123` (development only; set `HK_ADMIN_EMAIL` and `HK_ADMIN_PASSWORD`).

Without Docker (Postgres 16 and Redis 7 running locally):

```bash
cd apps/api && uv venv .venv && uv pip install --python .venv/bin/python -e . pytest pytest-asyncio fakeredis ruff
```

```bash
cd apps/api && .venv/bin/alembic upgrade head && HK_ADMIN_EMAIL=admin@example.com HK_ADMIN_PASSWORD=Admin-pass-123 .venv/bin/python -m app.seed
```

```bash
cd apps/api && .venv/bin/uvicorn app.main:app --port 8000
```

```bash
cd apps/api && .venv/bin/python -m app.worker
```

```bash
cd apps/web && npm install && npm run dev
```

Without an SMTP server, start the API and the worker with `HK_EMAIL_BACKEND=memory`; in development, `GET /api/dev/outbox?to=<address>` shows the mail that would have been sent.

## Tests

```bash
cd apps/api && .venv/bin/ruff check app tests && .venv/bin/pytest -q
```

```bash
cd apps/web && npm run lint && npm run typecheck && npm run i18n && npm run test:unit && npm run build
```

End to end (Playwright, Persian and English): start the API and worker with `HK_ENV=dev HK_EMAIL_BACKEND=memory HK_PAYMENT_BACKEND=fake HK_RL_REGISTER=50/600 HK_RL_EMAIL=30/600 HK_RL_LOGIN=100/60 HK_RL_MFA=500/900` (and the other `HK_RL_*` values of the CI `e2e` job), seed the administrator above, start the web app (`npm run build && npm start`), then:

```bash
cd apps/web && npm run test:e2e
```

## Configuration

Everything is configured by environment variables with the `HK_` prefix (`apps/api/app/core/config.py`). `HK_ENV` is `dev`, `test` or `prod`; production refuses insecure cookies, the memory or console email backends and the inline job queue. Production must set at least:

| Variable | What |
|---|---|
| `HK_ENV=prod` | Production behaviour; no `/api/docs` and no `/api/dev/*` |
| `HK_DATABASE_URL`, `HK_REDIS_URL` | PostgreSQL 16 and Redis 7 |
| `HK_APP_URL`, `HK_ALLOWED_ORIGINS` | The public address of the web app (email links, the origin check) |
| `HK_TRUSTED_PROXIES` | Networks of the web server and load balancer, nothing wider |
| `HK_SESSION_COOKIE_SECURE=true` | HTTPS-only session cookie |
| `HK_SECRET_KEY` | A random value of at least 32 characters; keys the hashes of internet addresses kept for abuse detection |
| `HK_SMTP_HOST`, `HK_SMTP_PORT`, `HK_SMTP_USER`, `HK_SMTP_PASSWORD`, `HK_SMTP_TLS`, `HK_EMAIL_FROM` | Outgoing email |
| `HK_ADMIN_EMAIL`, `HK_ADMIN_PASSWORD` | The first super administrator (optional after the first start) |
| `HK_API_URL` (web, build and run time), `HK_SITE_URL` (web) | Where Next.js reaches the API; the canonical site address |
| `HK_GEOIP_DB` (optional) | A MaxMind-format database file for "find my city from my internet address". Off unless set and the `discovery.ip_location` setting is on; check its licence and the law first |
| `HK_SMS_BACKEND` (optional) | `none` (default), or `twilio` with `HK_TWILIO_ACCOUNT_SID`, `HK_TWILIO_AUTH_TOKEN`, `HK_TWILIO_FROM`: text-message codes for claiming a listing. See "Text messages (Twilio)" below |
| `HK_PAYMENT_BACKEND` (optional) | `none` (default: nothing can be bought), `stripe` with `HK_STRIPE_SECRET_KEY` and `HK_STRIPE_WEBHOOK_SECRET`, or `fake` (development and tests only; refused in production). See "Payments (Stripe)" below |
| `HK_STRIPE_CONNECT_WEBHOOK_SECRET` (optional) | Signing secret of the Stripe Connect webhook endpoint; needed for ticket sales and payouts. See "Ticket sales (Stripe Connect)" below |
| `HK_MAXMIND_ACCOUNT_ID`, `HK_MAXMIND_LICENSE_KEY` (optional) | Weekly refresh of the GeoLite2 file at `HK_GEOIP_DB`. See "Finding a city from the internet address" below |
| `HK_MARKETING_EMAIL_FROM` (optional) | Sender address for marketing mail (the newsletter, offers from followed businesses), kept apart from account and ticket mail. Empty: `HK_EMAIL_FROM` |
| `HK_VAPID_PUBLIC_KEY`, `HK_VAPID_PRIVATE_KEY`, `HK_VAPID_SUBJECT` (optional) | Browser notifications (Web Push). See "Browser notifications (Web Push)" below |
| `HK_MEDIA_ROOT` | Private folder for uploaded files (a volume shared by the API and the worker, outside the web root). Back it up with the database. |

No prices, plans, offers, businesses, events, countries, cities or currencies are seeded, in any environment.

## How the important parts work

**Languages.** Every page lives under `/fa/…` or `/en/…`. A path without a language redirects to the visitor's language: the one they chose before (`hk_lang` cookie), else the first one their browser asks for that we have, else English. It is never guessed from a country. The language switch is on every page; it remembers the choice on the device and, when signed in, on the account. After signing in, the account's language wins, and email is always written in it. Messages live in `apps/web/src/i18n/locales/{fa,en}.json`, keyed by id, with named placeholders and plural forms; `npm run i18n` fails if a key, a placeholder or a label the code needs is missing in either language. Persian shows Persian digits and Solar Hijri dates with the Gregorian date beside them. The API returns stable error codes; the web app translates them. Layout direction comes from `<html dir>`; the design system uses logical properties, so the same CSS serves both directions.

**Design system.** The Hamkhuneh design system artifact is the source of truth. `apps/web/src/design/tokens.json` is its `tokens.json`, unchanged; `npm run tokens` generates `tokens.css` (Rooz light, Shab dark). `hamkhuneh.css` is its component stylesheet with one change: the four faces are committed in `apps/web/public/fonts` (with their SIL Open Font License files) and declared in `src/design/fonts.css`, instead of loaded from Google. Neither visitors nor the build contact Google; `node scripts/fetch-fonts.mjs` refreshes the files. `src/components/ui.tsx` ports its components to typed React with the same `hk-` classes. Screens it doesn't have yet (auth, account, administration) are built only from its tokens and rules in `app.css`.

**Accounts.** Register → a single-use, hashed, 24-hour link is emailed in the chosen language → opening it confirms the address and signs in. Unconfirmed accounts can sign in but reach nothing that needs a confirmed address. Register, resend and forgot-password give the same answer whether or not an account exists. Passwords: at least 10 characters with letters and a number; Argon2id. Reset links last an hour and sign out every device; a password change signs out every other device. An email change is confirmed from the new inbox, and the old address is told.

**Sessions.** An opaque random token in an `httpOnly`, `SameSite=Lax` cookie (`Secure` in production); only its SHA-256 is stored, with the device, address and last activity. People see where they are signed in and sign devices out. Writes from other origins are refused.

**Rate limits.** Redis sliding windows on sign-in (per IP), registration and email sends (per IP and per address). Five wrong passwords lock the address for 15 minutes.

**Roles and permissions.** One account holds any number of roles. Permissions are a catalogue in code (`apps/api/app/services/permissions.py`); roles are rows. System roles: Member (everyone), Business owner, Event organizer, Moderator, Administrator, Super administrator (every permission, including future ones). Administrators add custom roles from the catalogue, named in both languages. Every protected route checks a permission on the server (`require(...)`). Nobody changes their own roles or suspends themselves; a role can only be granted, removed, created, edited or deleted by someone holding all its permissions; only a super administrator grants the super administrator role. Business owner is given automatically to anyone who owns or manages a business (it opens the dashboard); which businesses they may change is kept per business. Event organizer gets its permissions with the events phase.

**Email.** `services/email` renders each template in the recipient's language (plain text plus a simple branded HTML version) and queues it; the worker sends it and retries with backoff. Backends: `smtp`, `console`, `memory`.

**Activity log.** Administrative actions and security events (sign-ins, failed sign-ins, password and email changes, sessions signed out, role changes, suspensions) are recorded in the same transaction as the change, with the actor and address, never with passwords or links. Administrators with `audit.read` filter it by kind, person and date.

**Places, currencies and timezones.** Administrators add countries (ISO code, names in both languages, default currency and timezone), optional regions, and cities (address name, region, timezone, coordinates), and enable or disable each. Public lists (`/api/geo/...`, `/api/currencies`, `/api/timezones`) show only what is enabled, together with its parents. Timezones are picked from the server's IANA database. Anything still in use can't be deleted; disable it instead.

**Settings and features.** Both are registries in code (`apps/api/app/services/registry.py`) with stored values. Settings are typed and validated (for example sign-ups open, upload limits, review before publishing). Features are switched on and off, optionally for some countries, and are checked on the server with `require_feature("key")` or `is_enabled(...)`. Paid features can't be switched on until the commercial configuration exists. `GET /api/config` gives the public settings and the features that are on.

**Files.** `POST /api/media` (multipart). The type is detected from the bytes: JPEG, PNG and WebP are decoded and re-encoded with Pillow, which drops EXIF/GPS data and anything hidden after the image (with a pixel limit against decompression bombs). PDFs must look like PDFs and may not contain JavaScript, launch actions or embedded files; they stay private and download as attachments. Files are stored under random names behind a storage interface (`services/storage`, local folder today) and served only by the API, with `nosniff` and a sandboxing CSP. Each file records who uploaded it; owners manage their own, and `media.manage` sees everyone's. Size, per-person space and an upload rate limit apply.

**Moderation.** Every moderated content type has a status: draft, waiting for review, published, rejected, suspended or archived (`services/moderation.py`). A table says which changes the owner may make and which need a reviewer; rejecting and suspending need a reason. Each change is kept in the history and the activity log, and the owner is notified. Members report published items (one open report each, with a daily limit); resolving a report can suspend the item and tells the reporters. Media is the first moderated type; businesses and events plug in later through the same registry.

**Search and discovery.** Every public item is copied into one search index through a registry (`apps/api/app/services/search.py`); places are in it now, businesses and events join in Phases 3 and 4. Persian and English text is normalized (Arabic letter forms, ZWNJ, diacritics, digits) and matched in PostgreSQL with `pg_trgm` and full-text ranking. The home page's sections are switched on, off and reordered under Administration → Home page and search, where administrators also pick the popular cities. Visitors choose a city (kept on the device and the account), can let the browser find the nearest one (only when they press the button), and explore other cities without changing theirs. Maps use MapLibre with the tile style set in the `map.style_url` setting (empty: maps off). `/sitemap.xml` and `/robots.txt` list the public pages in both languages.

**Business directory.** Administrators create the categories (two levels, both languages, their own order; none are predefined). Any confirmed member lists businesses for free; each starts as a draft and, while "Review new businesses" is on (the default), waits for a moderator. A business has its own name (never translated) and descriptions, services, offers and notes in both languages; locations with weekly and holiday hours in the city's timezone; logo, cover and gallery from the owner's uploads; contact, social links, languages, service areas, and whether it serves in person, online or both. Who may change a business is kept per business (`business_members`: one owner, any number of managers); everyone else gets "not found". Administrators also create unclaimed listings from public information; people claim them with a code texted to the listed phone (when an SMS provider is set) or with documents a reviewer checks. Verification is free and never depends on a plan; the only plan today is "free". Reviews: one per person and business, from accounts older than a set number of hours, never by the business's own team, with edit history; repeated text and link-heavy reviews always wait for a moderator. Owners reply and report but can't delete reviews. The average rating shows from a set number of reviews (3 by default). Offers have dates, terms and an optional code, and stop showing when they end (an hourly job archives them). Businesses are in search with filters for category, language, open now (in each city's timezone), verified, offers, in person or online, and distance. Possible duplicates (similar name in the same city, same phone or website) are listed for administrators.

**Notifications.** In-app notifications and email, by category, following each person's preferences (account security can't be switched off). The kinds are a registry in `services/notifications.py`; the web app writes their text in the reader's language. Administrators send announcements in both languages to everyone or to chosen roles and languages; the worker sends them in batches. Every email goes into an email log (queued, sent or failed, with attempts), without its text.

**Community and engagement (Phase 8).** Members favorite businesses (a private list) and follow businesses and organizers (updates and offers). The "For you" page shows a feed (offers from followed businesses and the member's cities, new events from followed organizers, announcements for their place, posts in their groups, collections in season) and suggestions that say why they were chosen; viewing history is used only if the member turns it on. Settings cover language, places, categories, channels (in-app, email, browser), frequency (instant or a daily or weekly summary), reminders (the day before; optionally a week before) and consent. Marketing mail needs double opt-in, is sent only when the sender's name and postal address are set in Settings (`newsletter.*`), carries a one-click unsubscribe (RFC 8058) and comes from `HK_MARKETING_EMAIL_FROM`. The weekly newsletter is built per city and sent on the configured day and local hour (empty weeks are skipped); its sponsored slots are the `newsletter` promotion placement. Community groups (the `community` feature) are proposed by members and approved by moderators; they are public, closed or private (invitation only). Scheduled jobs: reminders every 15 minutes, city notices and digests hourly at each city's hour, the newsletter hourly, history purge daily. In development `POST /api/dev/jobs/<name>` runs one of them now.

## Optional services

### Browser notifications (Web Push)

Off until configured; the settings page says "not available" until then. Mandatory notices (account security, tickets) are never sent only by push.

1. Generate a key pair once: `npx web-push generate-vapid-keys`.
2. Set on the API server and the worker: `HK_VAPID_PUBLIC_KEY`, `HK_VAPID_PRIVATE_KEY` and `HK_VAPID_SUBJECT` (`mailto:` an address you read, or your site's `https:` address). Keep the private key secret; changing it means every member turns notifications on again.
3. The site must be served over HTTPS; `/sw.js` is served without caching.


### Map tiles (MapTiler or Stadia Maps)

Maps stay off until a tile style is set; places and businesses are always listed under the map anyway. Persian place names are shaped right to left by MapLibre's RTL text plugin, which this app serves itself (`apps/web/public/vendor`, BSD-2-Clause) and loads only when a label needs it.

1. Create an account with a provider: [MapTiler](https://www.maptiler.com/cloud/) (style "Streets", for example) or [Stadia Maps](https://stadiamaps.com/) ("Alidade Smooth" and "Alidade Smooth Dark"). Both have a free tier with usage limits and paid plans above them; check the current terms.
2. Create an API key and restrict it to your site's domain (MapTiler: "Allowed HTTP origins"; Stadia: add the domain under "Authentication").
3. Copy the style URL. MapTiler: `https://api.maptiler.com/maps/streets-v2/style.json?key=YOUR_KEY`. Stadia: `https://tiles.stadiamaps.com/styles/alidade_smooth.json` (a registered domain needs no key in the URL).
4. In Administration → Settings, paste it into "Map style" (`map.style_url`) and save. Maps appear at once on the map page, place pages and search.
5. Check a city in Persian: labels should read right to left. Show the provider's attribution (the map adds it automatically in its corner).

If a Content-Security-Policy is added in front of the site later, allow the provider's hosts in `connect-src`, `img-src` and `worker-src blob:`.

### Finding a city from the internet address (GeoLite2)

Off by default. Visitors can always choose a city or let their browser find it; this adds a fallback for when they refuse the browser's location. Before turning it on:

1. Create a free MaxMind account at https://www.maxmind.com/en/geolite2/signup and accept the GeoLite2 End User License Agreement. It requires attribution and that you keep the data up to date (replace each new release within 30 days).
2. In the account, create a licence key ("Manage License Keys"). Note your account ID.
3. On the API server, choose a path for the file (for example `/var/lib/hamkhuneh/GeoLite2-City.mmdb`) and set `HK_GEOIP_DB` to it, plus `HK_MAXMIND_ACCOUNT_ID` and `HK_MAXMIND_LICENSE_KEY` for the API and the worker. The worker downloads the database every Tuesday; it checks the download's SHA-256 and swaps the file only when it opens. Download `GeoLite2-City.mmdb` by hand once for the first start (the weekly job replaces it afterwards); without the keys, keep updating it by hand.
4. Add to the privacy policy that, when a visitor asks for it, their internet address is looked up in a local database to suggest a city, is not sent to anyone and is not stored. Under the GDPR an IP address is personal data; the lookup happens only on the visitor's request.
5. In Administration → Settings, switch on "Find my city from my internet address" (`discovery.ip_location`). The footer then shows MaxMind's attribution, as the licence requires.

### Payments (Stripe)

Plans and promotions are paid on Stripe's hosted Checkout pages; renewals, retries and card updates (Customer Portal) stay with Stripe. Hamkhuneh never sees or stores card numbers; its database is the source of prices (sent to Stripe with each checkout), and it issues its own numbered invoices.

1. In the Stripe dashboard create a restricted or secret key, and a webhook endpoint at `https://<your site>/api/billing/webhooks/stripe` for these events: `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`, `checkout.session.expired`, `invoice.paid`, `invoice.payment_failed`, `customer.subscription.updated`, `customer.subscription.deleted`, `charge.refunded`, `charge.dispute.created`, `charge.dispute.updated`, `charge.dispute.closed`.
2. Set on the API server and the worker (environment only, never in the repository): `HK_PAYMENT_BACKEND=stripe`, `HK_STRIPE_SECRET_KEY`, `HK_STRIPE_WEBHOOK_SECRET` (the endpoint's signing secret, `whsec_…`). The API refuses to start in production with `stripe` and a missing key.
3. In Administration → Commerce: add plans and packages with prices, the seller details and invoice prefix (Settings → Billing), tax rates if needed, switch them on, then switch on the features (Paid plans, Business promotions, Event promotions). Every paid feature stays off until a provider is connected and an enabled offer has an enabled price.

Webhooks are verified (signature and a five-minute timestamp window), stored by event id and processed once; nothing is activated by the return page. A nightly job compares Stripe's recent charges with our payments (Commerce → Disputes and reconciliation). Use Stripe's test mode keys on a staging server before going live. In development, `HK_PAYMENT_BACKEND=fake` serves a stand-in checkout page at `/api/dev/checkout/<id>` and sends signed, Stripe-shaped events through the same webhook code.

### Ticket sales (Stripe Connect)

Organizers sell tickets through Stripe Connect Express with destination charges: the buyer pays on Stripe's hosted Checkout, the organizer's share goes to their connected account, and Hamkhuneh's commission is the application fee. Organizers verify their identity and bank account on Stripe's own onboarding pages; Hamkhuneh never sees those details. Payouts are only offered in the countries Stripe Connect supports (`CONNECT_COUNTRIES` in `services/payments.py`); elsewhere the screens say so.

1. Set up "Payments (Stripe)" above first (the same secret key is used).
2. In the Stripe dashboard enable Connect (Express accounts, platform profile, branding), then add a second webhook endpoint at `https://<your site>/api/billing/webhooks/stripe-connect`, listening to events on **connected accounts**: `account.updated`, `payout.paid`, `payout.failed`, `payout.canceled`.
3. Set `HK_STRIPE_CONNECT_WEBHOOK_SECRET` (that endpoint's `whsec_…`) on the API server and the worker. Without it, ticket sales stay "not available". `HK_SECRET_KEY` signs the QR codes on tickets: keep it stable, or issued tickets stop scanning.
4. In Administration → Commerce → Ticket sales add a commission rule (percent and/or a fixed amount per paid ticket, everywhere, per country or per organizer) and switch it on; check the tax rates and seller details (Settings → Billing) and the ticket settings (Settings → Ticket sales: reservation minutes, payout delay, fee refunds, most tickets per order, order prefix); then switch on the Ticket sales feature.

Payouts are scheduled `ticketing.payout_delay_days` after each event and sent by the worker; a dispute holds them. In development, `HK_PAYMENT_BACKEND=fake` also serves a stand-in onboarding page at `/api/dev/connect/<account>`.

### Text messages (Twilio)

Used only for one thing: a 6-digit code sent to the phone number of an unclaimed listing (entered by administrators from public information), so its owner can claim it. Without a provider, claims use documents and a reviewer.

1. Create a Twilio account, buy (or verify) a sending number, or create a Messaging Service. Check the rules for sending to the countries you operate in (some need a registered sender).
2. Set on the API server: `HK_SMS_BACKEND=twilio`, `HK_TWILIO_ACCOUNT_SID`, `HK_TWILIO_AUTH_TOKEN` and `HK_TWILIO_FROM` (a number in E.164 form such as `+14165550100`, or a Messaging Service SID starting `MG`). The API refuses to start in production with `twilio` and a missing value.
3. Listing phones must include the country code (`+1 416 …`); numbers without one can't receive codes.

Codes are hashed, valid for 10 minutes and five tries, and rate-limited per person, listing and number. In development, `HK_SMS_BACKEND=memory` keeps messages for `GET /api/dev/sms`.
