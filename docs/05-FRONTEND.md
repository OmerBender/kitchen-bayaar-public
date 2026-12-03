# React frontend UX

## Global
- Hebrew RTL UI; accessible controls and responsive design for phones/tablets/desktop.
- Two login pages (`/login/branch`, `/login/kitchen`) calling the matching backend login route; route based on `/auth/me`, never rely on client-side role checks alone. Send `X-CSRF-Token` on every mutating request.
- Server API client with cookie credentials, CSRF support, loading/error/empty states.

## Customer pages
1. Login.
2. Catalog/order builder: the four categories (כריכים, סלטים, תוספות ורטבים לסלט, מנות ערב וקינוחים) in that order, search, per-product + / - and direct integer quantity input; clear zero quantities. Add proposed product via modal with name/category, then include it in order.
3. Order summary: item list, quantities, notes, explicit confirm and submit; disable double submit.
4. My orders: status timeline, submitted quantities, finalized quantities and highlighted shortages/changes; no visibility of other branch.
6. Customer pages contain NO analytics, charts, statistics or dashboards. Showing one's own order's requested-vs-final quantities (page 4) is order detail, not analytics.
5. Receipt: when READY, enter receiver full name, draw signature on touch/mouse canvas, preview and confirm; immutable after submission. Download delivery note/receipt PDF.

## Supplier pages
1. Dashboard: incoming/active/ready/received orders by branch and date.
2. Order details: print work-list PDF; mark PREPARING; editable supplied quantities for each line; highlight differences and require explicit finalization confirmation.
3. Product management and proposed-product review.
4. Analytics (the only place charts exist), two views selectable at the top: "ניתוח לפי זמן" and "ניתוח לפי מוצר" (horizontal bar ranking by supplied units with exact values, summary cards, sort desc/asc, search incl. inactive, zero-supplied products listed separately). Time view: filters in one row (branch: both / ראש העין / רמת השרון; view: days-in-month with month+year pickers, or months-in-year with a year picker; product search including inactive products); numeric summary tiles above the chart; bar chart of supplied units (requested shown as a comparison) with exact values on hover / tap; shortage chart; per-product table; CSV export. Finalized orders only, by `finalized_at` in Asia/Jerusalem; days or months without finalized orders show 0.
5. Document downloads.

## UI rules
- Charts and analytics components live only under `/kitchen/*`; the branch bundle/routes must not import them and `/branch/*` never links to analytics.
- Orders still SUBMITTED/PREPARING are not shown in any chart or analytics figure. Label chart basis as "הזמנות שאושרו סופית על ידי המטבח, לפי מועד האישור".
- Default supplied quantity to requested quantity when preparation starts (backend may initialize); supplier can reduce to 0.
- Do not display per-item approve/reject buttons; only finalize the whole order.
- Status badges are descriptive; display actual timestamps in Israel timezone.
- Show notices only within the app (poll/refetch), no email/WhatsApp.
- Test keyboard access, Hebrew RTL alignment, small screen behavior, signature touch events and empty orders.

## Mandatory separate role interfaces and entry points
- `/login/branch`: Hebrew login page for the two branch accounts (each with its own credentials).
- `/login/kitchen`: separate Hebrew login page for the kitchen/supplier account.
- Both login pages carry a "זכור אותי במכשיר הזה" checkbox (unchecked by default): unchecked = normal login (12 h, ends after inactivity), checked = 30 days on this device. The hint warns against checking it on a shared device.
- `/kitchen/users` (supplier only; nav item "משתמשים"): the three accounts with last login, last password change and connected devices; "שינוי סיסמה" (modal: the manager's current password, new password twice, policy hint and Hebrew server errors inline; a self change signs the manager out and returns to `/login/kitchen?changed=1` with a notice) and "ניתוק מכל המכשירים" (confirmation modal). Branch accounts never see or reach it; the server enforces 403.
- Idle handling: GET requests made while nobody has touched the screen for a minute are sent with `X-Background: 1` (lib/activity.ts). While signed in the app re-confirms its session every 30 s and whenever the tab becomes visible, so a session ended on the server (inactivity, password change, sign-out everywhere) is noticed on every screen and the person is returned to the login page with a notice.
- Shared secure auth implementation is allowed, but visual layout, navigation and capabilities must be distinct.
- `/branch/catalog`, `/branch/orders`, `/branch/orders/:id`, `/branch/receive/:id`: customer-only pages.
- `/kitchen/dashboard`, `/kitchen/orders`, `/kitchen/orders/:id`, `/kitchen/products`, `/kitchen/analytics`, `/kitchen/reports`: supplier-only pages.
- On refresh, fetch `/auth/me` and enforce role-based route guards. Unauthorized direct URL navigation must fail.
- Use Hebrew for ALL visible labels, placeholders, buttons, confirmations, empty/error states, chart axes, legends, download labels and accessibility labels. Set `<html lang="he" dir="rtl">`.
- Test RTL mixed-direction rendering (numbers, order IDs, dates), mobile touch controls, keyboard navigation and long Hebrew product names.
