import { afterEach, describe, expect, it, vi } from "vitest";
import { _setLastActivity } from "@/lib/activity";
import { ApiError } from "../types";
import { HttpApiClient } from "./httpClient";

type Call = { url: string; init: RequestInit };

function mockFetch(responder: (call: Call, n: number) => Response | Promise<Response>) {
  const calls: Call[] = [];
  const fn = vi.fn(async (url: string, init: RequestInit) => {
    const call = { url, init };
    calls.push(call);
    return responder(call, calls.length);
  });
  vi.stubGlobal("fetch", fn);
  return calls;
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const ME = { id: 1, username: "kitchen", role: "SUPPLIER", branch: null, csrf_token: "tok-1", remembered: false };

afterEach(() => {
  vi.unstubAllGlobals();
  _setLastActivity(Date.now());
});

describe("HttpApiClient", () => {
  it("logs in with same-origin credentials and remembers the CSRF token for mutations", async () => {
    const calls = mockFetch((c) => (c.url.endsWith("/auth/login/kitchen") ? json(200, ME) : json(201, { id: 7 })));
    const api = new HttpApiClient("/api/v1");
    const me = await api.loginKitchen("kitchen", "secret");
    expect(me.username).toBe("kitchen");
    expect(calls[0].init.credentials).toBe("same-origin");
    expect(JSON.parse(calls[0].init.body as string)).toEqual({ username: "kitchen", password: "secret", remember: false });

    await api.startOrder(7);
    const headers = calls[1].init.headers as Record<string, string>;
    expect(headers["X-CSRF-Token"]).toBe("tok-1");
    expect(calls[1].init.method).toBe("POST");
    expect(calls[1].url).toBe("/api/v1/orders/7/start");
  });

  it("never sends a CSRF header on GET and encodes query parameters, dropping empty ones", async () => {
    const calls = mockFetch(() => json(200, []));
    const api = new HttpApiClient("/api/v1");
    await api.listProducts({ search: "טונה", active: "all", category: undefined });
    expect(calls[0].url).toBe(`/api/v1/products?search=${encodeURIComponent("טונה")}&active=all`);
    expect((calls[0].init.headers as Record<string, string>)["X-CSRF-Token"]).toBeUndefined();
  });

  it("maps {code, message} errors to ApiError with the Hebrew message", async () => {
    mockFetch(() => json(409, { code: "order_already_finalized", message: "ההזמנה כבר אושרה" }));
    const api = new HttpApiClient();
    await expect(api.finalizeOrder(3)).rejects.toMatchObject({ status: 409, code: "order_already_finalized", message: "ההזמנה כבר אושרה" });
  });

  it("me() returns null on 401 instead of throwing", async () => {
    mockFetch(() => json(401, { code: "unauthenticated", message: "נדרשת התחברות" }));
    expect(await new HttpApiClient().me()).toBeNull();
  });

  it("getReceipt() returns null on 404", async () => {
    mockFetch(() => json(404, { code: "receipt_not_found", message: "לא נמצא" }));
    expect(await new HttpApiClient().getReceipt(5)).toBeNull();
  });

  it("notifies session-lost listeners on a 401 from a protected call", async () => {
    mockFetch(() => json(401, { code: "session_expired", message: "פג תוקף" }));
    const api = new HttpApiClient();
    const lost = vi.fn();
    api.onSessionLost(lost);
    await expect(api.getOrder(1)).rejects.toBeInstanceOf(ApiError);
    expect(lost).toHaveBeenCalledTimes(1);
  });

  it("refreshes the CSRF token once and retries after csrf_invalid", async () => {
    const calls = mockFetch((c, n) => {
      if (c.url.endsWith("/auth/me")) return json(200, { ...ME, csrf_token: "tok-2" });
      if (n === 1) return json(403, { code: "csrf_invalid", message: "בקשה לא תקינה" });
      return json(200, { id: 9, status: "PREPARING" });
    });
    const api = new HttpApiClient();
    const order = await api.startOrder(9);
    expect(order).toMatchObject({ id: 9 });
    expect(calls.map((c) => c.url)).toEqual(["/api/v1/orders/9/start", "/api/v1/auth/me", "/api/v1/orders/9/start"]);
    expect((calls[2].init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("tok-2");
  });

  it("turns a network failure into a Hebrew ApiError with status 0", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    await expect(new HttpApiClient().listOrders()).rejects.toMatchObject({ status: 0, code: "network_error" });
  });

  it("logout tolerates an already-dead session", async () => {
    mockFetch(() => json(401, { code: "unauthenticated", message: "x" }));
    await expect(new HttpApiClient().logout()).resolves.toBeUndefined();
  });

  it('sends remember=true for a "זכור אותי" login', async () => {
    const calls = mockFetch(() => json(200, { ...ME, remembered: true }));
    const me = await new HttpApiClient("/api/v1").loginBranch("rosh", "secret", true);
    expect(me.remembered).toBe(true);
    expect(JSON.parse(calls[0].init.body as string)).toEqual({ username: "rosh", password: "secret", remember: true });
  });

  it("marks GETs as background only when the person has been idle, never mutations", async () => {
    const calls = mockFetch(() => json(200, { items: [], total: 0, page: 1, page_size: 20 }));
    const api = new HttpApiClient("/api/v1");
    await api.listOrders();
    expect((calls[0].init.headers as Record<string, string>)["X-Background"]).toBeUndefined();

    _setLastActivity(Date.now() - 5 * 60_000); // five minutes without any input
    await api.listOrders();
    expect((calls[1].init.headers as Record<string, string>)["X-Background"]).toBe("1");
    await api.startOrder(3);
    expect((calls[2].init.headers as Record<string, string>)["X-Background"]).toBeUndefined();
  });

  it("user management: lists users, changes a password with the manager's own, forgets CSRF after a self change", async () => {
    const calls = mockFetch((c) => {
      if (c.url.endsWith("/admin/users")) return json(200, [{ id: 1, username: "kitchen" }]);
      if (c.url.endsWith("/admin/password-policy")) return json(200, { min_length: 8, hint: "לפחות 8 תווים" });
      if (c.url.endsWith("/auth/login/kitchen")) return json(200, ME);
      if (c.url.endsWith("/users/2/password")) return json(200, { user_id: 2, sessions_revoked: 1, self_changed: false });
      if (c.url.endsWith("/users/1/password")) return json(200, { user_id: 1, sessions_revoked: 2, self_changed: true });
      if (c.url.endsWith("/sessions/revoke")) return json(200, { user_id: 2, sessions_revoked: 3 });
      return json(201, {});
    });
    const api = new HttpApiClient("/api/v1");
    await api.loginKitchen("kitchen", "secret");
    expect(await api.listUsers()).toEqual([{ id: 1, username: "kitchen" }]);
    expect((await api.passwordPolicy()).min_length).toBe(8);

    const changed = await api.changePassword(2, "manager-pass", "river-stone-02");
    expect(changed.self_changed).toBe(false);
    const body = JSON.parse(calls[3].init.body as string);
    expect(body).toEqual({ current_password: "manager-pass", new_password: "river-stone-02" });
    expect((calls[3].init.headers as Record<string, string>)["X-CSRF-Token"]).toBe("tok-1");

    expect((await api.revokeSessions(2)).sessions_revoked).toBe(3);

    const self = await api.changePassword(1, "manager-pass", "staff-new-9");
    expect(self.self_changed).toBe(true);
    await api.startOrder(5); // the next mutation goes out without the dead token
    expect((calls.at(-1)!.init.headers as Record<string, string>)["X-CSRF-Token"]).toBeUndefined();
  });

  it("builds server PDF URLs (inline by default, download on request)", () => {
    const api = new HttpApiClient("/api/v1");
    expect(api.documentUrl(12, "delivery-pdf")).toBe("/api/v1/orders/12/delivery-pdf?inline=1");
    expect(api.documentUrl(12, "receipt-pdf", false)).toBe("/api/v1/orders/12/receipt-pdf");
  });
});
