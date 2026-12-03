import { isUserActive, trackActivity } from "@/lib/activity";
import type { ApiClient } from "../client";
import { ApiError } from "../types";
import type {
  AnalyticsFilters,
  AnalyticsProductRow,
  AnalyticsSummary,
  AnalyticsTimeseries,
  ApiErrorBody,
  ItemsAdjustRequest,
  ManagedUser,
  Me,
  OrderCreate,
  OrderDetail,
  OrderStatus,
  OrderSummary,
  Page,
  PasswordChangeResult,
  PasswordPolicy,
  Product,
  ProductCategory,
  ProductOption,
  ProductRequest,
  RankingFilters,
  RankingOut,
  Receipt,
  ReceiveRequest,
  SessionsRevoked,
} from "../types";

/** Fired when the server says the session is gone (401 outside login/me). The auth layer
 *  listens and sends the person back to the login screen of their portal. */
export type SessionListener = () => void;

const NETWORK_MESSAGE = "אין חיבור לשרת. בדקו את הרשת ונסו שוב.";
const SERVER_MESSAGE = "השרת החזיר שגיאה בלתי צפויה. נסו שוב בעוד רגע.";

type Query = Record<string, string | number | boolean | undefined | null>;

/**
 * Real client for the FastAPI backend under `/api/v1`.
 * - Auth is a server-side session in an HttpOnly cookie (path `/api`), so every request goes
 *   out with `credentials: "same-origin"`; nothing secret is ever stored in JS.
 * - Mutations carry `X-CSRF-Token`, learned from the login / `me` responses and kept in memory.
 *   A 403 `csrf_invalid` (e.g. after a server restart with a still-valid cookie) refreshes the
 *   token once via `me` and retries.
 * - Errors arrive as `{code, message}` in Hebrew and surface as `ApiError`.
 * - GETs made while nobody has touched the screen for a while carry `X-Background: 1`, so the
 *   automatic polling of an unattended screen does not keep a normal session alive (lib/activity).
 */
export class HttpApiClient implements ApiClient {
  private csrf: string | null = null;
  private listeners = new Set<SessionListener>();

  constructor(private readonly base: string = "/api/v1") {
    trackActivity();
  }

  onSessionLost(fn: SessionListener): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  // ---------------------------------------------------------------- transport

  private url(path: string, query?: Query): string {
    const qs = query
      ? Object.entries(query)
          .filter(([, v]) => v !== undefined && v !== null && v !== "")
          .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
          .join("&")
      : "";
    return `${this.base}${path}${qs ? `?${qs}` : ""}`;
  }

  private async request<T>(
    method: "GET" | "POST" | "PATCH" | "DELETE",
    path: string,
    opts: { body?: unknown; query?: Query; auth?: "optional" | "required"; retried?: boolean } = {},
  ): Promise<T> {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (opts.body !== undefined) headers["Content-Type"] = "application/json";
    if (method !== "GET" && this.csrf) headers["X-CSRF-Token"] = this.csrf;
    if (method === "GET" && !isUserActive()) headers["X-Background"] = "1";

    let res: Response;
    try {
      res = await fetch(this.url(path, opts.query), {
        method,
        headers,
        credentials: "same-origin",
        cache: "no-store",
        body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      });
    } catch {
      throw new ApiError(0, "network_error", NETWORK_MESSAGE);
    }

    if (res.status === 204) return undefined as T;

    let data: unknown = null;
    const text = await res.text();
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = null;
      }
    }

    if (res.ok) return data as T;

    const body = (data ?? {}) as Partial<ApiErrorBody>;
    const code = body.code ?? (res.status === 404 ? "not_found" : "http_error");
    const message = body.message ?? (res.status >= 500 ? SERVER_MESSAGE : `שגיאה ${res.status}`);

    if (res.status === 401 && opts.auth !== "optional") {
      this.csrf = null;
      this.listeners.forEach((fn) => fn());
    }
    if (res.status === 403 && code === "csrf_invalid" && !opts.retried) {
      // Token drifted (new session on another tab, server restart): learn it again and retry once.
      const me = await this.me();
      if (me) return this.request<T>(method, path, { ...opts, retried: true });
    }
    throw new ApiError(res.status, code, message);
  }

  private get<T>(path: string, query?: Query) {
    return this.request<T>("GET", path, { query });
  }
  private post<T>(path: string, body?: unknown) {
    return this.request<T>("POST", path, { body });
  }
  private patch<T>(path: string, body: unknown) {
    return this.request<T>("PATCH", path, { body });
  }

  // --------------------------------------------------------------------- auth

  private async login(portal: "branch" | "kitchen", username: string, password: string, remember: boolean): Promise<Me> {
    const me = await this.request<Me>("POST", `/auth/login/${portal}`, { body: { username, password, remember }, auth: "optional" });
    this.csrf = me.csrf_token;
    return me;
  }
  loginBranch(username: string, password: string, remember = false) {
    return this.login("branch", username, password, remember);
  }
  loginKitchen(username: string, password: string, remember = false) {
    return this.login("kitchen", username, password, remember);
  }
  async logout() {
    try {
      await this.request<void>("POST", "/auth/logout", { auth: "optional" });
    } catch (e) {
      // An already-dead session is still a successful logout from the person's point of view.
      if (!(e instanceof ApiError) || e.status !== 401) throw e;
    } finally {
      this.csrf = null;
    }
  }
  async me(): Promise<Me | null> {
    try {
      const me = await this.request<Me>("GET", "/auth/me", { auth: "optional" });
      this.csrf = me.csrf_token;
      return me;
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        this.csrf = null;
        return null;
      }
      throw e;
    }
  }

  // ---------------------------------------------------------- user management

  listUsers() {
    return this.get<ManagedUser[]>("/admin/users");
  }
  passwordPolicy() {
    return this.get<PasswordPolicy>("/admin/password-policy");
  }
  async changePassword(userId: number, currentPassword: string, newPassword: string) {
    const result = await this.post<PasswordChangeResult>(`/admin/users/${userId}/password`, {
      current_password: currentPassword,
      new_password: newPassword,
    });
    // The manager changed their own password: the server ended this session and cleared the
    // cookie, so forget the CSRF token too (the UI sends the person back to the login page).
    if (result.self_changed) this.csrf = null;
    return result;
  }
  revokeSessions(userId: number) {
    return this.post<SessionsRevoked>(`/admin/users/${userId}/sessions/revoke`);
  }

  // ------------------------------------------------------------------ catalog

  listProducts(params: { category?: ProductCategory; search?: string; active?: "true" | "false" | "all" } = {}) {
    return this.get<Product[]>("/products", params);
  }
  createProduct(data: { name: string; category: ProductCategory }) {
    return this.post<Product>("/products", data);
  }
  updateProduct(id: number, data: Partial<Pick<Product, "name" | "category" | "active">>) {
    return this.patch<Product>(`/products/${id}`, data);
  }

  listProductRequests() {
    return this.get<ProductRequest[]>("/product-requests");
  }
  createProductRequest(data: { name: string; category: ProductCategory }) {
    return this.post<ProductRequest>("/product-requests", data);
  }
  approveProductRequest(id: number, productId?: number) {
    return this.post<ProductRequest>(`/product-requests/${id}/approve`, productId ? { product_id: productId } : {});
  }
  rejectProductRequest(id: number) {
    return this.post<ProductRequest>(`/product-requests/${id}/reject`, {});
  }

  // ------------------------------------------------------------------- orders

  createOrder(data: OrderCreate) {
    return this.post<OrderDetail>("/orders", data);
  }
  listOrders(params: { status?: OrderStatus; page?: number; page_size?: number } = {}) {
    return this.get<Page<OrderSummary>>("/orders", params);
  }
  getOrder(id: number) {
    return this.get<OrderDetail>(`/orders/${id}`);
  }

  startOrder(id: number) {
    return this.post<OrderDetail>(`/orders/${id}/start`);
  }
  adjustItems(id: number, data: ItemsAdjustRequest) {
    return this.patch<OrderDetail>(`/orders/${id}/items`, data);
  }
  finalizeOrder(id: number, expectedVersion?: number) {
    return this.post<OrderDetail>(`/orders/${id}/finalize`, expectedVersion === undefined ? undefined : { expected_version: expectedVersion });
  }
  rejectOrder(id: number, reason: string) {
    return this.post<OrderDetail>(`/orders/${id}/reject`, { reason });
  }

  // ---------------------------------------------------------------- analytics

  analyticsSummary(f: AnalyticsFilters) {
    return this.get<AnalyticsSummary>("/analytics/summary", f as unknown as Query);
  }
  analyticsTimeseries(f: AnalyticsFilters) {
    return this.get<AnalyticsTimeseries>("/analytics/timeseries", f as unknown as Query);
  }
  analyticsProducts(f: AnalyticsFilters) {
    return this.get<AnalyticsProductRow[]>("/analytics/products", f as unknown as Query);
  }
  analyticsProductOptions() {
    return this.get<ProductOption[]>("/analytics/product-options");
  }
  analyticsProductsRanking(f: RankingFilters) {
    return this.get<RankingOut>("/analytics/products-ranking", f as unknown as Query);
  }

  // ------------------------------------------------------- delivery & documents

  receiveOrder(id: number, data: ReceiveRequest) {
    return this.post<OrderDetail>(`/orders/${id}/receive`, data);
  }
  async getReceipt(id: number): Promise<Receipt | null> {
    try {
      return await this.get<Receipt>(`/orders/${id}/receipt`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  }
  /** Server PDF. `inline` lets the browser show it in a tab; the default is a download. */
  documentUrl(id: number, kind: "work-pdf" | "delivery-pdf" | "receipt-pdf", inline = true): string {
    return this.url(`/orders/${id}/${kind}`, inline ? { inline: 1 } : undefined);
  }
}
