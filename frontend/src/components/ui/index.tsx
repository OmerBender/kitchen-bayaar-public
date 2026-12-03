import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import type { OrderStatus } from "@/api/types";
import { he } from "@/i18n/he";

/* ---------- Button ---------- */
type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "primary" | "kitchen" | "ghost" | "danger" | "brand";
  size?: "sm" | "md" | "lg";
  block?: boolean;
};
export function Button({ variant = "default", size = "md", block, className = "", ...rest }: ButtonProps) {
  const cls = ["btn", variant !== "default" && `btn--${variant}`, size !== "md" && `btn--${size}`, block && "btn--block", className]
    .filter(Boolean)
    .join(" ");
  return <button type="button" className={cls} {...rest} />;
}

/* ---------- Status badge ---------- */
export function StatusBadge({ status }: { status: OrderStatus }) {
  return <span className={`badge badge--${status}`}>{he.status[status]}</span>;
}

/* ---------- Card ---------- */
export function Card({ title, actions, children, className = "" }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="card__head">
          {title && <h2 className="card__title">{title}</h2>}
          {actions}
        </header>
      )}
      <div className="card__body">{children}</div>
    </section>
  );
}

/* ---------- Field ---------- */
export function Field({ label, hint, error, htmlFor, children }: { label: string; hint?: string; error?: string | null; htmlFor?: string; children: ReactNode }) {
  return (
    <div className="field">
      <label className="field__label" htmlFor={htmlFor}>
        {label}
      </label>
      {children}
      {hint && !error && <span className="field__hint">{hint}</span>}
      {error && <span className="field__error">{error}</span>}
    </div>
  );
}

/* ---------- Empty state ---------- */
export function EmptyState({ title, hint, action }: { title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="empty">
      <p className="empty__title">{title}</p>
      {hint && <p>{hint}</p>}
      {action && <div style={{ marginTop: 16 }}>{action}</div>}
    </div>
  );
}

/* ---------- Modal (the viewer never shows native confirm()) ---------- */
export function Modal({ open, title, children, actions, onClose }: { open: boolean; title: string; children: ReactNode; actions: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    ref.current?.querySelector<HTMLElement>("button, input, textarea")?.focus();
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title" ref={ref}>
        <div className="modal__head">
          <h2 className="modal__title" id="modal-title">
            {title}
          </h2>
        </div>
        <div className="modal__body">{children}</div>
        <div className="modal__actions">{actions}</div>
      </div>
    </div>
  );
}

/* ---------- Stepper: + / − with direct entry ---------- */
export function Stepper({ value, onChange, min = 0, max = 999, id, label }: { value: number; onChange: (v: number) => void; min?: number; max?: number; id?: string; label: string }) {
  const clamp = (n: number) => Math.min(max, Math.max(min, Math.round(n)));
  return (
    <div className={`stepper ${value > 0 ? "stepper--active" : ""}`} role="group" aria-label={label}>
      <button type="button" className="stepper__btn" onClick={() => onChange(clamp(value - 1))} disabled={value <= min} aria-label={`הפחתה, ${label}`}>
        −
      </button>
      <input
        id={id}
        className="stepper__input"
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        value={value === 0 ? "" : value}
        placeholder="0"
        aria-label={`כמות, ${label}`}
        onChange={(e) => onChange(e.target.value === "" ? 0 : clamp(Number(e.target.value) || 0))}
        onFocus={(e) => e.target.select()}
      />
      <button type="button" className="stepper__btn" onClick={() => onChange(clamp(value + 1))} disabled={value >= max} aria-label={`הוספה, ${label}`}>
        +
      </button>
    </div>
  );
}

/* ---------- Loading / error ---------- */
export function Loading() {
  return (
    <p style={{ color: "var(--ink-3)", padding: 24, textAlign: "center" }} aria-busy="true">
      {he.common.loading}
    </p>
  );
}
export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <EmptyState title={he.common.errorTitle} hint={message} action={onRetry && <Button onClick={onRetry}>{he.common.retry}</Button>} />
  );
}
