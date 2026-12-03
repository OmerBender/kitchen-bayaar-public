import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api";
import { ApiError, type ManagedUser } from "@/api/types";
import { useAuth } from "@/auth/AuthContext";
import { Button, Card, ErrorBox, Field, Loading, Modal } from "@/components/ui";
import { useToast } from "@/components/ui/Toast";
import { he } from "@/i18n/he";
import { fmtDateTime } from "@/lib/format";
import "./kitchen.css";

const T = he.users;

/** Kitchen only (the server enforces SUPPLIER on every call): the three accounts, their
 *  passwords and connected devices. Product-owner request 2026-11-02. */
export function UsersPage() {
  const { user: me } = useAuth();
  const users = useQuery({ queryKey: ["admin", "users"], queryFn: () => api.listUsers() });
  const policy = useQuery({ queryKey: ["admin", "password-policy"], queryFn: () => api.passwordPolicy(), staleTime: Infinity });
  const [changing, setChanging] = useState<ManagedUser | null>(null);
  const [revoking, setRevoking] = useState<ManagedUser | null>(null);

  if (users.isPending) return <Loading />;
  if (users.isError) return <ErrorBox message={users.error instanceof ApiError ? users.error.message : he.common.errorTitle} onRetry={() => void users.refetch()} />;

  return (
    <>
      <div className="page__head">
        <div>
          <h1 className="page__title">{T.title}</h1>
          <p className="page__sub">{T.subtitle}</p>
        </div>
      </div>

      <div className="users-grid">
        {users.data.map((u) => (
          <UserCard key={u.id} user={u} isMe={u.id === me?.id} onChange={() => setChanging(u)} onRevoke={() => setRevoking(u)} />
        ))}
      </div>

      <Card title={T.policyTitle} className="users-policy">
        <p>{policy.data?.hint ?? he.common.loading}</p>
        <p className="users-policy__note">{T.serverNote}</p>
      </Card>

      {changing && <ChangePasswordDialog user={changing} isMe={changing.id === me?.id} minLength={policy.data?.min_length ?? 8} onClose={() => setChanging(null)} />}
      {revoking && <RevokeDialog user={revoking} isMe={revoking.id === me?.id} onClose={() => setRevoking(null)} />}
    </>
  );
}

function accountTitle(u: ManagedUser): string {
  return u.role === "SUPPLIER" ? T.kitchenAccount : T.branchAccount(u.branch?.display_name ?? "");
}

function UserCard({ user, isMe, onChange, onRevoke }: { user: ManagedUser; isMe: boolean; onChange: () => void; onRevoke: () => void }) {
  return (
    <Card
      className={`user-card ${user.role === "SUPPLIER" ? "user-card--kitchen" : ""}`}
      title={
        <span className="user-card__title">
          {accountTitle(user)}
          {isMe && <span className="chip chip--me">{T.you}</span>}
        </span>
      }
    >
      <code className="user-card__username" dir="ltr">
        {user.username}
      </code>
      <dl className="user-card__facts">
        <dt>{T.lastLogin}</dt>
        <dd>{user.last_login_at ? fmtDateTime(user.last_login_at) : T.never}</dd>
        <dt>{T.passwordChanged}</dt>
        <dd>{user.password_changed_at ? fmtDateTime(user.password_changed_at) : T.neverChanged}</dd>
        <dt>{T.sessions}</dt>
        <dd>{T.sessionsCount(user.active_sessions)}</dd>
      </dl>
      <div className="user-card__actions">
        <Button variant="kitchen" onClick={onChange}>
          {T.changePassword}
        </Button>
        <Button variant="ghost" onClick={onRevoke} disabled={user.active_sessions === 0 || (isMe && user.active_sessions === 1)}>
          {T.revoke}
        </Button>
      </div>
    </Card>
  );
}

function ChangePasswordDialog({ user, isMe, minLength, onClose }: { user: ManagedUser; isMe: boolean; minLength: number; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const { logout } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [show, setShow] = useState(false);
  const [errors, setErrors] = useState<{ current?: string; next?: string; general?: string }>({});
  const name = accountTitle(user);

  const change = useMutation({
    mutationFn: () => api.changePassword(user.id, current, next),
    onSuccess: async (result) => {
      void qc.invalidateQueries({ queryKey: ["admin", "users"] });
      if (result.self_changed) {
        // The server ended this session too (requirement 5): back to the kitchen login.
        await logout();
        nav("/login/kitchen?changed=1", { replace: true });
        return;
      }
      toast.show(T.changed(name, result.sessions_revoked));
      onClose();
    },
    onError: (e: unknown) => {
      if (e instanceof ApiError && e.code === "reauth_failed") setErrors({ current: e.message });
      else if (e instanceof ApiError && e.code === "password_rejected") setErrors({ next: e.message });
      else setErrors({ general: e instanceof ApiError ? e.message : he.common.errorTitle });
      setCurrent("");
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const found: typeof errors = {};
    if (next.length < minLength) found.next = T.tooShort(minLength);
    if (next !== confirm) found.next = found.next ?? T.mismatch;
    setErrors(found);
    if (Object.keys(found).length) return;
    change.mutate();
  };

  const type = show ? "text" : "password";
  return (
    <Modal
      open
      title={T.changePasswordFor(name)}
      onClose={onClose}
      actions={
        <>
          <Button variant="ghost" onClick={onClose} disabled={change.isPending}>
            {he.common.cancel}
          </Button>
          <Button variant="kitchen" type="submit" form="change-password-form" disabled={change.isPending || !current || !next || !confirm}>
            {change.isPending ? T.saving : T.changePassword}
          </Button>
        </>
      }
    >
      <form id="change-password-form" className="pw-form" onSubmit={submit} noValidate>
        {isMe && <div className="notice notice--kitchen">{T.selfWarning}</div>}
        {errors.general && <div className="notice notice--danger">{errors.general}</div>}
        <Field label={T.managerPassword} htmlFor="pw-current" hint={T.managerPasswordHint} error={errors.current}>
          <input id="pw-current" className={`input ${errors.current ? "input--error" : ""}`} type={type} value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" dir="ltr" autoFocus />
        </Field>
        <Field label={T.newPassword} htmlFor="pw-new" hint={he.users.tooShort(minLength)} error={errors.next}>
          <input id="pw-new" className={`input ${errors.next ? "input--error" : ""}`} type={type} value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" dir="ltr" />
        </Field>
        <Field label={T.confirmPassword} htmlFor="pw-confirm">
          <input id="pw-confirm" className="input" type={type} value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" dir="ltr" />
        </Field>
        <label className="toggle" htmlFor="pw-show">
          <input id="pw-show" type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> {T.showPasswords}
        </label>
      </form>
    </Modal>
  );
}

function RevokeDialog({ user, isMe, onClose }: { user: ManagedUser; isMe: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const name = accountTitle(user);
  const revoke = useMutation({
    mutationFn: () => api.revokeSessions(user.id),
    onSuccess: (r) => {
      toast.show(T.revoked(r.sessions_revoked));
      void qc.invalidateQueries({ queryKey: ["admin", "users"] });
      onClose();
    },
    onError: (e: unknown) => toast.error(e instanceof ApiError ? e.message : he.common.errorTitle),
  });
  return (
    <Modal
      open
      title={T.revokeTitle(name)}
      onClose={onClose}
      actions={
        <>
          <Button variant="ghost" onClick={onClose} disabled={revoke.isPending}>
            {he.common.cancel}
          </Button>
          <Button variant="danger" onClick={() => revoke.mutate()} disabled={revoke.isPending}>
            {T.revokeYes}
          </Button>
        </>
      }
    >
      <p>{T.revokeBody}</p>
      {isMe && <p className="users-policy__note">{T.revokeSelfNote}</p>}
    </Modal>
  );
}
