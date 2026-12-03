import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, httpApi, mockApi } from "@/api";
import type { Me } from "@/api/types";

interface AuthState {
  user: Me | null;
  loading: boolean;
  /** Set when the server dropped the session while the person was working (expiry, logout elsewhere). */
  sessionLost: boolean;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
}

const AuthCtx = createContext<AuthState | null>(null);

/** How often a signed-in app re-confirms its session with the server (HTTP mode). */
export const SESSION_CHECK_MS = 30_000;

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [sessionLost, setSessionLost] = useState(false);
  // Cached orders/reports belong to the account that loaded them: drop them whenever the session
  // ends, so the next person on a shared phone never sees the previous account's data.
  const qc = useQueryClient();

  const refresh = useCallback(async () => {
    try {
      const me = await api.me();
      setUser(me);
      if (me) setSessionLost(false);
    } catch {
      // Network trouble: keep whatever we knew; the pages show their own error state.
    } finally {
      setLoading(false);
    }
  }, []);

  const lost = useCallback(() => {
    void qc.cancelQueries();
    qc.clear();
    setUser(null);
    setSessionLost(true);
  }, [qc]);

  useEffect(() => {
    void refresh();
    // Mock: persona/reset events. HTTP: a 401 on any call means the session is gone.
    const offMock = mockApi?.subscribe(() => void refresh());
    const offHttp = httpApi?.onSessionLost(lost);
    return () => {
      offMock?.();
      offHttp?.();
    };
  }, [refresh, lost]);

  // While signed in (HTTP mode), confirm the session every half minute and whenever the tab becomes
  // visible again, so a login that ended on the server (inactivity, "ניתוק מכל המכשירים", a
  // password change, logout on another device) is noticed on every screen, not only on the ones
  // that poll. `me` is a GET: when nobody has touched the screen it is marked as background and
  // does not count as activity, so this never keeps an unattended session alive.
  useEffect(() => {
    if (!httpApi || !user) return;
    const client = httpApi;
    let active = true;
    const check = async () => {
      try {
        if ((await client.me()) === null && active) lost();
      } catch {
        // Network trouble: nothing to conclude; the pages show their own error state.
      }
    };
    const timer = window.setInterval(() => void check(), SESSION_CHECK_MS);
    const onVisible = () => document.visibilityState === "visible" && void check();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      active = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [user, lost]);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      qc.clear();
      setUser(null);
      setSessionLost(false);
    }
  }, [qc]);

  const value = useMemo(() => ({ user, loading, sessionLost, refresh, logout }), [user, loading, sessionLost, refresh, logout]);
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthCtx);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
