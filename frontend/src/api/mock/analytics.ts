import { CATEGORIES } from "../types";
import type {
  AnalyticsBucket,
  AnalyticsFilters,
  AnalyticsProductRow,
  AnalyticsSummary,
  AnalyticsTimeseries,
  Measures,
  NotSuppliedRow,
  OrderDetail,
  OrderItem,
  Product,
  ProductOption,
  RankingFilters,
  RankingOut,
} from "../types";

/** Same semantics as backend/app/services/analytics.py, over the mock's in-memory orders. */

const TZ = "Asia/Jerusalem";
const ELIGIBLE = new Set(["READY", "RECEIVED"]);

/** "YYYY-MM-DD" of an instant in Israel local time. */
export function ilDateKey(iso: string): string {
  const p = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date(iso));
  const g = (t: string) => p.find((x) => x.type === t)!.value;
  return `${g("year")}-${g("month")}-${g("day")}`;
}

function inPeriod(key: string, f: AnalyticsFilters): boolean {
  return f.view === "month" ? key.startsWith(`${f.year}-${String(f.month).padStart(2, "0")}`) : key.startsWith(`${f.year}-`);
}

function itemMatches(it: OrderItem, f: AnalyticsFilters): boolean {
  if (f.product_id !== undefined && it.product_id !== f.product_id) return false;
  if (f.product_request_id !== undefined && it.product_request_id !== f.product_request_id) return false;
  if (f.category && it.category_snapshot !== f.category) return false;
  return true;
}

function eligible(orders: OrderDetail[], f: AnalyticsFilters): Array<{ order: OrderDetail; key: string; items: OrderItem[] }> {
  const out = [];
  for (const o of orders) {
    if (!ELIGIBLE.has(o.status) || !o.finalized_at) continue;
    if (f.branch_id !== undefined && o.branch.id !== f.branch_id) continue;
    const key = ilDateKey(o.finalized_at);
    if (!inPeriod(key, f)) continue;
    const items = o.items.filter((it) => itemMatches(it, f));
    if (!items.length) continue;
    out.push({ order: o, key, items });
  }
  return out;
}

function measure(rows: Array<{ order: OrderDetail; items: OrderItem[] }>): Measures {
  let req = 0, sup = 0, short = 0;
  const ids = new Set<number>();
  for (const r of rows) {
    ids.add(r.order.id);
    for (const it of r.items) {
      req += it.requested_quantity;
      const s = it.supplied_quantity ?? 0;
      sup += s;
      short += Math.max(it.requested_quantity - s, 0);
    }
  }
  return { requested_units: req, supplied_units: sup, shortage_units: short, fulfillment_rate: req ? sup / req : null, order_count: ids.size };
}

export function mockSummary(orders: OrderDetail[], f: AnalyticsFilters): AnalyticsSummary {
  const start = f.view === "month" ? `${f.year}-${String(f.month).padStart(2, "0")}-01` : `${f.year}-01-01`;
  const end = f.view === "month" ? (f.month === 12 ? `${f.year + 1}-01-01` : `${f.year}-${String(f.month! + 1).padStart(2, "0")}-01`) : `${f.year + 1}-01-01`;
  return { ...measure(eligible(orders, f)), view: f.view, year: f.year, month: f.month ?? null, period_start: start, period_end: end };
}

export function mockTimeseries(orders: OrderDetail[], f: AnalyticsFilters): AnalyticsTimeseries {
  const rows = eligible(orders, f);
  const keys: Array<[string, string]> =
    f.view === "month"
      ? Array.from({ length: new Date(f.year, f.month!, 0).getDate() }, (_, i) => [`${f.year}-${String(f.month).padStart(2, "0")}-${String(i + 1).padStart(2, "0")}`, String(i + 1)])
      : Array.from({ length: 12 }, (_, i) => [`${f.year}-${String(i + 1).padStart(2, "0")}`, String(i + 1)]);
  const buckets: AnalyticsBucket[] = keys.map(([key, label]) => ({
    key,
    label,
    ...measure(rows.filter((r) => (f.view === "month" ? r.key === key : r.key.startsWith(key)))),
  }));
  return { view: f.view, year: f.year, month: f.month ?? null, timezone: TZ, buckets };
}

export function mockProducts(orders: OrderDetail[], products: Product[], f: AnalyticsFilters): AnalyticsProductRow[] {
  const rows = eligible(orders, f);
  const groups = new Map<string, { items: Array<{ order: OrderDetail; items: OrderItem[] }>; sample: OrderItem }>();
  for (const r of rows) {
    for (const it of r.items) {
      const k = it.product_id !== null ? `p${it.product_id}` : `r${it.product_request_id}`;
      const g = groups.get(k) ?? { items: [], sample: it };
      g.items.push({ order: r.order, items: [it] });
      groups.set(k, g);
    }
  }
  const out: AnalyticsProductRow[] = [];
  for (const g of groups.values()) {
    const p = g.sample.product_id !== null ? products.find((x) => x.id === g.sample.product_id) : undefined;
    out.push({
      product_id: g.sample.product_id,
      product_request_id: g.sample.product_request_id,
      name: p?.name ?? g.sample.product_name_snapshot,
      category: g.sample.category_snapshot,
      active: p ? p.active : null,
      ...measure(g.items),
    });
  }
  return out.sort((a, b) => b.supplied_units - a.supplied_units || a.name.localeCompare(b.name, "he"));
}

export function mockRanking(orders: OrderDetail[], products: Product[], rf: RankingFilters): RankingOut {
  const base: AnalyticsFilters = { view: rf.view, year: rf.year, month: rf.month, branch_id: rf.branch_id };
  const needle = (rf.search ?? "").trim().toLowerCase();
  let rows = mockProducts(orders, products, base);
  if (needle) rows = rows.filter((r) => r.name.toLowerCase().includes(needle));

  const supplied = rows.filter((r) => r.supplied_units > 0);
  supplied.sort((a, b) => (rf.sort === "asc" ? a.supplied_units - b.supplied_units : b.supplied_units - a.supplied_units) || a.name.localeCompare(b.name, "he"));

  const notSupplied: NotSuppliedRow[] = rows
    .filter((r) => r.supplied_units === 0)
    .map((r) => ({ product_id: r.product_id, product_request_id: r.product_request_id, name: r.name, category: r.category, active: r.active, requested_units: r.requested_units, reason: "ordered_not_supplied" as const }));
  const seen = new Set(rows.map((r) => `${r.product_id}-${r.product_request_id}`));
  for (const o of mockProductOptions(orders, products)) {
    const k = `${o.product_id}-${o.product_request_id}`;
    if (seen.has(k) || (needle && !o.name.toLowerCase().includes(needle))) continue;
    notSupplied.push({ ...o, requested_units: 0, reason: "not_ordered" });
  }
  notSupplied.sort((a, b) => Number(a.reason !== "ordered_not_supplied") - Number(b.reason !== "ordered_not_supplied") || a.name.localeCompare(b.name, "he"));

  const hi = supplied.length ? Math.max(...supplied.map((r) => r.supplied_units)) : 0;
  const lo = supplied.length ? Math.min(...supplied.map((r) => r.supplied_units)) : 0;
  const top = supplied.filter((r) => r.supplied_units === hi).sort((a, b) => a.name.localeCompare(b.name, "he"));
  const bottom = supplied.filter((r) => r.supplied_units === lo).sort((a, b) => a.name.localeCompare(b.name, "he"));
  return {
    view: rf.view,
    year: rf.year,
    month: rf.month ?? null,
    branch_id: rf.branch_id ?? null,
    sort: rf.sort,
    search: rf.search || null,
    summary: {
      total_supplied_units: supplied.reduce((s, r) => s + r.supplied_units, 0),
      distinct_products: supplied.length,
      top,
      bottom,
      top_tied: top.length > 1,
      bottom_tied: bottom.length > 1,
    },
    supplied,
    not_supplied: notSupplied,
  };
}

export function mockProductOptions(orders: OrderDetail[], products: Product[]): ProductOption[] {
  const catalog = [...products]
    .sort((a, b) => (a.category === b.category ? Number(b.active) - Number(a.active) || a.name.localeCompare(b.name, "he") : CATEGORIES.indexOf(a.category) - CATEGORIES.indexOf(b.category)))
    .map((p) => ({ product_id: p.id, product_request_id: null, name: p.name, category: p.category, active: p.active }));
  const proposals = new Map<number, ProductOption>();
  for (const o of orders) {
    if (!ELIGIBLE.has(o.status)) continue;
    for (const it of o.items) {
      if (it.product_request_id !== null && !proposals.has(it.product_request_id)) {
        proposals.set(it.product_request_id, { product_id: null, product_request_id: it.product_request_id, name: it.product_name_snapshot, category: it.category_snapshot, active: null });
      }
    }
  }
  return [...catalog, ...proposals.values()];
}
