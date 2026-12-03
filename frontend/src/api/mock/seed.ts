import type { Branch, Me, OrderDetail, Product, ProductRequest } from "../types";

export const branches: Branch[] = [
  { id: 1, code: "ROSH_HAAYIN", display_name: "ראש העין" },
  { id: 2, code: "RAMAT_HASHARON", display_name: "רמת השרון" },
];

export const users: Record<"kitchen" | "rosh" | "ramat", Me> = {
  kitchen: { id: 1, username: "kitchen", role: "SUPPLIER", branch: null, csrf_token: "demo", remembered: false },
  rosh: { id: 2, username: "rosh-haayin", role: "CUSTOMER", branch: branches[0], csrf_token: "demo", remembered: false },
  ramat: { id: 3, username: "ramat-hasharon", role: "CUSTOMER", branch: branches[1], csrf_token: "demo", remembered: false },
};

/** Prototype-only credentials. The real system stores Argon2id hashes server-side (phase 2). */
export const demoPasswords: Record<string, string> = {
  kitchen: "demo-pass-k1",
  "rosh-haayin": "demo-pass-r1",
  "ramat-hasharon": "demo-pass-m1",
};

/** An ISO timestamp for `hour:minute` Israel time, `daysAgo` days before today (Israel calendar). */
const t = (daysAgo: number, hour: number, minute = 0) => {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jerusalem", year: "numeric", month: "2-digit", day: "2-digit" })
    .formatToParts(new Date(Date.now() - daysAgo * 86_400_000))
    .reduce<Record<string, string>>((acc, p) => ((acc[p.type] = p.value), acc), {});
  // Israel's UTC offset on that day (+2 in winter, +3 in summer), read off a noon probe.
  const probe = new Date(`${parts.year}-${parts.month}-${parts.day}T12:00:00Z`);
  const ilHour = Number(new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Jerusalem", hour: "2-digit", hour12: false }).format(probe));
  const offset = ilHour - 12;
  const hh = String(hour).padStart(2, "0"), mm = String(minute).padStart(2, "0");
  return new Date(`${parts.year}-${parts.month}-${parts.day}T${hh}:${mm}:00+0${offset}:00`).toISOString();
};

const p = (id: number, name: string, category: Product["category"] = "SANDWICH", active = true): Product => ({
  id,
  name,
  category,
  active,
  created_at: t(30, 9),
  updated_at: t(30, 9),
});

export const products: Product[] = [
  // The kitchen's real catalog (22 products, 4 display categories) + one discontinued item (23) so
  // the prototype can show how history of inactive products is kept.
  p(1, "גבטה טונה בריאות"),
  p(2, "בייגל סלט ביצים"),
  p(3, "בייגל סלמון"),
  p(4, "קוראסון מקושקשת"),
  p(5, "פרצל גבינת תום"),
  p(6, "אנטי פסטי טבעוני"),
  p(7, "כריכון טונה פיקנטי"),
  p(8, "בייגל טוסט פיצה"),
  p(9, "בייגל טוסט פסטו"),
  p(10, "טוסט קסטן חמאת שום"),
  p(11, "טוסט קסטן בטטה עיזים"),
  p(12, "כריך ללא גלוטן מילוי משתנה"),
  p(13, "קינואה חמוציות", "SALAD"),
  p(14, "שרי פטה", "SALAD"),
  p(15, "סלט קיסר", "SALAD"),
  p(16, "שמן זית לימון (2 ליטר)", "SIDE"),
  p(17, "רוטב קיסר (2 ליטר)", "SIDE"),
  p(18, "קרוטונים (4 ליטר)", "SIDE"),
  p(19, "מלבי", "EVENING"),
  p(20, "מי ורדים", "EVENING"),
  p(21, "פלטת גבינות", "EVENING"),
  p(22, "צנימים לפלטת גבינות", "EVENING"),
  p(23, "כריך נקניק (הופסק)", "SANDWICH", false),
];

export const productRequests: ProductRequest[] = [
  {
    id: 1,
    branch_id: 2,
    requested_by: 3,
    name: "כריך סביח",
    category: "SANDWICH",
    status: "PENDING",
    resolved_product_id: null,
    created_at: t(1, 8, 40),
    reviewed_at: null,
    reviewed_by: null,
  },
  {
    id: 2,
    branch_id: 1,
    requested_by: 2,
    name: "סלט עדשים",
    category: "SALAD",
    status: "REJECTED",
    resolved_product_id: null,
    created_at: t(6, 9, 10),
    reviewed_at: t(5, 11),
    reviewed_by: 1,
  },
];

type ItemSeed = [productId: number, requested: number, supplied?: number | null, reason?: string | null];

function order(
  id: number,
  branchIdx: 0 | 1,
  status: OrderDetail["status"],
  daysAgo: number,
  items: ItemSeed[],
  extra: Partial<OrderDetail> = {},
): OrderDetail {
  const branch = branches[branchIdx];
  const submitted = t(daysAgo, 7, 10 + (id % 40));
  const started = ["PREPARING", "READY", "RECEIVED"].includes(status) ? t(daysAgo, 8, 10) : null;
  const finalized = ["READY", "RECEIVED"].includes(status) ? t(daysAgo, 9, 45) : null;
  const received = status === "RECEIVED" ? t(daysAgo, 11, 5) : null;
  const orderItems = items.map(([pid, req, sup, reason], i) => {
    const product = products.find((x) => x.id === pid)!;
    const supplied = status === "SUBMITTED" || status === "REJECTED" ? null : sup === undefined ? req : sup;
    return {
      id: id * 100 + i + 1,
      product_id: pid,
      product_request_id: null,
      product_name_snapshot: product.name,
      category_snapshot: product.category,
      requested_quantity: req,
      supplied_quantity: supplied,
      change_reason: reason ?? null,
      sort_order: i,
    };
  });
  const events: OrderDetail["events"] = [
    { id: id * 10 + 1, event_type: "ORDER_SUBMITTED", old_status: null, new_status: "SUBMITTED", payload: {}, created_at: submitted },
  ];
  if (started) events.push({ id: id * 10 + 2, event_type: "PREPARATION_STARTED", old_status: "SUBMITTED", new_status: "PREPARING", payload: {}, created_at: started });
  if (finalized) events.push({ id: id * 10 + 3, event_type: "ORDER_FINALIZED", old_status: "PREPARING", new_status: "READY", payload: {}, created_at: finalized });
  if (received) events.push({ id: id * 10 + 4, event_type: "ORDER_RECEIVED", old_status: "READY", new_status: "RECEIVED", payload: { receiver_name: extra.rejection_reason ?? "" }, created_at: received });
  if (status === "REJECTED") events.push({ id: id * 10 + 5, event_type: "ORDER_REJECTED", old_status: "SUBMITTED", new_status: "REJECTED", payload: { reason: extra.rejection_reason }, created_at: t(daysAgo, 8, 5) });

  const suppliedKnown = orderItems.every((i) => i.supplied_quantity !== null);
  return {
    id,
    branch,
    status,
    submitted_at: submitted,
    preparation_started_at: started,
    finalized_at: finalized,
    received_at: received,
    item_count: orderItems.length,
    requested_units: orderItems.reduce((s, i) => s + i.requested_quantity, 0),
    supplied_units: suppliedKnown ? orderItems.reduce((s, i) => s + (i.supplied_quantity ?? 0), 0) : null,
    has_changes: orderItems.some((i) => i.supplied_quantity !== null && i.supplied_quantity !== i.requested_quantity),
    version: 1 + events.length,
    customer_notes: null,
    kitchen_notes: null,
    rejection_reason: null,
    items: orderItems,
    events,
    ...extra,
  };
}

/** Deterministic pseudo-random so the sample history is the same on every load. */
function rng(seed: number) {
  let s = seed;
  return () => ((s = (s * 1664525 + 1013904223) % 4294967296) / 4294967296);
}

/** ~10 weeks of finalized history for both branches (weekdays only), so the charts have substance. */
function history(): OrderDetail[] {
  const rand = rng(42);
  const out: OrderDetail[] = [];
  let id = 1000;
  for (let daysAgo = 75; daysAgo >= 0; daysAgo--) {
    const weekday = new Date(Date.now() - daysAgo * 86_400_000).getDay();
    if (weekday === 5 || weekday === 6) continue; // Fri/Sat: kitchen closed
    for (const branch of [0, 1] as const) {
      if (rand() < 0.15) continue; // the odd day without an order
      const picks: ItemSeed[] = [];
      const base = branch === 0 ? 22 : 16;
      picks.push([1, base + Math.floor(rand() * 8), undefined]);
      picks.push([2, 10 + Math.floor(rand() * 10)]);
      if (rand() < 0.7) picks.push([3, 6 + Math.floor(rand() * 8)]);
      if (rand() < 0.5) picks.push([5, 4 + Math.floor(rand() * 8)]);
      if (rand() < 0.8) picks.push([15, 4 + Math.floor(rand() * 6)]);
      if (rand() < 0.4) picks.push([13, 3 + Math.floor(rand() * 5)]);
      if (rand() < 0.3) picks.push([17, 1 + Math.floor(rand() * 2)]);
      if (rand() < 0.25) picks.push([19, 6 + Math.floor(rand() * 6)]);
      if (rand() < 0.2) picks.push([23, 4 + Math.floor(rand() * 4)]); // discontinued product, still in history
      // shortages on ~20 % of orders
      const items: ItemSeed[] = picks.map(([pid, req]) => (rand() < 0.2 ? [pid, req, Math.max(0, req - 1 - Math.floor(rand() * 4)), "חסר חומר גלם"] : [pid, req, req]));
      out.push(order(--id, branch, daysAgo > 1 ? "RECEIVED" : "READY", daysAgo, items));
    }
  }
  return out;
}

/** A believable week for the kitchen: today's incoming work plus recent history for both branches. */
export const orders: OrderDetail[] = [
  ...history(),
  order(1041, 0, "SUBMITTED", 0, [[1, 24], [2, 18], [3, 12], [15, 8], [13, 6]], {
    customer_notes: "נא לארוז את הכריכים בנפרד מהסלטים. אספקה עד 10:30.",
  }),
  order(1042, 1, "SUBMITTED", 0, [[1, 16], [5, 10], [8, 6], [14, 5], [18, 1]], {
    customer_notes: "יום שיא בסניף, אם אפשר להוסיף 5 כריכי טונה נוספים נשמח.",
  }),
  order(1040, 1, "PREPARING", 0, [[2, 20], [4, 12, 12], [3, 8, 5, "נגמר הסלמון"], [12, 6]]),
  order(1039, 0, "READY", 1, [[1, 22, 22], [6, 10, 10], [15, 8, 6, "ירקות לא טריים"], [3, 10, 10]], {
    kitchen_notes: "נשלח עם השליח של 09:45.",
  }),
  order(1038, 1, "RECEIVED", 1, [[1, 18, 18], [2, 14, 14], [13, 6, 6]]),
  order(1037, 0, "RECEIVED", 2, [[5, 12, 12], [8, 8, 8], [14, 4, 4], [1, 20, 17, "חסר לחם מלא"]]),
  order(1036, 1, "REJECTED", 2, [[3, 10], [12, 6]], { rejection_reason: "המטבח סגור ביום זה (יום כיפור)" }),
  order(1035, 0, "RECEIVED", 3, [[1, 20, 20], [2, 16, 16], [15, 8, 8]]),
  order(1034, 1, "RECEIVED", 3, [[1, 15, 15], [6, 9, 9], [13, 5, 5]]),
];
