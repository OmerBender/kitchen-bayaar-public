# Order state machine and business rules

## State transitions
- Customer creates and submits: SUBMITTED (optionally DRAFT if persisted drafts are implemented).
- Kitchen starts: SUBMITTED -> PREPARING.
- Kitchen finalizes: PREPARING -> READY.
- Customer signs for delivery: READY -> RECEIVED.
- Kitchen rejects: SUBMITTED -> REJECTED or PREPARING -> REJECTED (requires reason; impossible once finalized). Rejected orders never contribute to analytics.
- READY, RECEIVED, REJECTED are terminal for MVP.

## Quantities
- `requested_quantity` is immutable after submission.
- On entering PREPARING, initialize `supplied_quantity` to `requested_quantity` if null.
- Kitchen can edit supplied quantities during PREPARING; 0 is valid for shortage. Reject negatives/fractions.
- Any change must be logged as an `ITEM_ADJUSTED` event (item, old value, new value, reason, actor, timestamp). `change_reason` is MANDATORY whenever supplied differs from requested (decision 2026-11-01); optional otherwise.
- Finalization checks every supplied quantity is populated; finalizes entire order atomically.
- Customer sees a before/after comparison after READY.

## Product suggestions
- A proposed product may appear in a submitted order. Keep its name/category snapshot even if request is rejected for catalog inclusion.
- Catalog approval is separate from order finalization. The supplier can prepare a one-off proposed product without permanently listing it.

## Receipt
- Only customer of matching branch can confirm READY order.
- Typed receiver name and hand-drawn signature are both required; record user, UTC timestamp, signature checksum and storage key.
- Receipt acknowledgment means shipment received as finalized; do not imply legal qualified electronic signature or identity verification.
- If physical delivery differs from finalized quantities, define discrepancy process in a later release rather than silently editing signed history.

## Concurrency/idempotency
- Lock order row during transitions; check expected status and version.
- Double-click submissions/finalizations/receipts must not create duplicate records. Order creation accepts an optional client-generated `idempotency_key` (UUID); UNIQUE(branch_id, idempotency_key) in the database, and a repeat returns the existing order. 409 for repeated terminal transitions.
- Use transaction for item changes, event insertion, status update and receipt metadata.

## Finalization and analytics contribution (mandatory)
- Finalization is atomic: in ONE transaction, lock the order (`SELECT ... FOR UPDATE`), check status is PREPARING and `expected_version`, verify every item has `supplied_quantity`, set status READY, `finalized_at`, `finalized_by`, increment `version`, and insert the `order_events` row. Any failure rolls back everything.
- After READY, supplied quantities, `finalized_at` and `finalized_by` are immutable. Item edits return 409. Repeated finalization returns 409 and writes nothing. The database triggers (03-DATABASE) enforce this even if service code is bypassed.
- The finalization moment is the order's one and only analytics contribution: its requested quantities, its final supplied quantities, the resulting shortage and fulfillment rate, dated `finalized_at`.
- READY->RECEIVED only sets `received_at` and creates the receipt; it never changes quantities and never creates another contribution.
- SUBMITTED, PREPARING and REJECTED orders contribute nothing. Rejected orders (and any future cancelled status) never contribute.
- Analytics are visible to the SUPPLIER only.
