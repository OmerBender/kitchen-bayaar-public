# Kitchen Order System — מערכת הזמנות למטבח מרכזי

<div dir="rtl">

## בִּיַעַר: מערכת הזמנות למטבח מרכזי

בִּיַעַר היא מערכת ווב פנימית שמנהלת את כל מחזור ההזמנה בין מטבח מרכזי לשני סניפים, ראש העין ורמת השרון. הסניף מזמין מתוך הקטלוג, המטבח מכין ומעדכן כמויות וחוסרים, מאשר את ההזמנה כולה, ומפיק דף עבודה ותעודת משלוח ב-PDF. בסוף הסניף מאשר את הקבלה עם שם וחתימה. כל הממשק בעברית ומימין לשמאל, ודוחות הניתוח זמינים רק למטבח.

**טכנולוגיות:** React + TypeScript + Vite בצד הלקוח, FastAPI + SQLAlchemy + PostgreSQL בצד השרת, PDF שמופק בשרת עם Chromium, ופריסה עם Docker Compose מאחורי Caddy (HTTPS אוטומטי).

### מסך כניסה
שתי כניסות נפרדות: אחת למטבח המרכזי ואחת לכל סניף. כל משתמש נכנס עם שם משתמש וסיסמה אישיים, ואין הרשמה ציבורית.

![מסך כניסה](docs/screenshots/01-login.png)

### לוח הזמנות (מטבח)
המסך הראשי של המטבח. בראש המסך כרטיסי סיכום לפי סטטוס: ממתינות, הזמנות עתידיות, בהכנה, מוכנות למשלוח והיום במטבח. אפשר לסנן לפי סניף. הזמנות עם תאריך אספקה עתידי מוצגות בנפרד, ולכל הזמנה מוצגים מספר הפריטים, הכמות המבוקשת, הכמות שסופקה ומועד השליחה.

![לוח הזמנות](docs/screenshots/05-order-board.png)

### פרטי הזמנה
פירוט מלא של הזמנה: המוצרים והכמויות, ציר זמן של הסטטוס (נשלחה, הכנה החלה, אושרה במטבח, התקבלה) ויומן פעולות. מכאן המטבח מתחיל הכנה, דוחה הזמנה, מדפיס דף עבודה או משתף את ההזמנה.

![פרטי הזמנה](docs/screenshots/06-order-details.png)

### דף עבודה להדפסה
מסמך PDF שהשרת מפיק עבור צוות המטבח: הסניף, מועד השליחה, תאריך האספקה, טבלת מוצרים לפי קטגוריה עם הכמות המבוקשת ותיבת סימון "הוכן" לכל שורה. המסמך ממוספר בגרסאות.

![דף עבודה](docs/screenshots/07-work-sheet.png)

### דוחות לפי זמן (מטבח בלבד)
יחידות שסופקו בפועל לפי יום בחודש או לפי חודש בשנה, עם סינון לפי סניף, תקופה ומוצר. במסך גם השוואה בין הסניפים ופירוט לפי מוצר. הדוחות מבוססים רק על הזמנות שהמטבח אישר סופית, לפי מועד האישור ובשעון ישראל.

![דוחות לפי זמן](docs/screenshots/02-reports-by-time.png)

### פירוט יומי לפי מוצר
לחיצה על עמודה בגרף פותחת חלון עם הכמויות המדויקות של כל מוצר באותו יום, עם חיפוש ומיון.

![פירוט יומי](docs/screenshots/03-day-breakdown.png)

### דוחות לפי מוצר
דירוג המוצרים לפי יחידות שסופקו, עם המוצר שסופק הכי הרבה, המוצר שסופק הכי מעט ומספר המוצרים השונים שסופקו בתקופה.

![דוחות לפי מוצר](docs/screenshots/04-reports-by-product.png)

### הזמנה חדשה (סניף)
הסניף בוחר כמויות לכל מוצר לפי קטגוריות (כריכים, סלטים, תוספות ורטבים, מנות ערב וקינוחים) ורואה סיכום של ההזמנה בצד. אפשר גם להציע מוצר חדש, והוא ייכנס לקטלוג רק אם המטבח יאשר אותו.

![הזמנה חדשה](docs/screenshots/08-branch-new-order.png)

</div>


Internal order-management system for one central kitchen supplying two branches
(ראש העין, רמת השרון). Specifications live in `docs/` and are the source of truth.

**Status: Phase 7 complete (integration + production readiness)** — the React app in
`frontend/` talks to this API over HTTP (cookie session + CSRF), the API serves the built app from
the same origin, PDFs are the server's Chromium-rendered documents, analytics read PostgreSQL,
and a Playwright end-to-end suite drives three users on three browsers against the real stack.
Production deployment is one `docker compose -f docker-compose.prod.yml up -d` behind Caddy
(automatic HTTPS). See `DEPLOY.md` (Hebrew) for installation, updates, backup and restore.
Not yet done: publishing to a public server (needs the owner's approval).

## התחלה מהירה (עברית)

**מה זה:** מערכת הזמנות פנימית למטבח מרכזי ושני סניפים (ראש העין, רמת השרון). הסניפים מזמינים
מקטלוג של 22 מוצרים בארבע קטגוריות, המטבח מכין, מעדכן כמויות וחוסרים ומאשר סופית, והסניף מאשר
קבלה עם שם וחתימה דיגיטלית. מסמכי PDF בעברית, ודוחות למטבח בלבד.

**הרצה מקומית לפיתוח** (דרוש: Docker, Python 3.12, Node.js 20+):

```bash
cp .env.example .env              # למלא סיסמאות (8+ תווים, לא שם המשתמש, לא נפוצות, שונות זו מזו, בלי CHANGE_ME)
docker compose up -d              # PostgreSQL מקומי
cd backend && python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]" && playwright install chromium
alembic upgrade head
python -m app.seed --catalog seed/catalog.json    # סניפים, 3 משתמשים, הקטלוג האמיתי
uvicorn app.main:app --reload --port 8000
# טרמינל נוסף:
cd frontend && npm install && npm run dev          # http://localhost:5173
```

**בדיקות:** `cd backend && pytest` (PostgreSQL מוטמע, ללא Docker) · `cd frontend && npm test && npm run build`
· בדיקות קצה-לקצה: סעיף "End-to-end tests" למטה.

**פריסה לשרת (HTTPS):** ראו [`DEPLOY.md`](DEPLOY.md) — `docker compose -f docker-compose.prod.yml up -d`
מאחורי Caddy עם תעודת TLS אוטומטית, גיבוי ושחזור.

**סודות:** אין סיסמאות או מפתחות במאגר. קובצי `.env` אינם נשמרים ב-Git; `.env.example` ו-`.env.production.example`
מכילים ערכי דוגמה בלבד. מסמכים, חתימות ומסד הנתונים נשמרים מחוץ למאגר (`backend/storage/`, volumes של Docker).

**מבנה:** `backend/` (FastAPI, SQLAlchemy, Alembic) · `frontend/` (React + TypeScript + Vite) · `e2e/` (Playwright)
· `deploy/` (Caddy, entrypoint, גיבוי) · `docs/` (המפרט, מקור האמת) · `samples/` (מסמכי PDF לדוגמה, נתונים פיקטיביים).

## Stack

Backend: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, psycopg 3, Argon2id.
Database: PostgreSQL 16 (Docker Compose). Tests: pytest against a real PostgreSQL.

## Layout

```
kitchen-order-system/
  docs/                       specifications
  docker-compose.yml          PostgreSQL with a persistent volume
  .env.example                every environment variable, placeholders only
  backend/
    app/
      main.py                 FastAPI app factory, CORS, security headers, /api/v1 router
      core/config.py          settings from environment (no secret defaults)
      core/security.py        Argon2id password hashing
      core/errors.py          {code, message} errors with Hebrew messages
      db/base.py, session.py  declarative base, engine, request session
      models/                 ORM models (10 tables)
      schemas/                request/response models (auth, catalog, orders, common)
      services/auth.py        login, session resolution, logout, purge
      services/rate_limit.py  login rate limiter
      services/catalog.py     products + product requests
      services/orders.py      atomic order submission, idempotent replay, scoped retrieval
      services/kitchen.py     start / adjust / finalize / reject under row lock, audit events
      services/receipt.py     READY -> RECEIVED with receiver name + signature (atomic, immutable)
      services/signatures.py  PNG signature validation (size, dimensions, not blank)
      services/documents.py   generate-once PDF documents with sha256 + revisions
      services/analytics.py   SQL aggregates over finalized orders, Asia/Jerusalem buckets, CSV
      storage.py              private file store (random keys, no public paths)
      pdf/renderer.py         HTML -> PDF via headless Chromium, Heebo font embedded
      pdf/templates/          work_list / delivery_note / signed_receipt (Jinja2, RTL)
      api/deps.py             current user, CSRF, role guards, branch scoping
      api/v1/health.py        GET /health, GET /ready
      api/v1/auth.py          POST /auth/login/branch, /auth/login/kitchen, /auth/logout, GET /auth/me
      api/v1/products.py      GET/POST /products, PATCH /products/{id}
      api/v1/product_requests.py  GET/POST /product-requests, POST .../{id}/approve|reject
      api/v1/orders.py        POST/GET /orders, GET /orders/{id}, POST .../start|finalize|reject, PATCH .../items
      api/v1/documents.py     POST .../receive, GET .../receipt, .../documents, .../work-pdf|delivery-pdf|receipt-pdf
      api/v1/analytics.py     GET /analytics/summary|timeseries|products|product-options|export (supplier only)
      seed.py                 idempotent seed of 2 branches + 3 accounts
    alembic/versions/
      0001_initial_schema.py  all tables, constraints, indexes
      0002_order_guards.py    triggers: legal transitions, immutability after finalization
      0003_sessions_and_idempotency.py  sessions table, orders.idempotency_key
      0004_allow_reject_while_preparing.py  PREPARING -> REJECTED allowed (with reason)
      0005_analytics_indexes.py  partial indexes for the analytics query path
      0006_catalog_categories.py  four catalog categories (SIDE, EVENING added)
      0007_login_improvements.py  sessions.persistent (remember me), users.password_changed_at, users.last_login_at
    tests/
```

## Local setup

Requirements: Docker, Python 3.12+, and a headless Chromium for PDF generation
(`playwright install chromium`, one-time, ~150 MB).

```bash
# 1. environment
cp .env.example .env
#    edit .env: set POSTGRES_PASSWORD, the same password inside DATABASE_URL,
#    and the three SEED_*_PASSWORD values (>= 12 chars, all different, no "CHANGE_ME").

# 2. database
docker compose up -d
docker compose ps          # wait until kitchen-db is "healthy"

# 3. backend
cd backend
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
playwright install chromium          # PDF renderer (once)

# 4. schema + accounts
alembic upgrade head
python -m app.seed                 # idempotent; passwords are only used for accounts that do not exist yet
python -m app.accounts list        # accounts, last login, open sessions; set-password <user> / revoke-sessions <user>

# 5. run the API
uvicorn app.main:app --reload --port 8000

# 6. run the web app (second terminal) — proxies /api to the API above
cd ../frontend && npm install && npm run dev      # http://localhost:5173
```

The real catalog (22 products, 4 categories) is loaded with
`python -m app.seed --catalog seed/catalog.json` (idempotent; see `backend/seed/README.md`).
To serve the built app from the API itself (as in production):
`cd frontend && npm run build`, then set `FRONTEND_DIST=../frontend/dist` for uvicorn.

Check: <http://localhost:8000/api/v1/health> → `{"status":"ok"}`,
<http://localhost:8000/api/v1/ready> → `{"status":"ready"}`,
OpenAPI at <http://localhost:8000/docs>.

The backend reads `.env` from the repository root (shared with docker compose) and,
if present, `backend/.env`.

## Tests

```bash
cd backend && source .venv/bin/activate
pytest                     # embedded PostgreSQL (pgserver), no Docker needed
# or against the compose database (role needs CREATEDB; throw-away DBs are created/dropped):
TEST_DATABASE_URL=postgresql+psycopg://kitchen:<password>@localhost:5432/postgres pytest
```

Last full run (2026-11-02): **backend 462 passed**, **frontend unit 13 passed**, typecheck +
production build clean, **end-to-end 42/42 steps** against the real stack (30 order-flow steps +
12 login steps: remember-me, logout of a remembered session, user management, password change
revoking sessions, lockout). Not run in that environment: building the Docker image / production
compose with Caddy (no Docker daemon there).

Every test run applies the Alembic migrations to a fresh database, so the migrations are
tested on each run. Coverage in phase 1: migrations (upgrade/downgrade/no drift), every CHECK /
UNIQUE / FK constraint, the trigger guards (status machine, no repeated finalization, frozen
quantities after READY), the seed (idempotency, hashing, validation), hashing, health endpoints.

## Migrations

```bash
alembic upgrade head
alembic downgrade -1
alembic revision --autogenerate -m "describe change"   # then review the generated file
```

`DATABASE_URL` is read from the environment; it is never stored in `alembic.ini`.

## Authentication (phase 2)

- Two login portals, one auth service: `POST /api/v1/auth/login/branch` accepts only the two
  CUSTOMER accounts, `POST /api/v1/auth/login/kitchen` only the SUPPLIER account. A valid account
  on the wrong portal, a wrong password, an unknown or inactive user all get the same generic
  Hebrew 401.
- Session: random token in an HttpOnly, SameSite=Lax cookie (`Secure` outside development,
  path `/api`); only its SHA-256 hash is stored in `sessions`. A normal login lasts at most
  `SESSION_ABSOLUTE_HOURS` (12) and ends after `SESSION_IDLE_MINUTES` (120) without user activity;
  a login with `"remember": true` ("זכור אותי") lasts `SESSION_REMEMBER_DAYS` (30) on that device
  with no idle timeout. `POST /auth/logout` revokes either kind on the server. Automatic refreshes
  of an unattended screen are sent with `X-Background: 1` and do not count as activity.
- CSRF: `GET /auth/me` and the login response return `csrf_token`; every POST/PATCH/DELETE must
  send it in `X-CSRF-Token`, otherwise 403 `csrf_invalid`.
- Guessing protection (`app/services/rate_limit.py`): after `LOGIN_MAX_ATTEMPTS` (5) failures per
  username / per IP within `LOGIN_WINDOW_SECONDS` (300) the key is locked for the window, doubling
  on every repeat up to `LOGIN_LOCKOUT_MAX_SECONDS` (900) → 429 `too_many_attempts` with
  `Retry-After` and a Hebrew wait time, also for the right password. In-memory (single process).
- Password policy (`app/core/passwords.py`, product decision 2026-11-02): simple, memorable
  passwords are allowed — at least `PASSWORD_MIN_LENGTH` (8) characters, not the username, not a
  common password / keyboard walk, different for every account. One policy for the seed, the
  kitchen's user-management screen and the server CLI.
- User management (kitchen only, `app/api/v1/admin.py`): `GET /admin/users`,
  `GET /admin/password-policy`, `POST /admin/users/{id}/password` (needs the manager's own
  `current_password`; revokes every session of that account, the manager's own included when
  changing their own password), `POST /admin/users/{id}/sessions/revoke`. Branch accounts get 403.
- Server CLI (`python -m app.accounts list | set-password <username> | revoke-sessions <username>`):
  password reset without a browser session; the password is prompted (hidden), never an argument.
- Authorization helpers (`app/api/deps.py`): `SupplierPrincipal`, `CustomerPrincipal`,
  `assert_branch_access` (other branch → 404), `visible_branch_ids` for list scoping.
  All business routes in later phases must use them.

Example:

```bash
curl -c jar -X POST localhost:8000/api/v1/auth/login/branch \
     -H 'Content-Type: application/json' -d '{"username":"rosh-haayin","password":"..."}'
curl -b jar localhost:8000/api/v1/auth/me
curl -b jar -X POST localhost:8000/api/v1/auth/logout -H "X-CSRF-Token: <csrf_token from /me>"
```

## Catalog, product requests and orders (phase 3)

- `GET /api/v1/products?category=&search=&active=` — customers always get active products;
  the kitchen may pass `active=false|all`. Sandwiches are listed before salads.
- `POST /api/v1/products`, `PATCH /api/v1/products/{id}` — kitchen only; active names are
  unique (case-insensitive, 409 `product_name_exists`); products are deactivated, never deleted.
- `POST /api/v1/product-requests` — a branch suggests `{name, category}`; it is **not** a
  catalog item until the kitchen approves it. `POST .../{id}/approve` (optionally
  `{product_id}` to link an existing product) or `.../{id}/reject`, kitchen only, once.
- `POST /api/v1/orders` — branch only; body
  `{items:[{product_id | product_request_id | new_product:{name,category}, quantity}], notes?, idempotency_key?}`.
  Created directly in `SUBMITTED` with an `ORDER_SUBMITTED` event, in one transaction.
  Rejections: inactive product (422 `product_inactive`), unknown product (404), another
  branch's or a rejected request (404 / 422 `product_request_rejected`), the same product twice
  (422 `duplicate_item`), non-positive or non-integer quantity (422 `validation_error`).
  A repeated `idempotency_key` with the same content returns the existing order (200);
  with different content it is refused (409 `idempotency_key_reused`).
- `GET /api/v1/orders?status=&from=&to=&page=&page_size=` and `GET /api/v1/orders/{id}` —
  a branch sees only its own orders (others are 404); the kitchen sees both branches.
  Item snapshots keep the historical product name and category forever.

## Kitchen workflow (phase 4) — supplier only

Every call locks the order row, checks the status (409 `invalid_status`), bumps `version` and
appends to `order_events`. The database triggers enforce the same state machine independently.

- `POST /api/v1/orders/{id}/start` — SUBMITTED → PREPARING; every `supplied_quantity` starts
  equal to `requested_quantity`; event `PREPARATION_STARTED`.
- `PATCH /api/v1/orders/{id}/items` — only while PREPARING;
  `{items:[{item_id, supplied_quantity, change_reason?}], expected_version, kitchen_notes?}`.
  All items in one transaction. `change_reason` is required when the supplied quantity differs
  from the requested one (422 `change_reason_required`); `0` is valid. Stale `expected_version`
  → 409 `version_conflict`. One `ITEM_ADJUSTED` event per changed item (old, new, reason, actor,
  time). `requested_quantity` is never modified.
- `POST /api/v1/orders/{id}/finalize` — `{expected_version?}`; PREPARING → READY for the whole
  order; sets `finalized_at`/`finalized_by` (the analytics date basis); event `ORDER_FINALIZED`
  with the final requested/supplied snapshot. Repeating it → 409 `already_finalized`. After
  READY nothing on the order can change.
- `POST /api/v1/orders/{id}/reject` — `{reason}` (required); SUBMITTED or PREPARING →
  REJECTED; impossible after READY (409 `already_finalized`). Rejected orders never get a
  `finalized_at`, so they never enter analytics.

Branches see the live status and, once READY, the final requested-vs-supplied comparison with
the change reasons; they never see the per-item adjustment events and cannot call any of the
routes above (403).

## Delivery confirmation and PDF documents (phase 5)

**PDF engine.** WeasyPrint and headless Chromium were compared on the real delivery-note
layout. WeasyPrint mangled the Hebrew glyphs of the embedded web font; Chromium rendered mixed
Hebrew / numbers / Latin inside RTL tables flawlessly at the same speed (~1 s). The backend
therefore renders Jinja2 HTML with Chromium via Playwright and embeds the Heebo font (OFL) as
a data URI, so output never depends on host fonts. Sample output: `samples/`.

- `POST /api/v1/orders/{id}/receive` — owning branch only, order must be READY;
  `{receiver_name, signature_png}` where `signature_png` is the canvas PNG as a
  `data:image/png;base64,...` URL. The PNG is validated (format, ≤512 KB, 150–4000 × 60–2000 px,
  not blank, stroke wide enough) and re-encoded; it is written to the private store first and
  removed again if the transaction fails. Order → RECEIVED, `received_at` set, immutable
  `delivery_receipts` row, event `ORDER_RECEIVED`. Repeat → 409 `already_received`.
  Finalized quantities and `finalized_at` are untouched, so analytics are not affected.
- `GET /api/v1/orders/{id}/receipt` — receiver name, time, signature checksum (no paths).
- `GET /api/v1/orders/{id}/work-pdf` — kitchen only, from submission on. Requested quantities,
  notes, prep checkboxes; clearly labelled as an internal preparation sheet.
- `GET /api/v1/orders/{id}/delivery-pdf` — kitchen or owning branch, READY/RECEIVED only.
  Requested vs supplied, shortages in red / over-supply in green with the change reasons.
- `GET /api/v1/orders/{id}/receipt-pdf` — RECEIVED only; delivery note plus receiver name,
  confirmation time and the embedded signature image.
- `GET /api/v1/orders/{id}/documents` — generated revisions (kind, revision, sha256, time).

Documents are generated from the database on first request, stored under a random key with
their SHA-256 and served as `attachment`. All inputs are immutable at that point, so there is
one revision per kind; a stored file that goes missing or fails its checksum triggers a
`DOCUMENT_INTEGRITY_FAILURE` event and a new revision — earlier rows are never overwritten.
Storage lives in `STORAGE_DIR` (default `backend/storage/`, git-ignored, files mode 0600).

## Analytics (phase 6) — supplier only

Finalized orders only (READY/RECEIVED), each counted once, by `finalized_at` in Asia/Jerusalem.
Measures everywhere: `requested_units`, `supplied_units`, `shortage_units`
(Σ max(requested − supplied, 0)), `fulfillment_rate` (supplied/requested, null if nothing
requested), `order_count`. Filters combine: `branch_id`, `product_id` (active or inactive) or
`product_request_id` (one-off proposal), `category`.

- `GET /api/v1/analytics/summary?view=month&year=2026&month=11[&branch_id&product_id…]`
- `GET /api/v1/analytics/timeseries?…` — `view=month`: one bucket per day of the month;
  `view=year`: 12 months. Every bucket present, zero-filled.
- `GET /api/v1/analytics/products?…` — per-product rows (inactive products and proposals included).
- `GET /api/v1/analytics/product-options` — everything the product filter may name.
- `GET /api/v1/analytics/products-ranking?view=&year=&month=&branch_id=&search=&sort=desc|asc` —
  ranking by supplied units: `summary` (total, distinct products, `top`/`bottom` with tie flags;
  bottom = least among products supplied at least once), `supplied` rows, and `not_supplied`
  (ordered-but-not-supplied vs not-ordered) listed separately.
- `GET /api/v1/analytics/export?…&format=csv` — same filters, UTF-8 CSV.

Branch accounts get 403 on all of them; there is no analytics data in any customer response.

## Security notes

- No default credentials anywhere; the seed aborts if a password needed to create an account is
  missing, breaks the policy, is shared between accounts, or still a `CHANGE_ME` placeholder.
  Passwords of accounts that already exist are never re-validated or changed by a start-up seed.
- Passwords are stored as Argon2id hashes and are never logged.
- Database invariants (status transitions, immutability of finalized orders and their
  quantities, one receipt per order, immutable document revisions) are enforced by
  constraints and triggers, not only by application code.
- `/ready` logs database failures but returns only a generic Hebrew message.
- Behind the proxy, the client IP comes only from Uvicorn (`--forwarded-allow-ips` = Caddy's fixed
  address, never `*`); the app never reads X-Forwarded-* itself. Production refuses to start with
  `COOKIE_SECURE=false`, non-https CORS, or a wildcard trusted proxy. See `DEPLOY.md`.

## End-to-end tests (phase 7)

`e2e/full_flow.mjs` runs three browsers at once (ראש העין on a phone viewport, רמת השרון and the
kitchen on desktops) against a real FastAPI + PostgreSQL stack: login separation, permissions,
the complete order flow with a drawn signature, server PDFs, analytics before/after receipt,
catalog management, polling across devices, logout and session expiry, and the login features:
"remember me" cookie lifetimes, logout of a remembered session, the kitchen's user-management
screen (re-authentication, policy errors in Hebrew, a branch signed out everywhere by a password
change, the manager's own change signing them out), "sign out everywhere", and the lockout.

```bash
cd frontend && npm run build && cd ..
source backend/.venv/bin/activate
python e2e/start_test_server.py        # embedded PostgreSQL + migrations + seed, prints the URL
# second terminal
cd e2e && npm install && npx playwright install chromium
E2E_BASE_URL=http://127.0.0.1:8010 node full_flow.mjs
```

## Deployment

See `DEPLOY.md`.
