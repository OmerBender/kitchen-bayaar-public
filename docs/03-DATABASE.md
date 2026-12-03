# PostgreSQL schema and migrations

## Tables
- `branches`: id, code UNIQUE, display_name, active, created_at. Seed ROSH_HAAYIN and RAMAT_HASHARON.
- `users`: id, username UNIQUE, password_hash, role ENUM-like CHECK (SUPPLIER/CUSTOMER), branch_id nullable FK, active, created_at, password_changed_at nullable (migration 0007; every session created before it is invalid), last_login_at nullable (informational). CUSTOMER requires branch_id; SUPPLIER has NULL branch_id. Seed 3 users securely from env/admin setup, never commit default passwords. Passwords are changed only through `AuthService.change_password` (kitchen UI or `python -m app.accounts`), which also revokes every session of that user in the same transaction.
- `products`: id, name, category (SANDWICH = כריכים / SALAD = סלטים / SIDE = תוספות ורטבים לסלט / EVENING = מנות ערב וקינוחים; display order as listed; migration 0006), active, created_at, updated_at. Quantity unit is always UNIT for MVP (a volume such as "(2 ליטר)" is part of the product name). Products are never deleted, only deactivated. The real initial catalog (22 products) is `backend/seed/catalog.json`.
- `product_requests`: id, branch_id FK, requested_by FK, name, category, status (PENDING/APPROVED/REJECTED), resolved_product_id nullable FK, created_at, reviewed_at, reviewed_by.
- `orders`: id, branch_id FK, created_by FK, status, customer_notes, kitchen_notes, submitted_at, preparation_started_at, finalized_at, received_at, finalized_by FK nullable, rejection_reason nullable, idempotency_key nullable, created_at, updated_at, version integer. UNIQUE(branch_id, idempotency_key): a repeated submission with the same key returns the existing order instead of creating a second one.
- `sessions`: id, token_hash UNIQUE (SHA-256 of the opaque cookie token; the token itself is never stored), user_id FK, csrf_token, created_at, last_seen_at, expires_at (absolute lifetime: 12 h for a normal login, 30 days with "remember me"), revoked_at nullable, user_agent, ip_address, persistent (migration 0007; true = "remember me"). A session is valid when revoked_at IS NULL, now() < expires_at, created_at >= the user's password_changed_at (if any) and — for a non-persistent session only — now() - last_seen_at < idle timeout. last_seen_at is not advanced by requests marked `X-Background: 1` (automatic refreshes of an unattended screen). Logout sets revoked_at (also for persistent sessions); a password change revokes all of the user's sessions; expired rows are purged periodically.
- `order_items`: id, order_id FK, product_id nullable FK, product_request_id nullable FK, product_name_snapshot, category_snapshot, requested_quantity INTEGER CHECK >0, supplied_quantity INTEGER nullable CHECK >=0, change_reason nullable, sort_order. Require one product reference type; for proposal-only item use product_request_id. Snapshot is immutable after submission.
- `order_events`: id, order_id FK, actor_id FK, event_type, old_status, new_status, payload JSONB, created_at. Audit changes to supplied quantities and finalization.
- `delivery_receipts`: id, order_id UNIQUE FK, receiver_name, signature_storage_key, signed_at, recorded_by FK, signature_sha256. A receipt is immutable; one per order.
- `documents`: id, order_id FK, kind (WORK_LIST/DELIVERY_NOTE/SIGNED_RECEIPT), revision, storage_key, sha256, generated_by FK, generated_at. UNIQUE(order_id,kind,revision).

## Constraints/indexes
- FK indexes and `orders(branch_id,submitted_at)`, `orders(status,submitted_at)`, `order_items(product_id)`, `order_events(order_id,created_at)`.
- `order_items`: positive requested quantity, nonnegative supplied; unique order_id/product_id is optional because duplicates may be consolidated in service layer.
- Status enum/CHECK; branch_id must not be null on orders.
- Use DB transaction + row lock (`SELECT ... FOR UPDATE`) when finalizing and receiving.
- `requested_quantity` and `supplied_quantity` are separate columns and are never merged or overwritten into one another.
- Preserve historic product names and categories even if catalog changes.
- Prevent physical deletion of historical orders/products; use inactive flags or retention policy.

## Database guards (PL/pgSQL triggers, dedicated migration)
- `orders`: only these status transitions are legal: DRAFT->SUBMITTED, SUBMITTED->PREPARING, SUBMITTED->REJECTED, PREPARING->REJECTED, PREPARING->READY, READY->RECEIVED. Everything else (including READY->READY, i.e. repeated finalization) raises an error.
- Once an order is READY, RECEIVED or REJECTED, `branch_id`, `submitted_at`, `preparation_started_at`, `finalized_at` and `finalized_by` cannot change. `received_at` may be set once, on READY->RECEIVED.
- Moving to READY requires every item to have a non-null `supplied_quantity`.
- `order_items`: inserts, updates and deletes are rejected when the parent order is READY, RECEIVED or REJECTED. `requested_quantity`, product reference and snapshots cannot change once the order is no longer DRAFT.
- Finalization (status, `finalized_at`, `finalized_by`, `version`, item quantities and the `order_events` row) is a single transaction under `SELECT ... FOR UPDATE`.


## Analytics semantics (see 08-ANALYTICS.md)
- An order is analytics-eligible if and only if `status IN ('READY','RECEIVED')` (equivalently `finalized_at IS NOT NULL`).
- Measures over eligible orders: requested units = SUM(requested_quantity); supplied units = SUM(supplied_quantity); shortage units = SUM(GREATEST(requested_quantity - supplied_quantity, 0)); fulfillment rate = SUM(supplied) / SUM(requested), 0 when the denominator is 0.
- Date filters and buckets use `orders.finalized_at` only. SUBMITTED, PREPARING, REJECTED (and any future cancelled) orders are excluded from every measure, including requested units.
- RECEIVED does not create a second contribution; `received_at` is never used for bucketing.
- Analytics are computed on demand with SQL aggregates; no counter columns or summary tables.
- Never sum quantities across different products when interpreting a single-product trend; total units across all products is allowed because all are UNIT.

## Migrations
Create one initial Alembic migration with all tables and constraints, a second migration for the database guard triggers, a third for `sessions` and `orders.idempotency_key`, plus a separate idempotent seed command for branches/users and optionally sample catalog. Provide rollback path and migration tests.
