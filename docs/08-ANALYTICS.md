# Supplier analytics and reports

## Access (mandatory)
- Analytics and charts are visible ONLY to the kitchen/supplier user. Customers have no analytics, charts, statistical dashboards or analytics endpoints.
- Authorization is enforced on the backend for every analytics route (401 unauthenticated, 403 customer). Hiding menu items is not authorization.

## Contribution rule (mandatory)
- Only orders finalized by the kitchen (status READY or RECEIVED) contribute. SUBMITTED (pending), PREPARING, REJECTED and any future cancelled orders contribute nothing to any measure.
- Each finalized order is counted exactly once. The receipt step (RECEIVED, receiver name, signature) does not add a second contribution.
- Date filters and time buckets use the kitchen's final approval timestamp `orders.finalized_at`, grouped in Asia/Jerusalem. `submitted_at`/`received_at` are never a date basis.
- Computed with SQL aggregates over finalized order records; no counters or summary tables.

## Measures (all over finalized orders only)
- Requested units: SUM(requested_quantity).
- Supplied units: SUM(supplied_quantity).
- Shortage units: SUM(GREATEST(requested_quantity - supplied_quantity, 0)).
- Fulfillment rate: SUM(supplied_quantity) / SUM(requested_quantity); 0 when the denominator is 0. Over-supply (supplied > requested) is allowed and may push the rate above 1; report it as is and never clamp silently.
- Finalized order count.
- Top sandwiches, optionally salads, by requested or supplied units.

## Not part of analytics
- Demand of pending/preparing orders, received units as a separate measure, order count by status. Order lists by status are operational views on the kitchen dashboard, not analytics.

## Filters and views (product-owner decision 2026-11-01)
- Branch: ראש העין only, רמת השרון only, or both together (default).
- Time view: days in a month (pick month + year; every day of the month shown) or months in a year (pick year; all 12 months shown). Buckets without finalized orders show 0.
- Product: search and pick any product, including products that are inactive today and one-off proposals; the historical name snapshot keeps old orders attributed correctly.
- All filters combine (e.g. כריך טונה + ראש העין + days of November 2026).
- Exact units are shown on the chart where space allows, and always in the hover tooltip / tap detail on phones. Never round units.
- A numeric summary (requested, supplied, shortage, fulfillment rate, finalized orders) sits above the charts and follows the filters.

## Product analysis view (product-owner addition 2026-11-01)
- The reports screen has two views: analysis by time (the day/month charts) and analysis by product.
- Analysis by product ranks every product by units actually supplied in the selected month or year, for one branch or both, as a horizontal bar chart with the exact units beside each bar, plus a sortable (desc/asc) list with search by name including inactive products.
- Summary cards: most-supplied product, least-supplied product among those supplied at least once, total units supplied, number of distinct products supplied. Ties for first or last place show all tied products and say so.
- Products with zero supplied units in the period are listed separately (ordered but not supplied vs. not ordered) so they are never mistaken for the least-sold product.
- All filters combine and drive the cards, the chart and the list.

## Rules
- All products counted in integer units; no kilograms or mixed measurement conversions.
- Boundary semantics: a day/month starts at 00:00 Asia/Jerusalem; an order falls into the bucket of its `finalized_at`.
- CSV export uses the same filters and definitions as the dashboard.
- Label every chart with its basis: finalized orders, by kitchen approval date, and name the measure shown.

## Test cases
- SUBMITTED and PREPARING orders excluded from all four measures; READY included; RECEIVED counted once (no change after receipt); REJECTED excluded; zero supplied -> shortage equals requested; over-supply; zero-denominator fulfillment rate; branch, product, category and date filters on `finalized_at`; Asia/Jerusalem day boundary; empty period; customer gets 403 on every analytics route; finalized quantities cannot change; repeated finalization rejected.

## Hebrew reporting UI
- All chart titles, labels, legends, filters, tooltips and PDF/export report headings must be Hebrew and RTL-aware.
- Display Israeli-style dates and keep numbers readable within RTL layout.
