# Frontend — React + TypeScript (Vite)

Hebrew, RTL, mobile-first UI for the Kitchen Order System. The default build talks to the real
FastAPI backend (`/api/v1`, cookie session + CSRF). `VITE_API_MODE=mock` selects the in-browser
prototype with sample data (used by `build:single` for design reviews); the demo-accounts box on
the login page exists only in that mode.

## Run locally

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173 — proxies /api to http://localhost:8000 (run the API too)
npm run build        # production bundle in dist/ (served by the API when FRONTEND_DIST is set)
npm run build:single # self-contained mock prototype in dist-single/ (VITE_API_MODE=mock, hash router)
npm run build:artifact # build:single + scripts/make-artifact.mjs -> dist-single/artifact.html (the review page)
npm run check:artifact # renders artifact.html in headless Chromium (desktop + phone) and verifies the CSS applied
npm run typecheck
npm test             # Vitest: HttpApiClient (CSRF, 401 handling, error mapping, retries)
```

Requires Node 18+. Environment (`.env`, all optional): `VITE_API_MODE` (`http` default | `mock`),
`VITE_API_BASE` (default `/api/v1`), `VITE_ROUTER` (`browser` default | `hash`), `VITE_FONT_LINK`
(Heebo is self-hosted from `public/fonts`; the single-file build points it at Google Fonts).

## The review prototype (artifact)

`dist-single/artifact.html` is what gets published for design reviews. Always produce it with
`npm run build:artifact` and verify it with `npm run check:artifact` (needs Playwright from `../e2e`).
Background: vite-plugin-singlefile inlines the stylesheet as `<style rel="stylesheet" crossorigin>`;
an earlier ad-hoc extraction matched only a bare `<style>` tag, dropped the whole stylesheet, and a
version of the prototype was published unstyled. `make-artifact.mjs` refuses to write a page without
its CSS, and `check-artifact.mjs` fails if the rendered page is not styled.

## Structure (built to be reused as-is in phase 7)

```
src/
  api/
    types.ts            mirrors backend/app/schemas (UserRole, Product, OrderDetail, ...)
    client.ts           ApiClient interface — the single seam between UI and server
    mock/seed.ts        sample data: 2 branches, 3 users, the real 22-product catalog (+1 inactive),
                        ~75 days of orders in every status
    mock/mockClient.ts  in-memory implementation with the backend's rules (status machine,
                        branch isolation, mandatory change reasons, idempotency)
    http/httpClient.ts  HttpApiClient: fetch + same-origin cookie + X-CSRF-Token, Hebrew ApiError,
                        session-lost signal (401), one automatic CSRF refresh-and-retry
    index.ts            selects the client from VITE_API_MODE; POLL_MS for cross-device refresh
  auth/AuthContext.tsx  current user (from /auth/me), route guards read it
  i18n/he.ts            every user-visible string
  lib/format.ts         Israel-time formatting (dd/MM/yyyy HH:mm)
  styles/tokens.css     design tokens (colours, type, radii), light + dark
  styles/global.css     shell, primitives (buttons, badges, cards, stepper, modal, toast, tables)
  components/ui/        Button, StatusBadge, Card, Field, Modal, Stepper, Toast, Empty/Loading
  app/App.tsx           router (BrowserRouter; HashRouter when VITE_ROUTER=hash) + providers
  app/Shell.tsx         role-specific chrome + client-side guard (server enforces the real rule)
  features/
    catalog/            CatalogPage (+/− steppers, search, categories, inline product suggestion),
                        useOrderDraft (the live order summary), bottom sheet on phones
    orders/             BranchOrdersPage, BranchOrderPage, OrderItemsTable, OrderTimeline
    receive/            ReceivePage + SignaturePad (pointer events, exports PNG data URL)
    kitchen/            KitchenDashboard (KPIs, branch/status filters, queue),
                        KitchenOrderPage (start, supplied-quantity editor with mandatory reasons,
                        kitchen notes, finalize/reject confirmations, audit log), ProductsPage
                        (catalog + branch suggestions)
    analytics/          AnalyticsPage with two views. By time: branch / days-in-month / months-in-year /
                        product filters, summary tiles, stacked supplied+remainder and shortage charts
                        (Recharts, exact values + tooltip + tap detail), per-product table. By product:
                        ranking by supplied units (RTL HTML bars with exact values), top/bottom cards with
                        ties, total + distinct products, sort desc/asc, search incl. inactive, zero-supplied list
    documents/          DocLink (server PDF in a new tab, or the in-app view in mock mode),
                        DocumentPage (embedded server PDF + download; print-ready view in mock mode)
  api/mock/analytics.ts same aggregation rules as the backend, over the mock orders
  pages/                PortalHome (choose portal), LoginPage (two distinct portals, demo accounts listed)
```

Routes follow `docs/05-FRONTEND.md`: `/login/branch`, `/login/kitchen`, `/branch/catalog`,
`/branch/orders`, `/branch/orders/:id`, `/branch/receive/:id`, `/kitchen/dashboard`,
`/kitchen/orders/:id`, `/kitchen/products`, `/kitchen/analytics`.

## Phase 7 — how the real wiring works

- Login posts to `/api/v1/auth/login/{branch|kitchen}`; the server sets an HttpOnly cookie
  (path `/api`) and returns the CSRF token, which stays in memory and is re-read from `/auth/me`
  after a reload. Mutations send `X-CSRF-Token`.
- Lists and open orders re-poll every 15 s (`POLL_MS`) and on window focus, so a phone and two
  desktops see each other's changes without re-login.
- A 401 on any protected call clears the user; `Shell` redirects to the portal's login page,
  which shows "ההתחברות הסתיימה".
- Document buttons open `/api/v1/orders/{id}/{work|delivery|receipt}-pdf?inline=1` — the real
  server PDF, access-checked per request.
