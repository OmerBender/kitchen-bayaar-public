# Product Requirements (source of truth)

## Business
One business operates a central kitchen that prepares sandwiches (and potentially salads) for two branches: Rosh HaAyin and Ramat HaSharon. This is internal supply, not a multi-vendor marketplace, and not an ecommerce checkout.

## Users
- SUPPLIER: central kitchen, can view and process both branches' orders, manage catalog, approve product proposals, download work/delivery PDFs, view analytics.
- CUSTOMER: one account per branch, can view catalog, propose products, create and submit orders, track own orders, see finalized quantities, acknowledge delivery with receiver name + drawn signature.
- Analytics, charts and statistics are a kitchen-only capability. Customers never see them.
- No self-registration, pricing, billing, inventory raw-material management, payments, messaging integration or external notifications in MVP.

## Customer flow
1. Sign in with username/password.
2. Browse/search a fixed catalog, organized by sandwich and optional salad categories.
3. Add/subtract integer unit quantities (also allow direct numeric entry); add a new product suggestion if absent.
4. Review order summary and add free-text notes.
5. Explicitly confirm submission; order appears for kitchen.
6. See status and any kitchen-adjusted quantities in-app.
7. On physical delivery, enter receiver's full name, draw signature, confirm receipt; see downloadable delivery note.

## Kitchen flow
1. Sign in; view incoming orders by branch/date/status.
2. Open an order; generate/print preparation work-list PDF.
3. Start preparation; adjust supplied quantities for shortages/changes (0 allowed); capture optional change reasons.
4. Finalize the entire order once; all line quantities become authoritative supplied quantities. No per-line approval.
5. Branch sees finalized order and differences in-app.
6. Produce final delivery-note PDF; track whether branch has acknowledged receipt.
7. View reports/graphs by product, branch and date range (kitchen only). Reports reflect only finalized orders: requested vs supplied units, shortages and fulfillment rate, dated by the kitchen's approval time (see `08-ANALYTICS.md`).

## Statuses
DRAFT (optional persisted draft) -> SUBMITTED -> PREPARING -> READY -> RECEIVED.
SUBMITTED or PREPARING may transition to REJECTED with a mandatory reason, as long as the order has not been finalized (decision 2026-11-01). A rejected order never contributes to analytics. Optional cancellation before PREPARING requires explicit policy; do not add until agreed.
READY means kitchen finalized; RECEIVED means branch entered receiver name and signature. No changes to finalized line quantities in MVP.

## Key edge cases
- Product suggestions may be used in an order without being added to the permanent catalog; retain item name/category snapshot.
- Existing catalog products may be deactivated, but historic orders must still display correctly.
- Branch must not see other branch's orders, signatures, or analytics.
- Two concurrent finalization attempts must not duplicate history or cause lost updates.
- A rejected order cannot be received or finalized.
- Distinguish order submission, kitchen finalization and branch receipt timestamps.
- Analytics contribution happens exactly once, at kitchen finalization (READY). SUBMITTED, PREPARING and REJECTED orders never contribute; receipt (RECEIVED) adds nothing.
- Finalized supplied quantities cannot be modified or re-finalized.

## Acceptance criteria
- Both branches can independently submit orders with integer quantities and notes.
- Kitchen sees both orders and can generate a preparation PDF.
- Kitchen can edit supplied quantities and finalize entire order once.
- Each branch sees changes and can confirm receipt with typed name and drawn signature.
- Supplier-only analytics report accurate time series by product and branch for finalized orders only: requested, supplied, shortage and fulfillment rate, dated by the kitchen's finalization timestamp.
- No analytics or chart is reachable by customers in the UI or the API.
- All flows work after app restart, with persistent PostgreSQL data.

## Login and localization acceptance criteria
- Two separately branded Hebrew login experiences: branch login (for Rosh HaAyin and Ramat HaSharon) and kitchen login (supplier). Each account has its own username and password.
- Branch A cannot access branch B data; neither branch can access kitchen screens, documents for the other branch, or analytics. Kitchen has access to both branches.
- UI, PDF reports, delivery notes, receipts and customer-facing error messages are Hebrew and right-to-left.
