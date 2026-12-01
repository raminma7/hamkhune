# Hamkhuneh (هم‌خونه)

The global community and discovery platform for Iranians living outside Iran: Iranian businesses, Persian-speaking professionals, concerts, celebrations and cultural events, by country and city. Fully bilingual: Persian (right to left) and English (left to right).

The product plan, phase by phase, with what is done and what is next, is [`PLAN.md`](PLAN.md).

| Phase | Scope | State |
|---|---|---|
| 1A | Accounts, email confirmation, password recovery, sessions, roles and permissions, bilingual interface and email, activity log, basic administration | Done |
| 1B | Countries, regions and cities; currencies; timezones; media; platform settings; feature switches; moderation and notification infrastructure | Done |
| 2 | Public home page, Persian/English search, country and city pages, saved city, location detection, map, sitemap | Done (content arrives with Phases 3–4; the map needs a tile provider) |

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
cd apps/web && npm run lint && npm run typecheck && npm run i18n && npm run build
```

End to end (Playwright, Persian and English): start the API and worker with `HK_ENV=dev HK_EMAIL_BACKEND=memory HK_RL_REGISTER=50/600 HK_RL_EMAIL=30/600 HK_RL_LOGIN=100/60`, seed the administrator above, start the web app (`npm run build && npm start`), then:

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
| `HK_SMTP_HOST`, `HK_SMTP_PORT`, `HK_SMTP_USER`, `HK_SMTP_PASSWORD`, `HK_SMTP_TLS`, `HK_EMAIL_FROM` | Outgoing email |
| `HK_ADMIN_EMAIL`, `HK_ADMIN_PASSWORD` | The first super administrator (optional after the first start) |
| `HK_API_URL` (web, build and run time), `HK_SITE_URL` (web) | Where Next.js reaches the API; the canonical site address |
| `HK_GEOIP_DB` (optional) | A MaxMind-format database file for "find my city from my internet address". Off unless set and the `discovery.ip_location` setting is on; check its licence and the law first |
| `HK_MEDIA_ROOT` | Private folder for uploaded files (a volume shared by the API and the worker, outside the web root). Back it up with the database. |

No prices, plans, offers, businesses, events, countries, cities or currencies are seeded, in any environment.

## How the important parts work

**Languages.** Every page lives under `/fa/…` or `/en/…`. A path without a language redirects to the visitor's language: the one they chose before (`hk_lang` cookie), else the first one their browser asks for that we have, else English. It is never guessed from a country. The language switch is on every page; it remembers the choice on the device and, when signed in, on the account. After signing in, the account's language wins, and email is always written in it. Messages live in `apps/web/src/i18n/locales/{fa,en}.json`, keyed by id, with named placeholders and plural forms; `npm run i18n` fails if a key, a placeholder or a label the code needs is missing in either language. Persian shows Persian digits and Solar Hijri dates with the Gregorian date beside them. The API returns stable error codes; the web app translates them. Layout direction comes from `<html dir>`; the design system uses logical properties, so the same CSS serves both directions.

**Design system.** The Hamkhuneh design system artifact is the source of truth. `apps/web/src/design/tokens.json` is its `tokens.json`, unchanged; `npm run tokens` generates `tokens.css` (Rooz light, Shab dark). `hamkhuneh.css` is its component stylesheet with one change: the four faces are committed in `apps/web/public/fonts` (with their SIL Open Font License files) and declared in `src/design/fonts.css`, instead of loaded from Google. Neither visitors nor the build contact Google; `node scripts/fetch-fonts.mjs` refreshes the files. `src/components/ui.tsx` ports its components to typed React with the same `hk-` classes. Screens it doesn't have yet (auth, account, administration) are built only from its tokens and rules in `app.css`.

**Accounts.** Register → a single-use, hashed, 24-hour link is emailed in the chosen language → opening it confirms the address and signs in. Unconfirmed accounts can sign in but reach nothing that needs a confirmed address. Register, resend and forgot-password give the same answer whether or not an account exists. Passwords: at least 10 characters with letters and a number; Argon2id. Reset links last an hour and sign out every device; a password change signs out every other device. An email change is confirmed from the new inbox, and the old address is told.

**Sessions.** An opaque random token in an `httpOnly`, `SameSite=Lax` cookie (`Secure` in production); only its SHA-256 is stored, with the device, address and last activity. People see where they are signed in and sign devices out. Writes from other origins are refused.

**Rate limits.** Redis sliding windows on sign-in (per IP), registration and email sends (per IP and per address). Five wrong passwords lock the address for 15 minutes.

**Roles and permissions.** One account holds any number of roles. Permissions are a catalogue in code (`apps/api/app/services/permissions.py`); roles are rows. System roles: Member (everyone), Business owner, Event organizer, Moderator, Administrator, Super administrator (every permission, including future ones). Administrators add custom roles from the catalogue, named in both languages. Every protected route checks a permission on the server (`require(...)`). Nobody changes their own roles or suspends themselves; a role can only be granted, removed, created, edited or deleted by someone holding all its permissions; only a super administrator grants the super administrator role. Business owner and Event organizer get their permissions with the directory and events phases.

**Email.** `services/email` renders each template in the recipient's language (plain text plus a simple branded HTML version) and queues it; the worker sends it and retries with backoff. Backends: `smtp`, `console`, `memory`.

**Activity log.** Administrative actions and security events (sign-ins, failed sign-ins, password and email changes, sessions signed out, role changes, suspensions) are recorded in the same transaction as the change, with the actor and address, never with passwords or links. Administrators with `audit.read` filter it by kind, person and date.

**Places, currencies and timezones.** Administrators add countries (ISO code, names in both languages, default currency and timezone), optional regions, and cities (address name, region, timezone, coordinates), and enable or disable each. Public lists (`/api/geo/...`, `/api/currencies`, `/api/timezones`) show only what is enabled, together with its parents. Timezones are picked from the server's IANA database. Anything still in use can't be deleted; disable it instead.

**Settings and features.** Both are registries in code (`apps/api/app/services/registry.py`) with stored values. Settings are typed and validated (for example sign-ups open, upload limits, review before publishing). Features are switched on and off, optionally for some countries, and are checked on the server with `require_feature("key")` or `is_enabled(...)`. Paid features can't be switched on until the commercial configuration exists. `GET /api/config` gives the public settings and the features that are on.

**Files.** `POST /api/media` (multipart). The type is detected from the bytes: JPEG, PNG and WebP are decoded and re-encoded with Pillow, which drops EXIF/GPS data and anything hidden after the image (with a pixel limit against decompression bombs). PDFs must look like PDFs and may not contain JavaScript, launch actions or embedded files; they stay private and download as attachments. Files are stored under random names behind a storage interface (`services/storage`, local folder today) and served only by the API, with `nosniff` and a sandboxing CSP. Each file records who uploaded it; owners manage their own, and `media.manage` sees everyone's. Size, per-person space and an upload rate limit apply.

**Moderation.** Every moderated content type has a status: draft, waiting for review, published, rejected, suspended or archived (`services/moderation.py`). A table says which changes the owner may make and which need a reviewer; rejecting and suspending need a reason. Each change is kept in the history and the activity log, and the owner is notified. Members report published items (one open report each, with a daily limit); resolving a report can suspend the item and tells the reporters. Media is the first moderated type; businesses and events plug in later through the same registry.

**Search and discovery.** Every public item is copied into one search index through a registry (`apps/api/app/services/search.py`); places are in it now, businesses and events join in Phases 3 and 4. Persian and English text is normalized (Arabic letter forms, ZWNJ, diacritics, digits) and matched in PostgreSQL with `pg_trgm` and full-text ranking. The home page's sections are switched on, off and reordered under Administration → Home page and search, where administrators also pick the popular cities. Visitors choose a city (kept on the device and the account), can let the browser find the nearest one (only when they press the button), and explore other cities without changing theirs. Maps use MapLibre with the tile style set in the `map.style_url` setting (empty: maps off). `/sitemap.xml` and `/robots.txt` list the public pages in both languages.

**Notifications.** In-app notifications and email, by category, following each person's preferences (account security can't be switched off). The kinds are a registry in `services/notifications.py`; the web app writes their text in the reader's language. Administrators send announcements in both languages to everyone or to chosen roles and languages; the worker sends them in batches. Every email goes into an email log (queued, sent or failed, with attempts), without its text.
