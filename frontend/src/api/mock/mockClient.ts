import { CATEGORIES } from "../types";
import type { ApiClient } from "../client";
import { ApiError, type AnalyticsFilters, type ManagedUser, type Me, type OrderDetail, type OrderItem, type Product, type ProductRequest, type RankingFilters, type Receipt } from "../types";
import { mockProductOptions, mockProducts, mockRanking, mockSummary, mockTimeseries } from "./analytics";
import * as seed from "./seed";

/**
 * In-memory implementation of the API with the same rules the backend enforces (status
 * machine, branch isolation, mandatory change reasons, idempotency). State is shared across the
 * three demo personas in one browser tab, so an order submitted by a branch appears for the
 * kitchen immediately.
 */
const LATENCY_MS = 180;
const delay = <T,>(v: T): Promise<T> => new Promise((r) => setTimeout(() => r(v), LATENCY_MS));
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v));
const now = () => new Date().toISOString();

const STATUS_HE: Record<OrderDetail["status"], string> = {
  DRAFT: "טיוטה",
  SUBMITTED: "נשלחה",
  PREPARING: "בהכנה",
  READY: "מוכנה",
  RECEIVED: "התקבלה",
  REJECTED: "נדחתה",
};

type Listener = () => void;

export class MockApiClient implements ApiClient {
  private user: Me | null = null;
  private products: Product[] = clone(seed.products);
  private requests: ProductRequest[] = clone(seed.productRequests);
  private orders: OrderDetail[] = clone(seed.orders);
  private receipts = new Map<number, Receipt>();
  private nextId = { product: 100, request: 100, order: 1043, item: 500000, event: 900000 };
  private listeners = new Set<Listener>();
  // Prototype-only account state (the real system keeps Argon2id hashes and sessions server-side).
  private passwords: Record<string, string> = { ...seed.demoPasswords };
  private accountMeta: Record<string, { last_login_at: string | null; password_changed_at: string | null; sessions: number }> = {
    kitchen: { last_login_at: null, password_changed_at: null, sessions: 0 },
    "rosh-haayin": { last_login_at: null, password_changed_at: null, sessions: 0 },
    "ramat-hasharon": { last_login_at: null, password_changed_at: null, sessions: 0 },
  };

  /** Demo only: the demo-accounts box on the login page shows the current prototype passwords. */
  get currentDemoPasswords(): Readonly<Record<string, string>> {
    return this.passwords;
  }

  /** Demo only: back to the seeded week (the signed-in user is kept). */
  reset() {
    this.products = clone(seed.products);
    this.requests = clone(seed.productRequests);
    this.orders = clone(seed.orders);
    this.receipts.clear();
    this.passwords = { ...seed.demoPasswords };
    this.emit();
  }
  subscribe(fn: Listener) {
    this.listeners.add(fn);
    return () => void this.listeners.delete(fn);
  }
  private emit() {
    this.listeners.forEach((l) => l());
  }

  // ---- helpers --------------------------------------------------------------------------
  private requireUser(): Me {
    if (!this.user) throw new ApiError(401, "unauthenticated", "נדרשת התחברות למערכת");
    return this.user;
  }
  private requireSupplier(): Me {
    const u = this.requireUser();
    if (u.role !== "SUPPLIER") throw new ApiError(403, "forbidden", "אין לך הרשאה לבצע פעולה זו");
    return u;
  }
  private requireCustomer(): Me {
    const u = this.requireUser();
    if (u.role !== "CUSTOMER" || !u.branch) throw new ApiError(403, "forbidden", "אין לך הרשאה לבצע פעולה זו");
    return u;
  }
  private visibleOrder(id: number): OrderDetail {
    const u = this.requireUser();
    const o = this.orders.find((x) => x.id === id);
    if (!o || (u.role === "CUSTOMER" && o.branch.id !== u.branch!.id)) {
      throw new ApiError(404, "order_not_found", "ההזמנה לא נמצאה");
    }
    return o;
  }
  private recompute(o: OrderDetail) {
    const known = o.items.length > 0 && o.items.every((i) => i.supplied_quantity !== null);
    o.item_count = o.items.length;
    o.requested_units = o.items.reduce((s, i) => s + i.requested_quantity, 0);
    o.supplied_units = known ? o.items.reduce((s, i) => s + (i.supplied_quantity ?? 0), 0) : null;
    o.has_changes = o.items.some((i) => i.supplied_quantity !== null && i.supplied_quantity !== i.requested_quantity);
  }
  private event(o: OrderDetail, type: string, oldS: OrderDetail["status"] | null, newS: OrderDetail["status"] | null, payload: Record<string, unknown> = {}) {
    o.events.push({ id: this.nextId.event++, event_type: type, old_status: oldS, new_status: newS, payload, created_at: now() });
    o.version += 1;
  }
  private forViewer(o: OrderDetail): OrderDetail {
    const u = this.requireUser();
    const c = clone(o);
    if (u.role === "CUSTOMER") {
      c.events = c.events.filter((e) => !["ITEM_ADJUSTED", "KITCHEN_NOTES_UPDATED"].includes(e.event_type));
    }
    return c;
  }

  // ---- auth ---------------------------------------------------------------------------------
  // Same contract as the backend: one service, two portals, one generic error for a wrong
  // password, an unknown user or a valid account on the wrong portal.
  private authenticate(username: string, password: string, portalRole: Me["role"], remember: boolean): Me {
    const u = Object.values(seed.users).find((x) => x.username === username.trim());
    const ok = !!u && this.passwords[u.username] === password && u.role === portalRole;
    if (!ok) throw new ApiError(401, "invalid_credentials", "שם המשתמש או הסיסמה שגויים");
    this.user = { ...clone(u!), remembered: remember };
    const meta = this.accountMeta[u!.username];
    meta.last_login_at = now();
    meta.sessions += 1;
    this.persistSession();
    this.emit();
    return clone(this.user);
  }
  async loginBranch(username: string, password: string, remember = false) {
    return delay(this.authenticate(username, password, "CUSTOMER", remember));
  }
  async loginKitchen(username: string, password: string, remember = false) {
    return delay(this.authenticate(username, password, "SUPPLIER", remember));
  }
  async logout() {
    if (this.user) this.accountMeta[this.user.username].sessions = Math.max(0, this.accountMeta[this.user.username].sessions - 1);
    this.user = null;
    this.persistSession();
    this.emit();
    return delay(undefined);
  }

  // ---- user management (kitchen only) ----------------------------------------------------
  // Same rules as the backend: the manager's own password is required, the new password must
  // pass the policy and differ from every account's current one, and every session of that
  // account ends (the manager's own included when they change their own password).
  private managedUser(u: Me): ManagedUser {
    const meta = this.accountMeta[u.username];
    return {
      id: u.id,
      username: u.username,
      role: u.role,
      branch: u.branch,
      active: true,
      created_at: "2026-01-01T06:00:00Z",
      last_login_at: meta.last_login_at,
      password_changed_at: meta.password_changed_at,
      active_sessions: meta.sessions,
    };
  }
  async listUsers() {
    this.requireSupplier();
    const order = (u: Me) => (u.role === "SUPPLIER" ? 0 : 1);
    return delay(
      Object.values(seed.users)
        .sort((a, b) => order(a) - order(b) || a.username.localeCompare(b.username))
        .map((u) => this.managedUser(u)),
    );
  }
  async passwordPolicy() {
    this.requireSupplier();
    return delay({ min_length: 8, hint: "לפחות 8 תווים, לא שם המשתמש ולא סיסמה נפוצה (כמו 123456 או password). מותר להשתמש בסיסמה פשוטה שקל לזכור." });
  }
  async changePassword(userId: number, currentPassword: string, newPassword: string) {
    const me = this.requireSupplier();
    const target = Object.values(seed.users).find((u) => u.id === userId);
    if (!target) throw new ApiError(404, "user_not_found", "המשתמש לא נמצא");
    if (this.passwords[me.username] !== currentPassword) throw new ApiError(403, "reauth_failed", "הסיסמה הנוכחית שלך שגויה");
    if (newPassword.length < 8) throw new ApiError(422, "password_rejected", "הסיסמה חייבת להכיל לפחות 8 תווים.");
    if (newPassword !== newPassword.trim()) throw new ApiError(422, "password_rejected", "הסיסמה לא יכולה להתחיל או להסתיים ברווח.");
    if (newPassword.toLowerCase().includes(target.username.toLowerCase())) throw new ApiError(422, "password_rejected", "הסיסמה לא יכולה להכיל את שם המשתמש.");
    if (/^(password|123456|qwerty|12345678)/i.test(newPassword)) throw new ApiError(422, "password_rejected", "הסיסמה נפוצה מדי וקלה לניחוש, יש לבחור סיסמה אחרת.");
    if (this.passwords[target.username] === newPassword) throw new ApiError(422, "password_rejected", "הסיסמה החדשה זהה לסיסמה הנוכחית של המשתמש.");
    if (Object.entries(this.passwords).some(([name, pw]) => name !== target.username && pw === newPassword)) {
      throw new ApiError(422, "password_rejected", "סיסמה זו כבר משמשת משתמש אחר במערכת; לכל חשבון חייבת להיות סיסמה משלו.");
    }
    this.passwords[target.username] = newPassword;
    const meta = this.accountMeta[target.username];
    const revoked = meta.sessions;
    meta.sessions = 0;
    meta.password_changed_at = now();
    const selfChanged = target.id === me.id;
    if (selfChanged) {
      this.user = null;
      this.persistSession();
    }
    this.emit();
    return delay({ user_id: target.id, sessions_revoked: revoked, self_changed: selfChanged });
  }
  async revokeSessions(userId: number) {
    const me = this.requireSupplier();
    const target = Object.values(seed.users).find((u) => u.id === userId);
    if (!target) throw new ApiError(404, "user_not_found", "המשתמש לא נמצא");
    const meta = this.accountMeta[target.username];
    const keep = target.id === me.id ? 1 : 0; // the manager's own current session stays
    const revoked = Math.max(0, meta.sessions - keep);
    meta.sessions = keep;
    this.emit();
    return delay({ user_id: target.id, sessions_revoked: revoked });
  }
  async me() {
    if (!this.user) this.restoreSession();
    return delay(this.user ? clone(this.user) : null);
  }
  // Survive a page reload within the tab (the real app has a server-side session cookie).
  private persistSession() {
    try {
      if (this.user) sessionStorage.setItem("demo-session", this.user.username);
      else sessionStorage.removeItem("demo-session");
    } catch {
      /* storage unavailable: login simply does not survive a reload */
    }
  }
  private restoreSession() {
    try {
      const name = sessionStorage.getItem("demo-session");
      const u = name ? Object.values(seed.users).find((x) => x.username === name) : undefined;
      if (u) this.user = clone(u);
    } catch {
      /* ignore */
    }
  }

  // ---- catalog ------------------------------------------------------------------------------
  async listProducts(params: { category?: Product["category"]; search?: string; active?: "true" | "false" | "all" } = {}) {
    const u = this.requireUser();
    const active = u.role === "CUSTOMER" ? "true" : (params.active ?? "true");
    let list = this.products.filter((p) => (active === "all" ? true : p.active === (active === "true")));
    if (params.category) list = list.filter((p) => p.category === params.category);
    if (params.search) list = list.filter((p) => p.name.includes(params.search!.trim()));
    list = [...list].sort((a, b) => (a.category === b.category ? a.name.localeCompare(b.name, "he") : CATEGORIES.indexOf(a.category) - CATEGORIES.indexOf(b.category)));
    return delay(clone(list));
  }
  async createProduct(data: { name: string; category: Product["category"] }) {
    this.requireSupplier();
    const name = data.name.trim().replace(/\s+/g, " ");
    if (!name) throw new ApiError(422, "validation_error", "הנתונים שנשלחו אינם תקינים");
    if (this.products.some((p) => p.active && p.name.toLowerCase() === name.toLowerCase())) {
      throw new ApiError(409, "product_name_exists", "קיים כבר מוצר פעיל בשם זה");
    }
    const p: Product = { id: this.nextId.product++, name, category: data.category, active: true, created_at: now(), updated_at: now() };
    this.products.push(p);
    this.emit();
    return delay(clone(p));
  }
  async updateProduct(id: number, data: Partial<Pick<Product, "name" | "category" | "active">>) {
    this.requireSupplier();
    const p = this.products.find((x) => x.id === id);
    if (!p) throw new ApiError(404, "product_not_found", "המוצר לא נמצא");
    const newName = data.name?.trim() ?? p.name;
    const newActive = data.active ?? p.active;
    if (newActive && this.products.some((x) => x.id !== id && x.active && x.name.toLowerCase() === newName.toLowerCase())) {
      throw new ApiError(409, "product_name_exists", "קיים כבר מוצר פעיל בשם זה");
    }
    Object.assign(p, { name: newName, category: data.category ?? p.category, active: newActive, updated_at: now() });
    this.emit();
    return delay(clone(p));
  }

  // ---- product requests ----------------------------------------------------------------------
  async listProductRequests() {
    const u = this.requireUser();
    const list = this.requests.filter((r) => u.role === "SUPPLIER" || r.branch_id === u.branch!.id);
    return delay(clone([...list].sort((a, b) => b.created_at.localeCompare(a.created_at))));
  }
  async createProductRequest(data: { name: string; category: Product["category"] }) {
    const u = this.requireCustomer();
    const r: ProductRequest = {
      id: this.nextId.request++,
      branch_id: u.branch!.id,
      requested_by: u.id,
      name: data.name.trim(),
      category: data.category,
      status: "PENDING",
      resolved_product_id: null,
      created_at: now(),
      reviewed_at: null,
      reviewed_by: null,
    };
    this.requests.push(r);
    this.emit();
    return delay(clone(r));
  }
  async approveProductRequest(id: number, productId?: number) {
    const u = this.requireSupplier();
    const r = this.requests.find((x) => x.id === id);
    if (!r) throw new ApiError(404, "product_request_not_found", "הצעת המוצר לא נמצאה");
    if (r.status !== "PENDING") throw new ApiError(409, "product_request_already_reviewed", "הצעת המוצר כבר טופלה");
    let product = productId ? this.products.find((p) => p.id === productId) : undefined;
    if (!product) {
      product = this.products.find((p) => p.active && p.name.toLowerCase() === r.name.toLowerCase());
      if (!product) {
        product = { id: this.nextId.product++, name: r.name, category: r.category, active: true, created_at: now(), updated_at: now() };
        this.products.push(product);
      }
    }
    Object.assign(r, { status: "APPROVED", resolved_product_id: product.id, reviewed_at: now(), reviewed_by: u.id });
    this.emit();
    return delay(clone(r));
  }
  async rejectProductRequest(id: number) {
    const u = this.requireSupplier();
    const r = this.requests.find((x) => x.id === id);
    if (!r) throw new ApiError(404, "product_request_not_found", "הצעת המוצר לא נמצאה");
    if (r.status !== "PENDING") throw new ApiError(409, "product_request_already_reviewed", "הצעת המוצר כבר טופלה");
    Object.assign(r, { status: "REJECTED", reviewed_at: now(), reviewed_by: u.id });
    this.emit();
    return delay(clone(r));
  }

  // ---- orders ------------------------------------------------------------------------------------
  async createOrder(data: Parameters<ApiClient["createOrder"]>[0]) {
    const u = this.requireCustomer();
    if (data.idempotency_key) {
      const existing = this.orders.find((o) => o.branch.id === u.branch!.id && (o as OrderDetail & { idempotency_key?: string }).idempotency_key === data.idempotency_key);
      if (existing) return delay(this.forViewer(existing));
    }
    if (!data.items.length) throw new ApiError(422, "validation_error", "ההזמנה ריקה");
    const items: OrderItem[] = [];
    const seen = new Set<string>();
    data.items.forEach((it, i) => {
      if (!Number.isInteger(it.quantity) || it.quantity <= 0) throw new ApiError(422, "validation_error", "הכמות חייבת להיות מספר שלם חיובי");
      let name: string, category: Product["category"], productId: number | null = null, requestId: number | null = null, key: string;
      if (it.new_product) {
        const r: ProductRequest = { id: this.nextId.request++, branch_id: u.branch!.id, requested_by: u.id, name: it.new_product.name.trim(), category: it.new_product.category, status: "PENDING", resolved_product_id: null, created_at: now(), reviewed_at: null, reviewed_by: null };
        this.requests.push(r);
        name = r.name; category = r.category; requestId = r.id; key = `r${r.id}`;
      } else if (it.product_request_id) {
        const r = this.requests.find((x) => x.id === it.product_request_id && x.branch_id === u.branch!.id);
        if (!r) throw new ApiError(404, "product_request_not_found", "הצעת המוצר לא נמצאה");
        if (r.status === "REJECTED") throw new ApiError(422, "product_request_rejected", `הצעת המוצר '${r.name}' נדחתה ואינה ניתנת להזמנה`);
        name = r.name; category = r.category; requestId = r.id; key = `r${r.id}`;
      } else {
        const p = this.products.find((x) => x.id === it.product_id);
        if (!p) throw new ApiError(404, "product_not_found", "המוצר לא נמצא");
        if (!p.active) throw new ApiError(422, "product_inactive", `המוצר '${p.name}' אינו פעיל ולא ניתן להזמינו`);
        name = p.name; category = p.category; productId = p.id; key = `p${p.id}`;
      }
      if (seen.has(key)) throw new ApiError(422, "duplicate_item", `המוצר '${name}' מופיע יותר מפעם אחת בהזמנה`);
      seen.add(key);
      items.push({ id: this.nextId.item++, product_id: productId, product_request_id: requestId, product_name_snapshot: name, category_snapshot: category, requested_quantity: it.quantity, supplied_quantity: null, change_reason: null, sort_order: i });
    });
    const o: OrderDetail & { idempotency_key?: string } = {
      id: this.nextId.order++,
      branch: clone(u.branch!),
      status: "SUBMITTED",
      submitted_at: now(),
      preparation_started_at: null,
      finalized_at: null,
      received_at: null,
      item_count: 0,
      requested_units: 0,
      supplied_units: null,
      has_changes: false,
      version: 1,
      customer_notes: data.notes?.trim() || null,
      kitchen_notes: null,
      rejection_reason: null,
      items,
      events: [{ id: this.nextId.event++, event_type: "ORDER_SUBMITTED", old_status: null, new_status: "SUBMITTED", payload: { item_count: items.length }, created_at: now() }],
      idempotency_key: data.idempotency_key,
    };
    this.recompute(o);
    this.orders.unshift(o);
    this.emit();
    return delay(this.forViewer(o));
  }
  async listOrders(params: { status?: OrderDetail["status"]; page?: number; page_size?: number } = {}) {
    const u = this.requireUser();
    let list = this.orders.filter((o) => u.role === "SUPPLIER" || o.branch.id === u.branch!.id);
    if (params.status) list = list.filter((o) => o.status === params.status);
    list = [...list].sort((a, b) => (b.submitted_at ?? "").localeCompare(a.submitted_at ?? ""));
    const page = params.page ?? 1, size = params.page_size ?? 20;
    const items = list.slice((page - 1) * size, page * size).map(({ items: _i, events: _e, ...rest }) => rest);
    return delay(clone({ items, total: list.length, page, page_size: size }));
  }
  async getOrder(id: number) {
    return delay(this.forViewer(this.visibleOrder(id)));
  }

  // ---- kitchen --------------------------------------------------------------------------------------
  private kitchenOrder(id: number, ...allowed: OrderDetail["status"][]): OrderDetail {
    this.requireSupplier();
    const o = this.orders.find((x) => x.id === id);
    if (!o) throw new ApiError(404, "order_not_found", "ההזמנה לא נמצאה");
    if (o.status === "READY" || o.status === "RECEIVED") {
      if (!allowed.includes(o.status)) throw new ApiError(409, "already_finalized", "ההזמנה כבר אושרה סופית");
    }
    if (!allowed.includes(o.status)) throw new ApiError(409, "invalid_status", `לא ניתן לבצע את הפעולה: ההזמנה במצב '${STATUS_HE[o.status]}'`);
    return o;
  }
  async startOrder(id: number) {
    const o = this.kitchenOrder(id, "SUBMITTED");
    o.items.forEach((i) => (i.supplied_quantity ??= i.requested_quantity));
    o.status = "PREPARING";
    o.preparation_started_at = now();
    this.event(o, "PREPARATION_STARTED", "SUBMITTED", "PREPARING");
    this.recompute(o);
    this.emit();
    return delay(this.forViewer(o));
  }
  async adjustItems(id: number, data: Parameters<ApiClient["adjustItems"]>[1]) {
    const o = this.kitchenOrder(id, "PREPARING");
    if (o.version !== data.expected_version) throw new ApiError(409, "version_conflict", "ההזמנה עודכנה בינתיים, יש לרענן ולנסות שוב");
    const changes: Array<[OrderItem, number, string | null]> = [];
    for (const adj of data.items) {
      const item = o.items.find((i) => i.id === adj.item_id);
      if (!item) throw new ApiError(422, "item_not_in_order", "אחד הפריטים אינו שייך להזמנה זו");
      if (!Number.isInteger(adj.supplied_quantity) || adj.supplied_quantity < 0) throw new ApiError(422, "validation_error", "כמות לא תקינה");
      const reason = adj.change_reason?.trim() || item.change_reason;
      if (adj.supplied_quantity !== item.requested_quantity && !reason) {
        throw new ApiError(422, "change_reason_required", `נדרשת סיבת שינוי עבור '${item.product_name_snapshot}' כאשר הכמות שסופקה שונה מהמבוקשת`);
      }
      const finalReason = adj.supplied_quantity === item.requested_quantity ? null : reason;
      if (adj.supplied_quantity !== item.supplied_quantity || finalReason !== item.change_reason) changes.push([item, adj.supplied_quantity, finalReason]);
    }
    const notesChanged = data.kitchen_notes !== undefined && data.kitchen_notes !== null && data.kitchen_notes !== o.kitchen_notes;
    if (!changes.length && !notesChanged) return delay(this.forViewer(o));
    for (const [item, qty, reason] of changes) {
      const old = item.supplied_quantity;
      item.supplied_quantity = qty;
      item.change_reason = reason;
      o.events.push({ id: this.nextId.event++, event_type: "ITEM_ADJUSTED", old_status: null, new_status: null, payload: { item_id: item.id, product_name: item.product_name_snapshot, old_supplied_quantity: old, new_supplied_quantity: qty, change_reason: reason }, created_at: now() });
    }
    if (notesChanged) {
      o.events.push({ id: this.nextId.event++, event_type: "KITCHEN_NOTES_UPDATED", old_status: null, new_status: null, payload: {}, created_at: now() });
      o.kitchen_notes = data.kitchen_notes ?? null;
    }
    o.version += 1;
    this.recompute(o);
    this.emit();
    return delay(this.forViewer(o));
  }
  async finalizeOrder(id: number, expectedVersion?: number) {
    const o = this.kitchenOrder(id, "PREPARING");
    if (expectedVersion !== undefined && o.version !== expectedVersion) throw new ApiError(409, "version_conflict", "ההזמנה עודכנה בינתיים, יש לרענן ולנסות שוב");
    if (o.items.some((i) => i.supplied_quantity === null)) throw new ApiError(422, "supplied_quantity_missing", "חסרה כמות שסופקה");
    o.status = "READY";
    o.finalized_at = now();
    this.event(o, "ORDER_FINALIZED", "PREPARING", "READY", { requested_units: o.requested_units, supplied_units: o.supplied_units });
    this.recompute(o);
    this.emit();
    return delay(this.forViewer(o));
  }
  async rejectOrder(id: number, reason: string) {
    const o = this.kitchenOrder(id, "SUBMITTED", "PREPARING");
    if (!reason.trim()) throw new ApiError(422, "validation_error", "נדרשת סיבת דחייה");
    const old = o.status;
    o.status = "REJECTED";
    o.rejection_reason = reason.trim();
    this.event(o, "ORDER_REJECTED", old, "REJECTED", { reason: o.rejection_reason });
    this.emit();
    return delay(this.forViewer(o));
  }

  // ---- delivery ---------------------------------------------------------------------------------------
  async receiveOrder(id: number, data: Parameters<ApiClient["receiveOrder"]>[1]) {
    const u = this.requireCustomer();
    const o = this.visibleOrder(id);
    if (o.status === "RECEIVED") throw new ApiError(409, "already_received", "אישור הקבלה להזמנה זו כבר נרשם");
    if (o.status !== "READY") throw new ApiError(409, "invalid_status", "ניתן לאשר קבלה רק להזמנה שאושרה סופית על ידי המטבח");
    if (data.receiver_name.trim().length < 2) throw new ApiError(422, "validation_error", "יש להזין שם מלא");
    if (!data.signature_png || data.signature_png.length < 2000) throw new ApiError(422, "invalid_signature", "החתימה ריקה, יש לחתום לפני האישור");
    o.status = "RECEIVED";
    o.received_at = now();
    this.event(o, "ORDER_RECEIVED", "READY", "RECEIVED", { receiver_name: data.receiver_name.trim(), recorded_by: u.id });
    this.receipts.set(o.id, {
      order_id: o.id,
      receiver_name: data.receiver_name.trim(),
      signed_at: o.received_at,
      signature_sha256: Math.random().toString(16).slice(2).padEnd(64, "0"),
      signature_data_url: data.signature_png,
    });
    this.emit();
    return delay(this.forViewer(o));
  }
  async getReceipt(id: number) {
    const o = this.visibleOrder(id);
    const r = this.receipts.get(o.id);
    if (!r) {
      // seeded RECEIVED orders: a receipt without a stored image
      const ev = o.events.find((e) => e.event_type === "ORDER_RECEIVED");
      if (!ev) return delay(null);
      return delay({ order_id: o.id, receiver_name: String(ev.payload.receiver_name || "דנה כהן"), signed_at: ev.created_at, signature_sha256: "seed".padEnd(64, "0") });
    }
    return delay(clone(r));
  }
  documentUrl() {
    return null; // no server in the prototype: the UI shows a print-ready document instead
  }

  // ---- analytics (kitchen only) ------------------------------------------------------------------
  private analyticsGuard(f: AnalyticsFilters) {
    this.requireSupplier();
    if (f.view === "month" && !f.month) throw new ApiError(422, "validation_error", "יש לבחור חודש");
  }
  async analyticsSummary(f: AnalyticsFilters) {
    this.analyticsGuard(f);
    return delay(mockSummary(this.orders, f));
  }
  async analyticsTimeseries(f: AnalyticsFilters) {
    this.analyticsGuard(f);
    return delay(mockTimeseries(this.orders, f));
  }
  async analyticsProducts(f: AnalyticsFilters) {
    this.analyticsGuard(f);
    return delay(mockProducts(this.orders, this.products, f));
  }
  async analyticsProductOptions() {
    this.requireSupplier();
    return delay(mockProductOptions(this.orders, this.products));
  }
  async analyticsProductsRanking(f: RankingFilters) {
    this.requireSupplier();
    if (f.view === "month" && !f.month) throw new ApiError(422, "validation_error", "יש לבחור חודש");
    return delay(mockRanking(this.orders, this.products, f));
  }
}
