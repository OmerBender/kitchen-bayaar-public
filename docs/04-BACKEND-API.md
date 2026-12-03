# FastAPI API contract

All paths below have `/api/v1` prefix. JSON unless returning PDF or signature upload. Require authentication except login/health. Return consistent validation errors; 401 unauthenticated, 403 forbidden, 404 absent/not visible, 409 invalid transition/concurrency conflict.

## Authentication
- Two login routes sharing one authentication service: POST `/auth/login/branch` (CUSTOMER accounts only) and POST `/auth/login/kitchen` (SUPPLIER account only). Body `{username,password,remember?}` (`remember` = "זכור אותי", default false). A valid account of the other role gets the same generic Hebrew 401 as a wrong password (no account enumeration). Success returns the `/auth/me` payload plus the CSRF token.
- Session: opaque random token in an HttpOnly, SameSite=Lax cookie; Secure except on localhost; only its SHA-256 hash is stored in `sessions`. A normal login lasts at most `SESSION_ABSOLUTE_HOURS` (12) and ends after `SESSION_IDLE_MINUTES` (120) without user activity; a `remember` login lasts `SESSION_REMEMBER_DAYS` (30) on that device with no idle timeout (cookie Max-Age matches). Requests carrying `X-Background: 1` (automatic refreshes while nobody touches the screen) are served but do not count as activity. Logging in again creates a new session; old sessions of the user may remain until they expire, are revoked by logout, by a password change, or by the kitchen's "sign out everywhere".
- POST `/auth/logout` revokes the current session on the server — a `remember` session too — and clears the cookie (always 204, CSRF required).
- GET `/auth/me` -> id, username, role, branch (id, code, display_name) or null, csrf_token, remembered.
- CSRF: every cookie-authenticated mutating request (POST/PATCH/PUT/DELETE except the login routes) must carry the session's CSRF token in header `X-CSRF-Token`; mismatch -> 403 `csrf_invalid`.
- Rate limiting of login attempts per username and per client IP: after `LOGIN_MAX_ATTEMPTS` (5) failures within `LOGIN_WINDOW_SECONDS` (300) the key is locked for the window, doubling on every repeated lockout up to `LOGIN_LOCKOUT_MAX_SECONDS` (900); while locked every attempt (the right password included) -> 429 `too_many_attempts` with a Hebrew message naming the wait and a `Retry-After` header, without revealing whether the account exists. Attempts during a lockout do not extend it; a successful login resets the key.
- Password policy (one implementation, `app/core/passwords.py`, product decision 2026-11-02): simple, memorable passwords are allowed. Rules: at least `PASSWORD_MIN_LENGTH` (8, never below 6) and at most 128 characters, no leading/trailing whitespace, must not contain the username, not a common password / keyboard walk / single repeated character, different from the account's current password and from every other account's password. Violations -> 422 `password_rejected` with a Hebrew message that never echoes the password.

## User management (supplier only; 401 unauthenticated, 403 for branch accounts, CSRF on mutations)
- GET `/admin/users` -> the three accounts: id, username, role, branch, active, created_at, last_login_at, password_changed_at, active_sessions. Never any hash or secret.
- GET `/admin/password-policy` -> `{min_length, hint}` for the form.
- POST `/admin/users/{id}/password` `{current_password,new_password}`: `current_password` is the signed-in manager's own password (re-authentication; a mismatch -> 403 `reauth_failed` and counts against the login rate limit). On success the hash is replaced, `password_changed_at` set and every session of that account revoked in one transaction -> `{user_id, sessions_revoked, self_changed}`. When the manager changes their own password the current session is revoked too and the cookie cleared (`self_changed: true`).
- POST `/admin/users/{id}/sessions/revoke` -> `{user_id, sessions_revoked}`: signs the account out of every device without changing the password; the manager's own current session is kept when they do this for themselves.
- No create/delete: exactly three accounts. Server CLI without a browser session: `python -m app.accounts list | set-password <username> | revoke-sessions <username>` (password prompted, hidden; same policy and the same revoke-all behaviour).
- No signup route. Argon2id for password hashing; inactive accounts cannot log in.

## Catalog and proposals
- GET `/products?category=&search=&active=` authenticated. Customers always get active products only; the supplier may pass `active=false` or `active=all`.
- POST `/products` `{name,category}` and PATCH `/products/{id}` `{name?,category?,active?}` supplier only. An active product with the same name (case-insensitive) -> 409 `product_name_exists`. Products are never deleted; deactivate instead.
- POST `/product-requests` customer only; `{name,category}`.
- GET `/product-requests` supplier all, customer own branch only.
- POST `/product-requests/{id}/approve` `{product_id?}` supplier only; without `product_id` a new active catalog product is created from the request, with it the request is linked to that existing product. POST `/product-requests/{id}/reject` supplier only. Both only while PENDING (409 otherwise). Order items that referenced the request keep their snapshot either way.

## Orders
- POST `/orders` customer; `{items:[{product_id?,product_request_id?,new_product?:{name,category},quantity}],notes?,idempotency_key?}`; exactly one reference per item. `new_product` creates a PENDING product request for the branch inside the same transaction and uses it as the item reference. Rejected: inactive/unknown product (422 `product_inactive`/`product_not_found`), a product request of another branch or a REJECTED one (404 / 422 `product_request_rejected`), the same product or request twice (422 `duplicate_item`), non-positive quantity, empty item list. Atomically validate and submit (status SUBMITTED, `submitted_at`, event `ORDER_SUBMITTED`); 201 on creation. If `idempotency_key` repeats an existing order of the same branch, return that order (200) instead of creating another. Derive branch from authenticated user. Snapshot names/categories server-side. Return id/status/items.
- GET `/orders?status=&from=&to=&page=` supplier sees all; customer sees own branch.
- GET `/orders/{id}` authorized detail, requested and supplied quantities, events relevant to viewer.
- POST `/orders/{id}/start` supplier only; SUBMITTED -> PREPARING. Initialises every `supplied_quantity` to `requested_quantity`, writes `PREPARATION_STARTED`, increments `version`. Any other status -> 409 `invalid_status`.
- PATCH `/orders/{id}/items` supplier only while PREPARING (409 `invalid_status` otherwise; finalized quantities are immutable); `{items:[{item_id,supplied_quantity,change_reason?}],expected_version,kitchen_notes?}`. All items in one transaction under row lock; `expected_version` mismatch -> 409 `version_conflict`; `change_reason` required when `supplied_quantity != requested_quantity` (422 `change_reason_required`); unknown/foreign item id -> 422 `item_not_in_order`; duplicate item id -> 422. Writes one `ITEM_ADJUSTED` event per changed item with old/new/reason. Does not alter requested quantities.
- POST `/orders/{id}/finalize` supplier only; `{expected_version?}`; PREPARING -> READY. Validate supplied quantity is set for every item, atomically lock order, write event and timestamps. No per-line approvals. Runs in ONE transaction (order row locked, status/version checked, `finalized_at`/`finalized_by` set, version incremented, audit event written). A second finalize returns 409 and changes nothing; see `06-ORDER-WORKFLOW.md`.
- POST `/orders/{id}/reject` supplier only while SUBMITTED or PREPARING (not finalized); reason required -> REJECTED. 409 for READY/RECEIVED/REJECTED.
- POST `/orders/{id}/receive` customer for own branch, READY -> RECEIVED; receiver_name and signature data/upload; validate signature, store privately, write immutable receipt atomically. Duplicate receive -> 409.

## Documents
- GET `/orders/{id}/work-pdf` supplier only, available after submission.
- GET `/orders/{id}/delivery-pdf` supplier or owning customer, only READY/RECEIVED.
- GET `/orders/{id}/receipt-pdf` supplier or owning customer, only RECEIVED.

## Analytics (supplier only)
- Every route under `/analytics/*` depends on the SUPPLIER role check on the backend: 401 unauthenticated, 403 for any customer (including requests for their own branch). There are no customer-facing analytics endpoints, and customer order responses carry no aggregate statistics.
- Data source: finalized orders only (READY/RECEIVED). Date basis: `orders.finalized_at` converted to Asia/Jerusalem. SUBMITTED, PREPARING and REJECTED orders never appear in any measure; receipt adds nothing (an order is counted once whether READY or RECEIVED).
- Measures, returned together everywhere: `requested_units`, `supplied_units`, `shortage_units` = SUM(GREATEST(requested - supplied, 0)), `fulfillment_rate` = supplied / requested (null when requested is 0), `order_count`. Units are exact integers, never rounded.
- Common filters (all combine): `branch_id` (omit = both branches), `product_id` (any catalog product, active or inactive) or `product_request_id` (a proposal supplied as a one-off), `category`.
- Time view, one of:
  - `view=month&year=YYYY&month=M` -> one bucket per calendar day of that month (1..28/29/30/31), Asia/Jerusalem;
  - `view=year&year=YYYY` -> one bucket per month (1..12).
  Every bucket is present, zero-filled when nothing was finalized in it.
- GET `/analytics/summary?view=&year=&month=&branch_id=&product_id=&product_request_id=&category=` -> the five measures for the whole period.
- GET `/analytics/timeseries?...same...` -> `{view, year, month?, timezone:"Asia/Jerusalem", unit:"UNIT", date_basis:"finalized_at", buckets:[{key, label, requested_units, supplied_units, shortage_units, fulfillment_rate, order_count}]}`.
- GET `/analytics/products?...same...` -> per-product rows (name snapshot, product_id / product_request_id, category, active flag, the five measures), sorted by supplied units desc. Includes products that are inactive today and one-off proposals.
- GET `/analytics/product-options` -> every product ever orderable (active and inactive) plus proposals that appear in finalized orders, for the filter control.
- GET `/analytics/products-ranking?view=&year=&month=&branch_id=&search=&sort=desc|asc` (product-owner addition 2026-11-01) -> ranking of products by units actually supplied in the period: `{summary:{total_supplied_units, distinct_products, top:[...], bottom:[...], top_tied, bottom_tied}, supplied:[ProductRow...], not_supplied:[{..., reason: "ordered_not_supplied"|"not_ordered"}]}`. `supplied` holds only products with supplied_units > 0, sorted by `sort` (ties by name). `bottom` is the minimum among products supplied at least once; products with zero supplied units are listed separately in `not_supplied` and never count as "least supplied". `top`/`bottom` contain every product sharing the extreme value, with the `*_tied` flags. `search` is a case-insensitive substring on the name (inactive products and proposals included). Measures from `supplied_quantity` of READY/RECEIVED orders only, by `finalized_at` in Asia/Jerusalem.
- GET `/analytics/export?...same...&format=csv` -> the timeseries and product rows as UTF-8 CSV with the same filters and definitions.
- Validate year (2020..2100) and month (1..12); unknown product/branch -> 404.

## API implementation quality
Use Pydantic models, dependency-based role checks, service functions, transactions, pagination and deterministic ordering. Write OpenAPI examples and integration tests for every transition and authorization boundary.

## Authentication and role routing contract
- One authentication backend for three distinct user accounts; role is assigned server-side and must not be client-selectable.
- `GET /auth/me` returns user ID, role and branch ID (null for kitchen) for post-login routing.
- Reject mismatched role login portal access with a generic Hebrew error (do not disclose account existence), or route only after successful verification according to the agreed UX; use the former by default.
- Guard `/kitchen/*` API operations with SUPPLIER role; `/branch/*` operations with CUSTOMER role and branch ownership checks. Use 401 for unauthenticated and 403 for forbidden access.
- All client-facing error messages must be localized to Hebrew, with stable machine-readable error codes.
