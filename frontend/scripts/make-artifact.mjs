/**
 * Build the review prototype page (`dist-single/artifact.html`) from the single-file Vite build.
 *
 *   npm run build:artifact        (= build:single + this script)
 *
 * Why a script and not an ad-hoc one-liner: vite-plugin-singlefile inlines the stylesheet as
 * `<style rel="stylesheet" crossorigin>…</style>` (it keeps the attributes of the <link> it
 * replaced). A regex that only matched a bare `<style>` once dropped the whole stylesheet and the
 * published prototype rendered unstyled. This script matches any <style …> / <script …> tag and
 * refuses to write an artifact that has no CSS, too little CSS, or leftover %VITE_*% placeholders.
 */
import { readFileSync, writeFileSync, statSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const distDir = resolve(here, "..", "dist-single");
const src = resolve(distDir, "index.html");
const out = resolve(distDir, "artifact.html");

const html = readFileSync(src, "utf8");
const head = html.match(/<head>([\s\S]*?)<\/head>/)?.[1];
const body = html.match(/<body>([\s\S]*?)<\/body>/)?.[1];
if (!head || !body) fail("dist-single/index.html has no <head>/<body>; run `npm run build:single` first");

const fontLinks = head.match(/<link\b[^>]*fonts\.(?:googleapis|gstatic)\.com[^>]*>/g) ?? [];
const styles = head.match(/<style\b[^>]*>[\s\S]*?<\/style>/g) ?? [];
const scripts = (head + body).match(/<script\b[^>]*>[\s\S]*?<\/script>/g) ?? [];

// ---- validation: a prototype without its stylesheet must never be published again
const cssBytes = styles.reduce((n, s) => n + s.length, 0);
const jsBytes = scripts.reduce((n, s) => n + s.length, 0);
if (styles.length === 0) fail("no <style> block found in the single-file build (CSS not inlined?)");
if (cssBytes < 20_000) fail(`inlined CSS is suspiciously small: ${cssBytes} bytes`);
for (const marker of ["--brand:", ".login", ".portal", ".topbar", ".an-"]) {
  if (!styles.some((s) => s.includes(marker))) fail(`inlined CSS lacks expected rule ${marker}`);
}
if (jsBytes < 100_000) fail(`inlined JS is suspiciously small: ${jsBytes} bytes`);
if (/%VITE_[A-Z_]+%/.test(html)) fail("unreplaced %VITE_*% placeholder in the build");
// Mock mode is what makes the prototype work without a server. Class names are minified, so look
// for a string that only the mock build carries: the demo-accounts box title.
if (!scripts.some((s) => s.includes("חשבונות לדוגמה"))) {
  fail("the single-file build is not in mock mode (demo accounts missing); build with VITE_API_MODE=mock");
}

const page = `<!doctype html>
<html lang="he" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>המטבח המרכזי – אב-טיפוס</title>
<script>document.documentElement.lang="he";document.documentElement.dir="rtl";</script>
${fontLinks.join("\n")}
${styles.join("\n")}
</head>
<body>
<div id="root"></div>
${scripts.join("\n")}
</body>
</html>
`;
writeFileSync(out, page);
const kb = (n) => `${(n / 1024).toFixed(1)} KB`;
console.log(
  `artifact ok: ${out}\n  css ${kb(cssBytes)} in ${styles.length} <style> block(s), js ${kb(jsBytes)} in ${scripts.length} <script> block(s), ${fontLinks.length} font link(s), total ${kb(statSync(out).size)}`,
);

function fail(msg) {
  console.error(`make-artifact: ${msg}`);
  process.exit(1);
}
