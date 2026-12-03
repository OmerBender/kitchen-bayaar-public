# Testing, security and deployment

## Backend tests
- Auth success/failure, rate limiting, secure password hashes, logout, CSRF defense.
- Role/branch isolation for orders, product proposals, documents and receipts.
- State transition matrix, concurrency, double finalize, duplicate receipt.
- Quantities integer constraints, snapshot integrity, product deactivation and proposals.
- PDF rendering, protected downloads and signature validation.
- Analytics against fixture data and date boundaries, following the mandatory analytics-rule tests below.

## Frontend tests
- Catalog +/- and direct quantity entry, new-product flow, order summary and confirmation.
- Kitchen quantity differences and whole-order finalization.
- Hebrew RTL, responsive mobile, signature drawing/clear, error handling and accessibility.

## Local setup
- Docker Compose runs PostgreSQL with persistent volume.
- `.env.example` documents DB URL, session secret, cookie settings, private file storage path and seeded account names (never real passwords).
- README includes `docker compose up -d`, venv, `pip install`, `alembic upgrade head`, secure seed command, `uvicorn`, frontend install/run and test commands.

## Production readiness
- HTTPS, secure cookies, CSRF protection, restrictive CORS, security headers, auth rate limiting.
- DB migrations, scheduled encrypted backups and restore test.
- Private storage/backups for signature images and PDFs; access logs and retention policy.
- Error monitoring, health checks, structured logs without passwords/signature contents.
- Document deployment to one hosted backend, one PostgreSQL database, frontend and private document storage. No cloud provider required during local development.

## Definition of done
- Tests executed and documented, migration applied on clean DB, three seeded accounts usable, both branch flows verified, PDFs visually reviewed, unauthorized access denied, restart persistence verified.

## Required role and localization tests
- Both branch accounts can log in via the branch portal, and kitchen account via kitchen portal.
- Kitchen credentials cannot enter the branch portal, and branch credentials cannot enter the kitchen portal.
- Each branch is denied the other branch's orders, signatures, PDF downloads and records.
- Kitchen-only analytics and order finalization are forbidden to branch accounts.
- Hebrew RTL UI and Hebrew PDF snapshots are verified, including signature documents and charts.

## Required analytics-rule tests (mandatory)
- SUBMITTED and PREPARING orders do not appear in any analytics measure (including requested units).
- A READY order appears with its requested units, final supplied units, shortage and fulfillment rate.
- A finalized order is counted exactly once, and moving READY->RECEIVED does not change any analytics total.
- REJECTED orders never contribute.
- Filters work by product, branch, category and date range, using `finalized_at` (including an Asia/Jerusalem midnight boundary).
- Every analytics endpoint returns 401 unauthenticated and 403 for each branch account; no customer route exposes aggregates.
- Finalization is atomic (a failure leaves status, quantities and events unchanged); a second finalization is rejected with 409; two concurrent finalizations produce one event and one contribution.
- Supplied quantities of a READY/RECEIVED order cannot be modified, at API level and directly in the database (trigger).
- Database level: illegal status transitions and READY with a missing supplied quantity are rejected.

## Required authentication and session tests (phase 2)
- Branch accounts log in only via `/auth/login/branch`, the kitchen only via `/auth/login/kitchen`; the wrong portal returns the same generic 401 as a wrong password.
- Wrong password, unknown user and inactive user all return the same generic Hebrew 401.
- Session cookie is HttpOnly and SameSite; only a hash is stored; logout revokes the session (cookie reuse -> 401); absolute expiry and idle timeout are enforced.
- Mutating requests without a valid `X-CSRF-Token` return 403; GET requests do not require it.
- Login rate limiting returns 429 after the configured number of failures and recovers after the window.
- Role guards: SUPPLIER-only and CUSTOMER-only dependencies return 403 for the other role; branch scoping denies access to another branch's resources with 404/403 as specified.

## Required login-improvement tests (2026-11-02)
- Password policy: simple memorable passwords accepted; too short, containing the username, common / keyboard walks, whitespace-padded, same as the current or another account's password rejected with Hebrew messages that never contain the password; `PASSWORD_MIN_LENGTH` configurable, never below 6.
- Lockout: the budget is enforced per username and per IP; lockouts escalate (5 → 10 → 15 min, capped) and reset after a quiet period or a successful login; attempts during a lockout neither succeed nor extend it; the right password is also refused while locked; the 429 message says how long to wait and carries `Retry-After`; memory stays bounded under many distinct keys.
- Sessions: a normal login's cookie and session last 12 h and end after the idle timeout; a "remember me" login lasts 30 days with no idle timeout but still expires; `X-Background: 1` requests are served but never advance `last_seen_at` and can never extend a session; logout revokes a remembered session; `last_login_at` is recorded.
- Password change: every session of the target account is revoked (other accounts untouched) and the manager's own session when changing their own; sessions created before `password_changed_at` are rejected even if a revoke was missed; orders, receipts and documents are unchanged; the seed's `--reset-passwords` behaves the same.
- User management routes: 401 unauthenticated, 403 for both branch accounts on every route, CSRF required on mutations; wrong `current_password` -> 403 and rate-limited; policy violations -> 422 with a Hebrew reason; unknown user -> 404; the list never contains hashes or secrets.
- Server CLI: `set-password` reads the password from the prompt (twice) or `--password-stdin`, never from an argument; mismatch changes nothing; the same policy applies; `list` shows no secrets; `revoke-sessions` works.
- Deployment safety: a start-up seed never re-validates or changes the password of an account that already exists; empty `SEED_*_PASSWORD` counts as not configured; `docker-compose.prod.yml` keeps those variables optional.
- End to end (Playwright): remember-me cookie lifetimes, logout of a remembered session, branch 403 on the users page, password change from the UI (re-auth, policy errors, the branch signed out everywhere and the old password refused), self change, sign-out everywhere, lockout with the right password refused.

## Required analytics tests (phase 6)
- 401 unauthenticated and 403 for both branch accounts on every `/analytics/*` route; 200 for the kitchen.
- Only READY/RECEIVED orders are counted; SUBMITTED, PREPARING and REJECTED are excluded from every measure.
- READY -> RECEIVED does not change any number (counted once).
- Measures: requested, supplied, shortage = max(requested - supplied, 0) per item, fulfillment rate, order count; zero supplied; over-supply.
- Filters: branch alone, product alone (active, inactive, proposal), category, and all combined.
- Month view has exactly the month's number of days, year view exactly 12 months, with zero-filled buckets; an order finalized at 23:30 Asia/Jerusalem on the last day of a month lands in that month, not the next (UTC would differ).
- Product options include inactive products and proposals.
- CSV export reflects the same filters.
- Product ranking: sorted by supplied units desc/asc with name tie-break; `top`/`bottom` include all tied products with tie flags; zero-supplied products appear only in `not_supplied` (never as bottom); search matches inactive products; branch and period filters apply to cards, ranking and zero list alike.
