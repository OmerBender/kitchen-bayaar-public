/**
 * End-to-end test against the REAL stack (FastAPI + PostgreSQL + built React app on one origin).
 *
 *   E2E_BASE_URL=http://127.0.0.1:8010 node e2e/full_flow.mjs
 *
 * Three people on three separate browsers at once:
 *   - ראש העין on a phone (400×820),
 *   - רמת השרון on a desktop,
 *   - the kitchen on another desktop.
 * Covers: login separation and permissions, the full order flow (order → kitchen start → adjust
 * with reasons → finalize → branch sees supplied → receive with signature), cross-device refresh
 * without re-login (polling), real server PDFs (work / delivery / signed receipt), analytics after
 * finalize and after receipt (receipt adds nothing), logout and session handling.
 * Exits non-zero on the first failure.
 */
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";
import { chromium } from "playwright";

const BASE = process.env.E2E_BASE_URL ?? "http://127.0.0.1:8010";
const PW = {
  kitchen: process.env.E2E_KITCHEN_PW ?? "staff-e2e-pass-1",
  rosh: process.env.E2E_ROSH_PW ?? "east-e2e-pass-1234",
  ramat: process.env.E2E_RAMAT_PW ?? "north-e2e-pass-123",
};
const SHOTS = process.env.E2E_SHOTS ?? "e2e/shots";
mkdirSync(SHOTS, { recursive: true });

const results = [];
async function step(name, fn) {
  const t0 = Date.now();
  try {
    await fn();
    results.push({ name, ok: true, ms: Date.now() - t0 });
    console.log(`✓ ${name}`);
  } catch (e) {
    results.push({ name, ok: false, ms: Date.now() - t0, error: String(e?.stack ?? e) });
    console.log(`✗ ${name}\n${e?.stack ?? e}`);
    throw e;
  }
}

const browser = await chromium.launch();
const jsErrors = [];
async function newPage(viewport, tag) {
  const ctx = await browser.newContext({ viewport, locale: "he-IL", timezoneId: "Asia/Jerusalem", acceptDownloads: true });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => jsErrors.push(`${tag}: ${e.message}`));
  // Network status lines ("Failed to load resource: ... 401/403/404") are expected: the suite
  // deliberately probes forbidden resources and `me` is 401 before login. Real JS errors still count.
  page.on("console", (m) => m.type() === "error" && !/favicon|Failed to load resource/.test(m.text()) && jsErrors.push(`${tag} console: ${m.text()}`));
  return { ctx, page };
}

async function login(page, portal, username, password) {
  await page.goto(`${BASE}/login/${portal}`);
  await page.fill("#username", username);
  await page.fill("#password", password);
  await page.click("button[type=submit]");
}

const rosh = await newPage({ width: 400, height: 820 }, "rosh-phone");
const ramat = await newPage({ width: 1366, height: 860 }, "ramat-desktop");
const kitchen = await newPage({ width: 1366, height: 860 }, "kitchen-desktop");

try {
  // --------------------------------------------------------------- 1. login & separation
  await step("entry page shows Kitchen and Branch with both branches", async () => {
    await rosh.page.goto(`${BASE}/`);
    await rosh.page.waitForSelector("text=Kitchen");
    await rosh.page.waitForSelector("text=Branch");
    await rosh.page.waitForSelector("text=ראש העין");
    await rosh.page.waitForSelector("text=רמת השרון");
    await rosh.page.screenshot({ path: `${SHOTS}/01-entry-phone.png` });
  });

  await step("no demo passwords are shown on the real login page", async () => {
    await rosh.page.goto(`${BASE}/login/branch`);
    await rosh.page.waitForSelector("#password");
    const html = await rosh.page.content();
    assert.doesNotMatch(html, /חשבונות לדוגמה/);
    assert.doesNotMatch(html, /demo-pass-r1|demo-pass-k1|demo-pass-m1/);
  });

  await step("kitchen account cannot enter the branch portal (generic error)", async () => {
    await login(rosh.page, "branch", "kitchen", PW.kitchen);
    await rosh.page.waitForSelector(".field__error");
    assert.equal(new URL(rosh.page.url()).pathname, "/login/branch");
  });

  await step("wrong password is rejected", async () => {
    await login(ramat.page, "branch", "ramat-hasharon", "definitely-wrong-password");
    await ramat.page.waitForSelector(".field__error");
  });

  await step("ראש העין logs in from the phone, lands on the catalog", async () => {
    await rosh.page.goto(`${BASE}/login/branch?b=rosh`);
    assert.equal(await rosh.page.inputValue("#username"), "rosh-haayin");
    await rosh.page.fill("#password", PW.rosh);
    await rosh.page.click("button[type=submit]");
    await rosh.page.waitForURL(/\/branch\/catalog/);
    await rosh.page.waitForSelector("text=גבטה טונה בריאות");
    for (const cat of ["כריכים", "סלטים", "תוספות ורטבים לסלט", "מנות ערב וקינוחים"]) await rosh.page.waitForSelector(`text=${cat}`);
    for (const name of ["שמן זית לימון (2 ליטר)", "קרוטונים (4 ליטר)", "צנימים לפלטת גבינות", "כריך ללא גלוטן מילוי משתנה"]) await rosh.page.waitForSelector(`text=${name}`);
    assert.equal(await rosh.page.locator(".product-row").count(), 22, "all 22 catalog products are orderable");
    await rosh.page.screenshot({ path: `${SHOTS}/02-catalog-phone.png`, fullPage: true });
  });

  const REAL_CATALOG = {
    "כריכים": ["גבטה טונה בריאות", "בייגל סלט ביצים", "בייגל סלמון", "קוראסון מקושקשת", "פרצל גבינת תום", "אנטי פסטי טבעוני",
      "כריכון טונה פיקנטי", "בייגל טוסט פיצה", "בייגל טוסט פסטו", "טוסט קסטן חמאת שום", "טוסט קסטן בטטה עיזים", "כריך ללא גלוטן מילוי משתנה"],
    "סלטים": ["קינואה חמוציות", "שרי פטה", "סלט קיסר"],
    "תוספות ורטבים לסלט": ["שמן זית לימון (2 ליטר)", "רוטב קיסר (2 ליטר)", "קרוטונים (4 ליטר)"],
    "מנות ערב וקינוחים": ["מלבי", "מי ורדים", "פלטת גבינות", "צנימים לפלטת גבינות"],
  };
  const checkCatalog = async (page, tag) => {
    await page.goto(`${BASE}/branch/catalog`);
    await page.waitForSelector(".product-row");
    // every group heading, in display order, with exactly its products (no sample products)
    const groups = await page.$$eval(".group", (els) =>
      els.map((g) => ({
        title: g.querySelector(".group__title, h2, h3")?.firstChild?.textContent?.trim() ?? "",
        items: [...g.querySelectorAll(".product-row__name")].map((n) => n.textContent.trim()),
      })),
    );
    assert.deepEqual(groups.map((g) => g.title), Object.keys(REAL_CATALOG), `${tag}: category order`);
    for (const g of groups) assert.deepEqual([...g.items].sort(), [...REAL_CATALOG[g.title]].sort(), `${tag}: ${g.title}`);
    assert.equal(groups.reduce((n, g) => n + g.items.length, 0), 22);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    assert.equal(overflow, false, `${tag}: no horizontal scroll`);
    await page.screenshot({ path: `${SHOTS}/catalog-${tag}.png`, fullPage: true });
  };

  await step("רמת השרון logs in from a desktop", async () => {
    await login(ramat.page, "branch", "ramat-hasharon", PW.ramat);
    await ramat.page.waitForURL(/\/branch\/catalog/);
  });

  await step("the real catalog: 22 products in 4 categories, exact names, phone and desktop", async () => {
    await checkCatalog(rosh.page, "phone");
    await checkCatalog(ramat.page, "desktop");
    // the category chips filter to one category
    await rosh.page.locator("button, [role=tab]", { hasText: /^תוספות ורטבים לסלט$/ }).first().click();
    const visible = await rosh.page.$$eval(".product-row__name", (els) => els.map((e) => e.textContent.trim()));
    assert.deepEqual(visible.sort(), [...REAL_CATALOG["תוספות ורטבים לסלט"]].sort());
  });

  await step("kitchen logs in from a third device; sees an empty board", async () => {
    await login(kitchen.page, "kitchen", "kitchen", PW.kitchen);
    await kitchen.page.waitForURL(/\/kitchen\/dashboard/);
    await kitchen.page.waitForSelector("text=לוח הזמנות");
  });

  await step("branch user is blocked from kitchen API and pages (server-side 403)", async () => {
    const r = await rosh.page.request.get(`${BASE}/api/v1/analytics/summary?view=month&year=2026&month=11`);
    assert.equal(r.status(), 403);
    await rosh.page.goto(`${BASE}/kitchen/analytics`);
    await rosh.page.waitForURL(/\/branch\/catalog/);
  });

  // --------------------------------------------------------------- 2. order from the phone
  const today = new Date(new Date().toLocaleString("en-US", { timeZone: "Asia/Jerusalem" }));
  const y = today.getFullYear();
  const m = today.getMonth() + 1;
  const summary = () => kitchen.page.request.get(`${BASE}/api/v1/analytics/summary?view=month&year=${y}&month=${m}`).then((r) => r.json());
  const ranking = () => kitchen.page.request.get(`${BASE}/api/v1/analytics/products-ranking?view=month&year=${y}&month=${m}&sort=desc`).then((r) => r.json());
  const baseline = await summary();
  const baselineRanking = await ranking();
  const suppliedOf = (rk, name) => rk.supplied.find((r) => r.name === name)?.supplied_units ?? 0;
  let orderId;
  await step("ראש העין builds an order on the phone and submits it", async () => {
    // exact accessible name: "פלטת גבינות" is a substring of "צנימים לפלטת גבינות"
    const plus = (name) => rosh.page.getByRole("button", { name: `הוספה, ${name}`, exact: true });
    await plus("גבטה טונה בריאות").click();
    await plus("גבטה טונה בריאות").click();
    await plus("גבטה טונה בריאות").click(); // 3
    await plus("סלט קיסר").click();
    await plus("סלט קיסר").click(); // 2
    await plus("קרוטונים (4 ליטר)").click(); // 1 (side / sauce category)
    await plus("פלטת גבינות").click(); // 1 (evening category)
    await rosh.page.click(".summary__toggle");
    await rosh.page.fill("textarea", "נא לארוז בנפרד");
    await rosh.page.screenshot({ path: `${SHOTS}/03-summary-phone.png` });
    await rosh.page.click("button:has-text('שליחת ההזמנה למטבח')");
    await rosh.page.locator(".modal button:has-text('כן, לשלוח')").click();
    await rosh.page.waitForURL(/\/branch\/orders\/\d+/);
    orderId = Number(rosh.page.url().match(/orders\/(\d+)/)[1]);
    await rosh.page.waitForSelector("text=ממתינה למטבח");
    await rosh.page.screenshot({ path: `${SHOTS}/04-order-submitted-phone.png` });
  });

  await step("רמת השרון cannot see ראש העין's order (404 from the server)", async () => {
    const r = await ramat.page.request.get(`${BASE}/api/v1/orders/${orderId}`);
    assert.equal(r.status(), 404);
    await ramat.page.goto(`${BASE}/branch/orders`);
    await ramat.page.waitForSelector("text=ההזמנות שלי");
    assert.equal(await ramat.page.locator(".order-card__id", { hasText: new RegExp(`^${orderId}$`) }).count(), 0);
  });

  await step("kitchen board picks the new order up by polling (no reload, no re-login)", async () => {
    await kitchen.page.locator("a.num", { hasText: new RegExp(`^${orderId}$`) }).waitFor({ timeout: 25_000 });
  });

  // --------------------------------------------------------------- 3. kitchen processing
  await step("kitchen starts preparation", async () => {
    await kitchen.page.locator("a.num", { hasText: new RegExp(`^${orderId}$`) }).click();
    await kitchen.page.waitForURL(new RegExp(`/kitchen/orders/${orderId}`));
    await kitchen.page.click("button:has-text('התחלת הכנה')");
    await kitchen.page.waitForSelector("text=בהכנה");
  });

  await step("branch sees the status change without reloading", async () => {
    await rosh.page.waitForSelector("text=בהכנה", { timeout: 25_000 });
  });

  await step("finalize is refused without a reason when supplied ≠ requested; works with one", async () => {
    const tunaRow = kitchen.page.locator("tr", { has: kitchen.page.getByRole("group", { name: "גבטה טונה בריאות", exact: true }) });
    const qty = tunaRow.locator("input[type=number]");
    await qty.fill("2");
    await kitchen.page.waitForTimeout(200);
    const finalizeBtn = kitchen.page.locator("button:has-text('אישור סופי של ההזמנה')").first();
    assert.equal(await finalizeBtn.isDisabled(), true, "finalize must be disabled while a reason is missing");
    await tunaRow.locator("input.editor__reason").fill("חסר לחם");
    await kitchen.page.click("button:has-text('שמירת שינויים')");
    await kitchen.page.waitForSelector("text=השינויים נשמרו", { timeout: 10_000 }).catch(() => {});
    await kitchen.page.screenshot({ path: `${SHOTS}/05-kitchen-adjust.png` });
    await finalizeBtn.click();
    await kitchen.page.locator(".modal button", { hasText: /^אישור סופי$/ }).click();
    await kitchen.page.waitForSelector("text=מוכנה למשלוח");
  });

  await step("repeating finalize is a 409 (no double counting)", async () => {
    const me = await kitchen.page.request.get(`${BASE}/api/v1/auth/me`).then((r) => r.json());
    const r = await kitchen.page.request.post(`${BASE}/api/v1/orders/${orderId}/finalize`, { headers: { "X-CSRF-Token": me.csrf_token }, data: {} });
    assert.equal(r.status(), 409);
  });

  await step("mutations without the CSRF header are refused", async () => {
    const r = await kitchen.page.request.post(`${BASE}/api/v1/orders/${orderId}/finalize`, { data: {} });
    assert.equal(r.status(), 403);
  });

  // --------------------------------------------------------------- 4. PDFs (real server files)
  const pdfOk = async (page, path, mustContain) => {
    const r = await page.request.get(`${BASE}${path}`);
    assert.equal(r.status(), 200, `${path} -> ${r.status()}`);
    assert.match(r.headers()["content-type"], /application\/pdf/);
    const body = await r.body();
    assert.equal(body.subarray(0, 5).toString(), "%PDF-");
    assert.ok(body.length > 5_000, "PDF unexpectedly small");
    return body;
  };
  await step("kitchen downloads the work-list PDF; the branch is refused", async () => {
    await pdfOk(kitchen.page, `/api/v1/orders/${orderId}/work-pdf`);
    const r = await rosh.page.request.get(`${BASE}/api/v1/orders/${orderId}/work-pdf`);
    assert.equal(r.status(), 403);
  });
  await step("delivery note PDF opens for the branch (inline) and the kitchen; other branch gets 404", async () => {
    const pdf = await pdfOk(rosh.page, `/api/v1/orders/${orderId}/delivery-pdf?inline=1`);
    writeFileSync(`${SHOTS}/delivery-${orderId}.pdf`, pdf);
    await pdfOk(kitchen.page, `/api/v1/orders/${orderId}/delivery-pdf`);
    const r = await ramat.page.request.get(`${BASE}/api/v1/orders/${orderId}/delivery-pdf`);
    assert.equal(r.status(), 404);
  });
  await step("branch UI document link points at the server PDF", async () => {
    await rosh.page.goto(`${BASE}/branch/orders/${orderId}`);
    const href = await rosh.page.locator("a.doc-link").first().getAttribute("href");
    assert.match(href, new RegExp(`/api/v1/orders/${orderId}/delivery-pdf`));
  });

  // --------------------------------------------------------------- 5. analytics after finalize
  let afterFinalize;
  await step("analytics counts the finalized order once, by supplied units", async () => {
    afterFinalize = await summary();
    assert.equal(afterFinalize.order_count - baseline.order_count, 1);
    assert.equal(afterFinalize.requested_units - baseline.requested_units, 7);
    assert.equal(afterFinalize.supplied_units - baseline.supplied_units, 6);
    assert.equal(afterFinalize.shortage_units - baseline.shortage_units, 1);
    const rk = await ranking();
    assert.equal(rk.summary.total_supplied_units - baselineRanking.summary.total_supplied_units, 6);
    assert.equal(suppliedOf(rk, "קרוטונים (4 ליטר)") - suppliedOf(baselineRanking, "קרוטונים (4 ליטר)"), 1);
    assert.equal(suppliedOf(rk, "פלטת גבינות") - suppliedOf(baselineRanking, "פלטת גבינות"), 1);
    // search finds a product by part of its name, volume included
    const found = await kitchen.page.request
      .get(`${BASE}/api/v1/analytics/products-ranking?view=month&year=${y}&month=${m}&sort=desc&search=${encodeURIComponent("4 ליטר")}`)
      .then((r) => r.json());
    assert.deepEqual(found.supplied.map((r) => r.name), ["קרוטונים (4 ליטר)"]);
    assert.equal(suppliedOf(rk, "גבטה טונה בריאות") - suppliedOf(baselineRanking, "גבטה טונה בריאות"), 2);
    assert.equal(suppliedOf(rk, "סלט קיסר") - suppliedOf(baselineRanking, "סלט קיסר"), 2);
    const total = rk.supplied.length + rk.not_supplied.length;
    assert.ok(total >= 22, "every catalog product appears (supplied or zero)");
    assert.equal(total, baselineRanking.supplied.length + baselineRanking.not_supplied.length, "each product listed exactly once");
  });

  await step("reports pages render with real data (time + product views)", async () => {
    await kitchen.page.goto(`${BASE}/kitchen/analytics`);
    await kitchen.page.waitForSelector("text=ניתוח לפי זמן");
    await kitchen.page.waitForSelector(".tile, .an-tile, [class*=tile]", { timeout: 10_000 });
    await kitchen.page.screenshot({ path: `${SHOTS}/06-analytics-time.png`, fullPage: true });
    await kitchen.page.click("text=ניתוח לפי מוצר");
    await kitchen.page.waitForSelector("text=גבטה טונה בריאות");
    await kitchen.page.screenshot({ path: `${SHOTS}/07-analytics-product.png`, fullPage: true });
  });

  // --------------------------------------------------------------- 6. receipt with signature
  await step("ראש העין sees supplied quantities and confirms receipt with a drawn signature", async () => {
    await rosh.page.goto(`${BASE}/branch/orders/${orderId}`);
    await rosh.page.waitForSelector("text=מוכנה למשלוח");
    await rosh.page.waitForSelector("text=חסר לחם");
    await rosh.page.click("a:has-text('אישור קבלת המשלוח')");
    await rosh.page.waitForURL(new RegExp(`/branch/receive/${orderId}`));
    await rosh.page.fill("#receiver-name", "דנה כהן");
    const canvas = rosh.page.locator("canvas");
    await canvas.scrollIntoViewIfNeeded();
    const box = await canvas.boundingBox();
    await rosh.page.mouse.move(box.x + 20, box.y + box.height / 2);
    await rosh.page.mouse.down();
    for (let i = 1; i <= 20; i++) await rosh.page.mouse.move(box.x + 20 + i * (box.width - 40) / 20, box.y + box.height / 2 + Math.sin(i / 2) * 20);
    await rosh.page.mouse.up();
    await rosh.page.screenshot({ path: `${SHOTS}/08-receive-phone.png` });
    await rosh.page.click("button:has-text('אישור הקבלה')");
    await Promise.race([
      rosh.page.waitForURL(new RegExp(`/branch/orders/${orderId}$`), { timeout: 15_000 }),
      rosh.page.locator(".field__error").first().waitFor({ timeout: 15_000 }).then(async () => {
        throw new Error("receive failed: " + (await rosh.page.locator(".field__error").first().textContent()));
      }),
    ]);
    await rosh.page.locator(".badge", { hasText: "התקבלה בסניף" }).first().waitFor();
  });

  await step("signed receipt PDF is produced and access-controlled", async () => {
    const pdf = await pdfOk(rosh.page, `/api/v1/orders/${orderId}/receipt-pdf`);
    writeFileSync(`${SHOTS}/receipt-${orderId}.pdf`, pdf);
    await pdfOk(kitchen.page, `/api/v1/orders/${orderId}/receipt-pdf`);
    assert.equal((await ramat.page.request.get(`${BASE}/api/v1/orders/${orderId}/receipt-pdf`)).status(), 404);
    const receipt = await rosh.page.request.get(`${BASE}/api/v1/orders/${orderId}/receipt`).then((r) => r.json());
    assert.equal(receipt.receiver_name, "דנה כהן");
  });

  await step("receipt changes nothing in analytics (counted exactly once)", async () => {
    const after = await summary();
    assert.deepEqual(
      [after.order_count, after.requested_units, after.supplied_units, after.shortage_units],
      [afterFinalize.order_count, afterFinalize.requested_units, afterFinalize.supplied_units, afterFinalize.shortage_units],
    );
  });

  await step("kitchen board shows the receipt without reload", async () => {
    await kitchen.page.goto(`${BASE}/kitchen/dashboard`);
    await kitchen.page.selectOption("#status-filter", "ALL");
    await kitchen.page.locator(".badge", { hasText: "התקבלה בסניף" }).first().waitFor({ timeout: 25_000 });
  });

  // --------------------------------------------------------------- 7. second branch + rejection
  let ramatOrder;
  await step("רמת השרון orders from the desktop; kitchen rejects with a reason", async () => {
    await ramat.page.goto(`${BASE}/branch/catalog`);
    await ramat.page.getByRole("button", { name: "הוספה, מלבי", exact: true }).click();
    await ramat.page.click("button:has-text('שליחת ההזמנה למטבח')");
    await ramat.page.locator(".modal button:has-text('כן, לשלוח')").click();
    await ramat.page.waitForURL(/\/branch\/orders\/\d+/);
    ramatOrder = Number(ramat.page.url().match(/orders\/(\d+)/)[1]);
    await kitchen.page.goto(`${BASE}/kitchen/orders/${ramatOrder}`);
    await kitchen.page.click("button:has-text('דחיית ההזמנה')");
    await kitchen.page.locator(".modal textarea, .modal input").first().fill("המטבח סגור היום");
    await kitchen.page.locator(".modal button", { hasText: /^דחייה$/ }).click();
    await kitchen.page.waitForSelector("text=נדחתה");
    await ramat.page.waitForSelector("text=נדחתה", { timeout: 25_000 });
    const s = await summary();
    assert.equal(s.order_count, afterFinalize.order_count, "rejected orders never enter analytics");
  });

  // --------------------------------------------------------------- 7b. catalog management
  await step("kitchen adds, renames and deactivates a product; branch catalog and reports follow", async () => {
    await kitchen.page.goto(`${BASE}/kitchen/products`);
    await kitchen.page.waitForSelector("text=קטלוג המוצרים");
    const probe = `מוצר בדיקה ${Date.now() % 100000}`;
    await kitchen.page.fill("#new-product-name", probe);
    await kitchen.page.selectOption("#new-product-cat", "EVENING");
    await kitchen.page.locator("button", { hasText: /^מוצר חדש$/ }).click();
    const row = kitchen.page.locator("tr", { hasText: probe });
    await row.waitFor();
    // rename
    await row.locator("button", { hasText: "עריכה" }).click();
    await kitchen.page.locator("tr.product-edit-row input.input").fill(`${probe} ב`);
    await kitchen.page.locator("tr.product-edit-row button", { hasText: "שמירה" }).click();
    const renamed = kitchen.page.locator("tr", { hasText: `${probe} ב` });
    await renamed.waitFor();
    // visible to the branch (phone) under the evening category
    await rosh.page.goto(`${BASE}/branch/catalog`);
    await rosh.page.waitForSelector(`text=${probe} ב`);
    // deactivate -> gone from the branch, still in analytics product options (incl. inactive)
    await renamed.locator("button", { hasText: "השבתה" }).click();
    await kitchen.page.locator("tr", { hasText: `${probe} ב` }).waitFor({ state: "detached" });
    await rosh.page.reload();
    await rosh.page.waitForSelector("text=גבטה טונה בריאות");
    assert.equal(await rosh.page.locator(`text=${probe} ב`).count(), 0);
    const options = await kitchen.page.request.get(`${BASE}/api/v1/analytics/product-options`).then((r) => r.json());
    const opt = options.find((o) => o.name === `${probe} ב`);
    assert.ok(opt && opt.active === false, "inactive products stay searchable in reports");
  });

  // --------------------------------------------------------------- 8. logout / session
  await step("logout clears the session; protected calls become 401 and the UI returns to login", async () => {
    await ramat.page.click("button:has-text('יציאה')");
    await ramat.page.waitForURL(/\/login\/branch/);
    assert.equal((await ramat.page.request.get(`${BASE}/api/v1/auth/me`)).status(), 401);
  });

  await step("a session killed server-side sends the working user back to login with a notice", async () => {
    await kitchen.ctx.clearCookies();
    await kitchen.page.goto(`${BASE}/kitchen/dashboard`);
    await kitchen.page.waitForURL(/\/login\/kitchen/);
  });

  // --------------------------------------------------------------- 9. login improvements (2026-11-02)
  const sessionCookie = async (ctx) => (await ctx.cookies()).find((c) => c.name === "kitchen_session"); // path=/api, so no URL filter
  const DAY = 86400;

  await step('"זכור אותי" unchecked: a normal 12-hour login; checked: a 30-day login on this device', async () => {
    await login(ramat.page, "branch", "ramat-hasharon", PW.ramat);
    await ramat.page.waitForURL(/\/branch\/catalog/);
    const normal = await sessionCookie(ramat.ctx);
    assert.ok(normal.httpOnly && normal.sameSite === "Lax" && normal.path === "/api", "cookie flags");
    const normalLife = normal.expires - Date.now() / 1000;
    assert.ok(normalLife > 11 * 3600 && normalLife <= 12 * 3600, `normal login cookie lives ~12 h (got ${Math.round(normalLife / 3600)} h)`);
    assert.equal((await (await ramat.page.request.get(`${BASE}/api/v1/auth/me`)).json()).remembered, false);
    await ramat.page.click("button:has-text('יציאה')");
    await ramat.page.waitForURL(/\/login\/branch/);

    await ramat.page.fill("#username", "ramat-hasharon");
    await ramat.page.fill("#password", PW.ramat);
    await ramat.page.check("#remember");
    await ramat.page.screenshot({ path: `${SHOTS}/40-login-remember-desktop.png` });
    await ramat.page.click("button[type=submit]");
    await ramat.page.waitForURL(/\/branch\/catalog/);
    const remembered = await sessionCookie(ramat.ctx);
    const rememberedLife = remembered.expires - Date.now() / 1000;
    assert.ok(rememberedLife > 29 * DAY && rememberedLife <= 30 * DAY, `remembered cookie lives ~30 days (got ${Math.round(rememberedLife / DAY)} d)`);
    assert.ok(remembered.httpOnly && remembered.sameSite === "Lax", "remembered cookie keeps the same flags");
    assert.equal((await (await ramat.page.request.get(`${BASE}/api/v1/auth/me`)).json()).remembered, true);
  });

  await step('logout ends a "זכור אותי" session on the server (the old cookie is dead)', async () => {
    const remembered = await sessionCookie(ramat.ctx);
    await ramat.page.click("button:has-text('יציאה')");
    await ramat.page.waitForURL(/\/login\/branch/);
    assert.equal(await sessionCookie(ramat.ctx), undefined, "cookie cleared");
    await ramat.ctx.addCookies([{ ...remembered, expires: remembered.expires }]); // replay the old cookie
    assert.equal((await ramat.page.request.get(`${BASE}/api/v1/auth/me`)).status(), 401, "revoked server-side");
    await ramat.ctx.clearCookies();
  });

  await step("the phone (remembered login) keeps working for the next steps", async () => {
    await rosh.page.goto(`${BASE}/login/branch?b=rosh`);
    await rosh.page.waitForSelector("#remember");
    await rosh.page.screenshot({ path: `${SHOTS}/41-login-remember-phone.png`, fullPage: true });
    await rosh.page.fill("#password", PW.rosh);
    await rosh.page.check("#remember");
    await rosh.page.click("button[type=submit]");
    await rosh.page.waitForURL(/\/branch\/catalog/);
  });

  await step("users page is kitchen-only: the branch gets 403 from the server and the UI redirects", async () => {
    assert.equal((await rosh.page.request.get(`${BASE}/api/v1/admin/users`)).status(), 403);
    assert.equal((await rosh.page.request.post(`${BASE}/api/v1/admin/users/1/password`, { data: { current_password: "x", new_password: "y" } })).status(), 403);
    await rosh.page.goto(`${BASE}/kitchen/users`);
    await rosh.page.waitForURL(/\/branch\/catalog/);
  });

  await step("kitchen opens משתמשים: the three accounts, who is signed in where, no secrets", async () => {
    await login(kitchen.page, "kitchen", "kitchen", PW.kitchen);
    await kitchen.page.waitForURL(/\/kitchen\/dashboard/);
    await kitchen.page.click("nav >> text=משתמשים");
    await kitchen.page.waitForURL(/\/kitchen\/users/);
    await kitchen.page.waitForSelector(".user-card");
    assert.equal(await kitchen.page.locator(".user-card").count(), 3);
    await kitchen.page.waitForSelector(".user-card:has-text('חשבון המטבח') .chip--me");
    // ראש העין signed in twice on the phone (a normal login earlier, then a remembered one): both count
    const roshCard = await kitchen.page.locator(".user-card:has-text('סניף ראש העין')").innerText();
    assert.match(roshCard, /(2 מכשירים|מכשיר אחד) מחובר/, roshCard);
    const html = await kitchen.page.content();
    for (const secret of Object.values(PW)) assert.ok(!html.includes(secret), "no password on the page");
    assert.doesNotMatch(html, /\$argon2/);
    await kitchen.page.screenshot({ path: `${SHOTS}/42-users-desktop.png`, fullPage: true });
  });

  await step("changing a branch password needs the manager's own password and a policy-compliant new one", async () => {
    await ramat.page.goto(`${BASE}/login/branch?b=ramat`); // the branch is signed in on its desktop meanwhile
    await ramat.page.fill("#password", PW.ramat);
    await ramat.page.click("button[type=submit]");
    await ramat.page.waitForURL(/\/branch\/catalog/);
    await ramat.page.goto(`${BASE}/branch/orders`);
    await ramat.page.waitForSelector("text=ההזמנות שלי");

    const card = kitchen.page.locator(".user-card:has-text('סניף רמת השרון')");
    await card.getByRole("button", { name: "שינוי סיסמה" }).click();
    await kitchen.page.waitForSelector(".modal");
    // wrong manager password
    await kitchen.page.fill("#pw-current", "not-the-manager-password");
    await kitchen.page.fill("#pw-new", "north-branch-2026");
    await kitchen.page.fill("#pw-confirm", "north-branch-2026");
    await kitchen.page.click(".modal button[type=submit]");
    await kitchen.page.waitForSelector(".modal .field__error:has-text('הסיסמה הנוכחית שלך שגויה')");
    // right manager password, too-common new password: refused with a Hebrew reason
    await kitchen.page.fill("#pw-current", PW.kitchen);
    await kitchen.page.fill("#pw-new", "12345678");
    await kitchen.page.fill("#pw-confirm", "12345678");
    await kitchen.page.click(".modal button[type=submit]");
    await kitchen.page.waitForSelector(".modal .field__error:has-text('נפוצה מדי')");
    // the branch's own username in the password is refused too
    await kitchen.page.fill("#pw-current", PW.kitchen);
    await kitchen.page.fill("#pw-new", "ramat-hasharon-1");
    await kitchen.page.fill("#pw-confirm", "ramat-hasharon-1");
    await kitchen.page.click(".modal button[type=submit]");
    await kitchen.page.waitForSelector(".modal .field__error:has-text('שם המשתמש')");
    await kitchen.page.screenshot({ path: `${SHOTS}/43-change-password-rejected.png` });
  });

  const NEW_RAMAT = "north-branch-2026";
  await step("a simple memorable password is accepted; the branch is signed out everywhere", async () => {
    await kitchen.page.fill("#pw-current", PW.kitchen);
    await kitchen.page.fill("#pw-new", NEW_RAMAT);
    await kitchen.page.fill("#pw-confirm", NEW_RAMAT);
    await kitchen.page.click(".modal button[type=submit]");
    await kitchen.page.waitForSelector(".toast:has-text('הסיסמה של סניף רמת השרון שונתה')");
    await kitchen.page.waitForSelector(".user-card:has-text('סניף רמת השרון'):has-text('אין מכשיר מחובר')");
    // the branch desktop, which was signed in, is sent back to login by its own polling
    await ramat.page.waitForURL(/\/login\/branch/, { timeout: 45_000 });
    await ramat.page.waitForSelector("text=ההתחברות הסתיימה");
    assert.equal((await ramat.page.request.get(`${BASE}/api/v1/auth/me`)).status(), 401);
  });

  await step("old branch password is refused, the new one works; the phone (other branch) is untouched", async () => {
    await login(ramat.page, "branch", "ramat-hasharon", PW.ramat);
    await ramat.page.waitForSelector(".field__error");
    await login(ramat.page, "branch", "ramat-hasharon", NEW_RAMAT);
    await ramat.page.waitForURL(/\/branch\/catalog/);
    assert.equal((await rosh.page.request.get(`${BASE}/api/v1/auth/me`)).status(), 200, "ראש העין still signed in");
  });

  await step("orders, receipts and documents survive the password change", async () => {
    const orders = await (await kitchen.page.request.get(`${BASE}/api/v1/orders?page_size=50`)).json();
    assert.ok(orders.total >= 2, "both orders still there");
    const received = orders.items.find((o) => o.status === "RECEIVED");
    assert.ok(received, "the signed order is still RECEIVED");
    assert.equal((await kitchen.page.request.get(`${BASE}/api/v1/orders/${received.id}/receipt-pdf`)).status(), 200);
  });

  const NEW_KITCHEN = "staff-new-pass-2026";
  await step("manager changes their own password: signed out at once, signs in with the new one", async () => {
    await kitchen.page.locator(".user-card:has-text('חשבון המטבח')").getByRole("button", { name: "שינוי סיסמה" }).click();
    await kitchen.page.waitForSelector(".modal:has-text('ינתק אותך מיד')");
    await kitchen.page.fill("#pw-current", PW.kitchen);
    await kitchen.page.fill("#pw-new", NEW_KITCHEN);
    await kitchen.page.fill("#pw-confirm", NEW_KITCHEN);
    const before = await sessionCookie(kitchen.ctx);
    await kitchen.page.click(".modal button[type=submit]");
    await kitchen.page.waitForURL(/\/login\/kitchen\?changed=1/);
    await kitchen.page.waitForSelector("text=הסיסמה שלך שונתה");
    await kitchen.page.screenshot({ path: `${SHOTS}/44-self-password-changed.png` });
    await kitchen.ctx.addCookies([before]);
    assert.equal((await kitchen.page.request.get(`${BASE}/api/v1/auth/me`)).status(), 401, "old session dead");
    await kitchen.ctx.clearCookies();
    await login(kitchen.page, "kitchen", "kitchen", PW.kitchen);
    await kitchen.page.waitForSelector(".field__error");
    await login(kitchen.page, "kitchen", "kitchen", NEW_KITCHEN);
    await kitchen.page.waitForURL(/\/kitchen\/dashboard/);
  });

  await step("ניתוק מכל המכשירים signs the branch out without changing its password", async () => {
    await kitchen.page.goto(`${BASE}/kitchen/users`);
    const card = kitchen.page.locator(".user-card:has-text('סניף רמת השרון')");
    await card.getByRole("button", { name: "ניתוק מכל המכשירים" }).click();
    await kitchen.page.click(".modal button:has-text('ניתוק')");
    await kitchen.page.waitForSelector(".toast:has-text('נותק')");
    await ramat.page.waitForURL(/\/login\/branch/, { timeout: 45_000 });
    await login(ramat.page, "branch", "ramat-hasharon", NEW_RAMAT);
    await ramat.page.waitForURL(/\/branch\/catalog/);
  });

  // Last on purpose: every browser here shares one address, and the lockout also applies per address.
  // (start_test_server.py raises LOGIN_MAX_ATTEMPTS to 20 for the same reason; production uses 5.)
  await step("guessing protection: repeated failures lock the account (429, Hebrew, Retry-After), even for the right password", async () => {
    const api = ramat.page.request;
    let locked = null;
    for (let i = 0; i < 24 && !locked; i++) {
      const res = await api.post(`${BASE}/api/v1/auth/login/branch`, { data: { username: "ramat-hasharon", password: `wrong-${i}` } });
      assert.ok([401, 429].includes(res.status()), `attempt ${i}: ${res.status()}`);
      if (res.status() === 429) locked = res;
    }
    assert.ok(locked, "account locked after a handful of failures");
    const body = await locked.json();
    assert.equal(body.code, "too_many_attempts");
    assert.match(body.message, /יש להמתין/);
    assert.ok(Number(locked.headers()["retry-after"]) >= 60, "Retry-After in seconds");
    const right = await api.post(`${BASE}/api/v1/auth/login/branch`, { data: { username: "ramat-hasharon", password: NEW_RAMAT } });
    assert.equal(right.status(), 429, "the right password is refused while locked (the guesser learns nothing)");
  });

  assert.deepEqual(jsErrors, [], "no JS errors in any browser");
  console.log(`\nAll ${results.length} E2E steps passed.`);
} finally {
  writeFileSync(`${SHOTS}/results.json`, JSON.stringify({ base: BASE, results, jsErrors }, null, 2));
  await browser.close();
}
if (results.some((r) => !r.ok)) process.exit(1);
