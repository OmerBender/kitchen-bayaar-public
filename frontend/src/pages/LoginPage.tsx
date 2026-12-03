import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, isMockApi, mockApi } from "@/api";
import { ApiError } from "@/api/types";
import { demoPasswords, users } from "@/api/mock/seed";
import { useAuth } from "@/auth/AuthContext";
import { Button, Field } from "@/components/ui";
import { Logo } from "@/components/Logo";
import { useToast } from "@/components/ui/Toast";
import { he } from "@/i18n/he";
import "./login.css";

const BRANCH_PRESETS: Record<string, { label: string; username: string }> = {
  rosh: { label: "ראש העין", username: users.rosh.username },
  ramat: { label: "רמת השרון", username: users.ramat.username },
};

/** Two portals, one secure login service (docs/05). Both sit on the brand bordeaux with the logo;
 *  the portal is named in English (Kitchen / Branch) under the wordmark, the rest is Hebrew. */
export function LoginPage({ portal }: { portal: "branch" | "kitchen" }) {
  const kitchen = portal === "kitchen";
  const [params] = useSearchParams();
  const preset = !kitchen ? BRANCH_PRESETS[params.get("b") ?? ""] : undefined;
  const [username, setUsername] = useState(preset?.username ?? "");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const { refresh, sessionLost } = useAuth();
  // The manager just changed their own password (users screen): every session ended, sign in again.
  const passwordChanged = params.get("changed") === "1";

  useEffect(() => {
    if (preset) setUsername(preset.username);
  }, [preset]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await (kitchen ? api.loginKitchen(username, password, remember) : api.loginBranch(username, password, remember));
      qc.clear();
      await refresh();
      nav(kitchen ? "/kitchen/dashboard" : "/branch/catalog", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : he.common.errorTitle);
      setPassword("");
    } finally {
      setBusy(false);
    }
  };

  const demoAccounts = Object.values(users).filter((u) => (kitchen ? u.role === "SUPPLIER" : u.role === "CUSTOMER"));
  const currentDemoPasswords = mockApi?.currentDemoPasswords ?? demoPasswords;

  return (
    <div className={`login ${kitchen ? "login--kitchen" : "login--branch"}`}>
      <div className="login__art">
        <Link to="/" className="login__logo-link" aria-label={he.appName}>
          <Logo className="login__logo" />
        </Link>
        <div className="login__portal">
          <span className="login__portal-kind">{kitchen ? "Kitchen" : "Branch"}</span>
          {preset && <span className="login__portal-branch">{preset.label}</span>}
        </div>
      </div>
      <form className="login__panel" onSubmit={submit}>
        <h1 className="login__title">{kitchen ? he.login.kitchenTitle : preset ? `${he.login.branchTitle} · ${preset.label}` : he.login.branchTitle}</h1>
        <p className="login__sub">{kitchen ? he.login.kitchenSub : he.login.branchSub}</p>
        {passwordChanged ? (
          <div className="notice notice--ok">{he.login.passwordChanged}</div>
        ) : (
          sessionLost && <div className="notice notice--kitchen">{he.login.sessionLost}</div>
        )}
        <Field label={he.login.username} htmlFor="username">
          <input id="username" className="input" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus={!preset} dir="ltr" />
        </Field>
        <Field label={he.login.password} htmlFor="password" error={error}>
          <input id="password" className={`input ${error ? "input--error" : ""}`} type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" autoFocus={!!preset} dir="ltr" />
        </Field>
        <div className="login__remember">
          <label className="login__remember-row" htmlFor="remember">
            <input id="remember" type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
            <span>{he.login.remember}</span>
          </label>
          <p className="login__remember-hint" id="remember-hint">
            {he.login.rememberHint} <strong>{he.login.rememberSharedDevice}</strong>
          </p>
        </div>
        <Button type="submit" variant="brand" size="lg" block disabled={busy || !username || !password}>
          {he.login.submit}
        </Button>
        {!kitchen && (
          <div className="login__switch-row">
            <Link className="login__switch" to="/login/branch?b=rosh">ראש העין</Link>
            <span aria-hidden="true">·</span>
            <Link className="login__switch" to="/login/branch?b=ramat">רמת השרון</Link>
          </div>
        )}
        <Link className="login__switch" to={kitchen ? "/login/branch" : "/login/kitchen"}>
          {kitchen ? he.login.otherPortalKitchen : he.login.otherPortalBranch}
        </Link>

        {isMockApi && (
          <div className="demo-accounts">
            <div className="demo-accounts__title">{he.login.demoTitle}</div>
            {demoAccounts.map((u) => (
              <button
                key={u.username}
                type="button"
                className="demo-accounts__row"
                onClick={() => {
                  setUsername(u.username);
                  setPassword(currentDemoPasswords[u.username]);
                  setError(null);
                }}
              >
                <span>{u.branch ? u.branch.display_name : he.roles.kitchen}</span>
                <code>
                  {u.username} / {currentDemoPasswords[u.username]}
                </code>
              </button>
            ))}
            <button
              type="button"
              className="login__switch"
              style={{ background: "none", border: 0, cursor: "pointer" }}
              onClick={() => {
                mockApi?.reset();
                qc.clear();
                toast.show(he.login.resetDone);
              }}
            >
              {he.login.resetData}
            </button>
          </div>
        )}
      </form>
    </div>
  );
}
