/**
 * Render the built prototype (`dist-single/artifact.html`) in headless Chromium, on a desktop and
 * a phone viewport, and verify that the stylesheet is really applied: brand colours, layout,
 * fonts, no horizontal overflow, no JS errors. Screenshots go to `dist-single/shots/` (or $SHOTS).
 *
 *   npm run check:artifact          (needs Playwright: `cd ../e2e && npm install && npx playwright install chromium`)
 */
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const artifact = resolve(here, "..", "dist-single", "artifact.html");
const shots = process.env.SHOTS ?? resolve(here, "..", "dist-single", "shots");
mkdirSync(shots, { recursive: true });

let chromium;
try {
  ({ chromium } = createRequire(resolve(here, "..", "..", "e2e", "package.json"))("playwright"));
} catch {
  console.error("check-artifact: Playwright not installed. Run: cd e2e && npm install && npx playwright install chromium");
  process.exit(2);
}

const BORDEAUX = "rgb(158, 29, 32)";
const url = pathToFileURL(artifact).href;
const failures = [];
const check = (cond, msg) => cond || failures.push(msg);

const browser = await chromium.launch();
for (const [tag, viewport] of [
  ["desktop", { width: 1366, height: 860 }],
  ["phone", { width: 400, height: 820 }],
]) {
  const ctx = await browser.newContext({ viewport, locale: "he-IL", timezoneId: "Asia/Jerusalem" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && !/ERR_TUNNEL|ERR_NAME_NOT_RESOLVED|fonts\.g/.test(m.text()) && errors.push(m.text()));

  // entry page
  await page.goto(`${url}#/`);
  await page.waitForSelector(".portal__card");
  const portal = await page.evaluate(() => {
    const cs = (sel) => getComputedStyle(document.querySelector(sel));
    const logo = document.querySelector(".portal__logo").getBoundingClientRect();
    return {
      bg: cs(".portal").backgroundColor,
      cardRadius: cs(".portal__card").borderRadius,
      logoWidth: logo.width,
      font: cs("body").fontFamily,
      overflow: document.documentElement.scrollWidth > window.innerWidth,
      stylesheets: document.styleSheets.length,
      // cross-origin sheets (Google Fonts) throw on cssRules: count only our own inlined <style>
      cssRules: [...document.styleSheets].reduce((n, s) => {
        try {
          return n + s.cssRules.length;
        } catch {
          return n;
        }
      }, 0),
    };
  });
  check(portal.bg === BORDEAUX, `${tag}: entry background is ${portal.bg}, expected bordeaux ${BORDEAUX}`);
  check(portal.cardRadius !== "0px", `${tag}: cards have no border radius (CSS missing?)`);
  check(portal.logoWidth > 0 && portal.logoWidth <= 420, `${tag}: logo width ${portal.logoWidth}px (unstyled SVG fills the page)`);
  check(/Heebo/.test(portal.font), `${tag}: body font is "${portal.font}", expected Heebo stack`);
  check(!portal.overflow, `${tag}: horizontal overflow on the entry page`);
  check(portal.cssRules > 300, `${tag}: only ${portal.cssRules} CSS rules applied`);
  await page.screenshot({ path: `${shots}/artifact-entry-${tag}.png`, fullPage: true });

  // login page
  await page.click("text=ראש העין");
  await page.waitForSelector(".login__panel");
  const login = await page.evaluate(() => {
    const cs = (sel) => getComputedStyle(document.querySelector(sel));
    return { art: cs(".login__art").backgroundColor, panel: cs(".login__panel").backgroundColor, input: cs("#username").borderRadius };
  });
  check(login.art === BORDEAUX, `${tag}: login art side is ${login.art}`);
  check(login.panel !== "rgba(0, 0, 0, 0)", `${tag}: login panel has no background`);
  check(login.input !== "0px", `${tag}: inputs are unstyled`);
  await page.screenshot({ path: `${shots}/artifact-login-${tag}.png`, fullPage: true });

  // inside the app (mock data): branch catalog and kitchen dashboard
  await page.fill("#password", "demo-pass-r1");
  await page.click("button[type=submit]");
  await page.waitForSelector(".product-row");
  const topbar = await page.evaluate(() => getComputedStyle(document.querySelector(".topbar")).backgroundColor);
  check(topbar === BORDEAUX, `${tag}: top bar is ${topbar}`);
  await page.screenshot({ path: `${shots}/artifact-catalog-${tag}.png` });
  await page.goto(`${url}#/login/kitchen`);
  await page.fill("#username", "kitchen");
  await page.fill("#password", "demo-pass-k1");
  await page.click("button[type=submit]");
  await page.waitForSelector(".kpi");
  await page.screenshot({ path: `${shots}/artifact-dashboard-${tag}.png` });
  await page.goto(`${url}#/kitchen/analytics`);
  await page.waitForSelector(".an-tile, .tile, [class*=tile]");
  await page.screenshot({ path: `${shots}/artifact-analytics-${tag}.png`, fullPage: true });

  check(errors.length === 0, `${tag}: JS errors: ${errors.join(" | ")}`);
  await ctx.close();
}
await browser.close();

if (failures.length) {
  console.error("check-artifact FAILED:\n - " + failures.join("\n - "));
  process.exit(1);
}
console.log(`check-artifact ok: styled on desktop and phone; screenshots in ${shots}`);
