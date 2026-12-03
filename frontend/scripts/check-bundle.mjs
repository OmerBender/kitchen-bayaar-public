// Fails the production build if anything from the mock prototype (demo accounts, sample data)
// ended up in the real bundle. Runs automatically after `npm run build`.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const dir = new URL("../dist/assets/", import.meta.url).pathname;
const forbidden = ["demo-pass-k1", "demo-pass-r1", "demo-pass-m1", "חשבונות לדוגמה", "איפוס נתוני הדוגמה", "MockApiClient", "persistSession"];
const hits = [];
for (const f of readdirSync(dir)) {
  const text = readFileSync(join(dir, f), "utf8");
  for (const needle of forbidden) if (text.includes(needle)) hits.push(`${f}: ${needle}`);
}
if (hits.length) {
  console.error("Production bundle contains prototype-only content:\n  " + hits.join("\n  "));
  process.exit(1);
}
console.log("bundle check ok: no demo accounts or mock code in dist/");
