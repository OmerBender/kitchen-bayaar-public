/** Mirrors backend/app/schemas/*. Keep in sync; phase 7 may generate this from OpenAPI. */

export type UserRole = "SUPPLIER" | "CUSTOMER";
export type ProductCategory = "SANDWICH" | "SALAD" | "SIDE" | "EVENING";
/** Display order of the catalog categories (mirrors backend CATEGORY_ORDER). */
export const CATEGORIES: ProductCategory[] = ["SANDWICH", "SALAD", "SIDE", "EVENING"];
export type ProductRequestStatus = "PENDING" | "APPROVED" | "REJECTED";
export type OrderStatus = "DRAFT" | "SUBMITTED" | "PREPARING" | "READY" | "RECEIVED" | "REJECTED";
export type DocumentKind = "WORK_LIST" | "DELIVERY_NOTE" | "SIGNED_RECEIPT";

export interface Branch {
  id: number;
  code: string;
  display_name: string;
}

export interface Me {
  id: number;
  username: string;
  role: UserRole;
  branch: Branch | null;
  csrf_token: string;
  /** True when this login was made with "remember me" (long-lived session on this device). */
  remembered: boolean;
}

// ---- user management (kitchen only; mirrors backend/app/schemas/admin.py) ----
export interface ManagedUser {
  id: number;
  username: string;
  role: UserRole;
  branch: Branch | null;
  active: boolean;
  created_at: string;
  last_login_at: string | null;
  /** null = never changed since the account was created */
  password_changed_at: string | null;
  /** logins that are still valid right now, on any device */
  active_sessions: number;
}

export interface PasswordPolicy {
  min_length: number;
  /** Hebrew sentence for the form */
  hint: string;
}

export interface PasswordChangeResult {
  user_id: number;
  sessions_revoked: number;
  /** the manager changed their own password: that session is over too, sign in again */
  self_changed: boolean;
}

export interface SessionsRevoked {
  user_id: number;
  sessions_revoked: number;
}

export interface Product {
  id: number;
  name: string;
  category: ProductCategory;
  active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProductRequest {
  id: number;
  branch_id: number;
  requested_by: number;
  name: string;
  category: ProductCategory;
  status: ProductRequestStatus;
  resolved_product_id: number | null;
  created_at: string;
  reviewed_at: string | null;
  reviewed_by: number | null;
}

export interface OrderItemIn {
  product_id?: number;
  product_request_id?: number;
  new_product?: { name: string; category: ProductCategory };
  quantity: number;
}

export interface OrderCreate {
  items: OrderItemIn[];
  notes?: string | null;
  idempotency_key?: string;
}

export interface OrderItem {
  id: number;
  product_id: number | null;
  product_request_id: number | null;
  product_name_snapshot: string;
  category_snapshot: ProductCategory;
  requested_quantity: number;
  supplied_quantity: number | null;
  change_reason: string | null;
  sort_order: number;
}

export interface OrderEvent {
  id: number;
  event_type: string;
  old_status: OrderStatus | null;
  new_status: OrderStatus | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface OrderSummary {
  id: number;
  branch: Branch;
  status: OrderStatus;
  submitted_at: string | null;
  preparation_started_at: string | null;
  finalized_at: string | null;
  received_at: string | null;
  item_count: number;
  requested_units: number;
  supplied_units: number | null;
  has_changes: boolean;
  version: number;
}

export interface OrderDetail extends OrderSummary {
  customer_notes: string | null;
  kitchen_notes: string | null;
  rejection_reason: string | null;
  items: OrderItem[];
  events: OrderEvent[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ItemAdjustment {
  item_id: number;
  supplied_quantity: number;
  change_reason?: string | null;
}

export interface ItemsAdjustRequest {
  items: ItemAdjustment[];
  expected_version: number;
  kitchen_notes?: string | null;
}

export interface ReceiveRequest {
  receiver_name: string;
  signature_png: string;
}

export interface Receipt {
  order_id: number;
  receiver_name: string;
  signed_at: string;
  signature_sha256: string;
  /** Prototype only: the mock keeps the drawn PNG so the on-screen receipt can show it.
   *  The real signed receipt is a server-generated PDF. */
  signature_data_url?: string;
}

// ---- analytics (kitchen only) ----
export type AnalyticsView = "month" | "year";

export interface AnalyticsFilters {
  view: AnalyticsView;
  year: number;
  month?: number;
  branch_id?: number;
  product_id?: number;
  product_request_id?: number;
  category?: ProductCategory;
}

export interface Measures {
  requested_units: number;
  supplied_units: number;
  shortage_units: number;
  fulfillment_rate: number | null;
  order_count: number;
}

export interface AnalyticsBucket extends Measures {
  key: string;
  label: string;
}

export interface AnalyticsSummary extends Measures {
  view: AnalyticsView;
  year: number;
  month: number | null;
  period_start: string;
  period_end: string;
}

export interface AnalyticsTimeseries {
  view: AnalyticsView;
  year: number;
  month: number | null;
  timezone: string;
  buckets: AnalyticsBucket[];
}

export interface AnalyticsProductRow extends Measures {
  product_id: number | null;
  product_request_id: number | null;
  name: string;
  category: ProductCategory;
  active: boolean | null;
}

export interface ProductOption {
  product_id: number | null;
  product_request_id: number | null;
  name: string;
  category: ProductCategory;
  active: boolean | null;
}

export interface RankingFilters {
  view: AnalyticsView;
  year: number;
  month?: number;
  branch_id?: number;
  search?: string;
  sort: "desc" | "asc";
}

export interface NotSuppliedRow extends ProductOption {
  requested_units: number;
  reason: "ordered_not_supplied" | "not_ordered";
}

export interface RankingSummary {
  total_supplied_units: number;
  distinct_products: number;
  top: AnalyticsProductRow[];
  bottom: AnalyticsProductRow[];
  top_tied: boolean;
  bottom_tied: boolean;
}

export interface RankingOut {
  view: AnalyticsView;
  year: number;
  month: number | null;
  branch_id: number | null;
  sort: "desc" | "asc";
  search: string | null;
  summary: RankingSummary;
  supplied: AnalyticsProductRow[];
  not_supplied: NotSuppliedRow[];
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: unknown;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}
