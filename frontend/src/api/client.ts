import type {
  AnalyticsFilters,
  AnalyticsProductRow,
  AnalyticsSummary,
  AnalyticsTimeseries,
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
} from "./types";

/**
 * The one seam between UI and server. The prototype plugs in an in-memory mock; phase 7 plugs in
 * an HTTP implementation against /api/v1 with the session cookie and X-CSRF-Token header.
 */
export interface ApiClient {
  // auth. `remember` = "זכור אותי": a long-lived session on this device (30 days) instead of a
  // normal one (12 hours, ended by inactivity). Logout ends either kind.
  loginBranch(username: string, password: string, remember?: boolean): Promise<Me>;
  loginKitchen(username: string, password: string, remember?: boolean): Promise<Me>;
  logout(): Promise<void>;
  me(): Promise<Me | null>;

  // user management (kitchen only; every call is 403 for a branch user)
  listUsers(): Promise<ManagedUser[]>;
  passwordPolicy(): Promise<PasswordPolicy>;
  /** Needs the signed-in manager's own current password. Ends every session of that account. */
  changePassword(userId: number, currentPassword: string, newPassword: string): Promise<PasswordChangeResult>;
  /** Sign that account out of every device (the manager's own current session is kept). */
  revokeSessions(userId: number): Promise<SessionsRevoked>;

  // catalog
  listProducts(params?: { category?: ProductCategory; search?: string; active?: "true" | "false" | "all" }): Promise<Product[]>;
  createProduct(data: { name: string; category: ProductCategory }): Promise<Product>;
  updateProduct(id: number, data: Partial<Pick<Product, "name" | "category" | "active">>): Promise<Product>;

  // product requests
  listProductRequests(): Promise<ProductRequest[]>;
  createProductRequest(data: { name: string; category: ProductCategory }): Promise<ProductRequest>;
  approveProductRequest(id: number, productId?: number): Promise<ProductRequest>;
  rejectProductRequest(id: number): Promise<ProductRequest>;

  // orders
  createOrder(data: OrderCreate): Promise<OrderDetail>;
  listOrders(params?: { status?: OrderStatus; page?: number; page_size?: number }): Promise<Page<OrderSummary>>;
  getOrder(id: number): Promise<OrderDetail>;

  // kitchen
  startOrder(id: number): Promise<OrderDetail>;
  adjustItems(id: number, data: ItemsAdjustRequest): Promise<OrderDetail>;
  finalizeOrder(id: number, expectedVersion?: number): Promise<OrderDetail>;
  rejectOrder(id: number, reason: string): Promise<OrderDetail>;

  // analytics (kitchen only; every call is 403 for a branch user)
  analyticsSummary(f: AnalyticsFilters): Promise<AnalyticsSummary>;
  analyticsTimeseries(f: AnalyticsFilters): Promise<AnalyticsTimeseries>;
  analyticsProducts(f: AnalyticsFilters): Promise<AnalyticsProductRow[]>;
  analyticsProductOptions(): Promise<ProductOption[]>;
  analyticsProductsRanking(f: RankingFilters): Promise<RankingOut>;

  // delivery & documents
  receiveOrder(id: number, data: ReceiveRequest): Promise<OrderDetail>;
  getReceipt(id: number): Promise<Receipt | null>;
  /** URL of the server-generated PDF, or null when there is no server (prototype). */
  documentUrl(id: number, kind: "work-pdf" | "delivery-pdf" | "receipt-pdf"): string | null;
}
