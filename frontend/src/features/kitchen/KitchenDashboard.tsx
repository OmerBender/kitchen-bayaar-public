import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api, POLL_MS } from "@/api";
import type { OrderStatus, OrderSummary } from "@/api/types";
import { EmptyState, ErrorBox, Loading, StatusBadge } from "@/components/ui";
import { he } from "@/i18n/he";
import { fmtDateTime, fmtDay, fmtTime, isToday } from "@/lib/format";
import "./kitchen.css";

type StatusFilter = "OPEN" | "ALL" | OrderStatus;
const OPEN: OrderStatus[] = ["SUBMITTED", "PREPARING", "READY"];

export function KitchenDashboard() {
  const orders = useQuery({ queryKey: ["orders", "kitchen"], queryFn: () => api.listOrders({ page_size: 100 }), refetchInterval: POLL_MS });
  const [branch, setBranch] = useState<"ALL" | "ROSH_HAAYIN" | "RAMAT_HASHARON">("ALL");
  const [status, setStatus] = useState<StatusFilter>("OPEN");
  const nav = useNavigate();

  const all = orders.data?.items ?? [];
  const counts = useMemo(() => {
    const by = (s: OrderStatus) => all.filter((o) => o.status === s);
    return {
      SUBMITTED: by("SUBMITTED"),
      PREPARING: by("PREPARING"),
      READY: by("READY"),
      unitsToday: all.filter((o) => OPEN.includes(o.status) && isToday(o.submitted_at)).reduce((s, o) => s + o.requested_units, 0),
    };
  }, [all]);

  const rows = useMemo(
    () =>
      all.filter(
        (o) => (branch === "ALL" || o.branch.code === branch) && (status === "ALL" ? true : status === "OPEN" ? OPEN.includes(o.status) : o.status === status),
      ),
    [all, branch, status],
  );

  return (
    <>
      <div className="page__head">
        <div>
          <h1 className="page__title">{he.kitchen.dashboard}</h1>
          <p className="page__sub">{fmtDay(new Date().toISOString())}</p>
        </div>
      </div>

      <div className="kpis">
        <Kpi status="SUBMITTED" value={counts.SUBMITTED.length} label={he.kitchen.columns.incoming} sub={`${counts.SUBMITTED.reduce((s, o) => s + o.requested_units, 0)} ${he.common.units}`} onClick={() => setStatus("SUBMITTED")} />
        <Kpi status="PREPARING" value={counts.PREPARING.length} label={he.kitchen.columns.preparing} sub={`${counts.PREPARING.reduce((s, o) => s + (o.supplied_units ?? o.requested_units), 0)} ${he.common.units}`} onClick={() => setStatus("PREPARING")} />
        <Kpi status="READY" value={counts.READY.length} label={he.kitchen.columns.ready} sub="ממתינות לאישור קבלה" onClick={() => setStatus("READY")} />
        <Kpi status="units" value={counts.unitsToday} label={he.kitchen.today} sub="יחידות בהזמנות פתוחות" onClick={() => setStatus("OPEN")} />
      </div>

      <div className="filters">
        <div className="seg" role="tablist" aria-label="סניף">
          {(["ALL", "ROSH_HAAYIN", "RAMAT_HASHARON"] as const).map((b) => (
            <button key={b} role="tab" aria-selected={branch === b} className={branch === b ? "active" : ""} onClick={() => setBranch(b)}>
              {b === "ALL" ? he.kitchen.filters.all : b === "ROSH_HAAYIN" ? "ראש העין" : "רמת השרון"}
            </button>
          ))}
        </div>
        <select id="status-filter" className="select" style={{ width: "auto" }} value={status} onChange={(e) => setStatus(e.target.value as StatusFilter)} aria-label="סטטוס">
          <option value="OPEN">{he.kitchen.filters.open}</option>
          <option value="ALL">{he.kitchen.filters.allStatuses}</option>
          {(["SUBMITTED", "PREPARING", "READY", "RECEIVED", "REJECTED"] as OrderStatus[]).map((s) => (
            <option key={s} value={s}>
              {he.status[s]}
            </option>
          ))}
        </select>
      </div>

      {orders.isLoading && <Loading />}
      {orders.isError && <ErrorBox message={(orders.error as Error).message} onRetry={() => void orders.refetch()} />}
      {orders.data && rows.length === 0 && <EmptyState title={he.kitchen.noOrders} />}
      {rows.length > 0 && (
        <div className="card">
          <div className="table-wrap">
            <table className="table table--rows">
              <thead>
                <tr>
                  <th>הזמנה</th>
                  <th>סניף</th>
                  <th>סטטוס</th>
                  <th className="c">פריטים</th>
                  <th className="c">{he.common.requested}</th>
                  <th className="c">{he.common.supplied}</th>
                  <th>נשלחה</th>
                  <th>הערות הסניף</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((o) => (
                  <QueueRow key={o.id} o={o} onOpen={() => nav(`/kitchen/orders/${o.id}`)} />
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}

function Kpi({ status, value, label, sub, onClick }: { status: string; value: number; label: string; sub: string; onClick: () => void }) {
  return (
    <button className={`kpi kpi--${status}`} onClick={onClick} style={{ textAlign: "right", cursor: "pointer" }}>
      <span className="kpi__value num">{value}</span>
      <span className="kpi__label">{label}</span>
      <span className="kpi__sub">{sub}</span>
    </button>
  );
}

function QueueRow({ o, onOpen }: { o: OrderSummary & { customer_notes?: string | null }; onOpen: () => void }) {
  return (
    <tr onClick={onOpen} tabIndex={0} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onOpen()}>
      <td>
        <Link to={`/kitchen/orders/${o.id}`} className="num" style={{ fontWeight: 800, fontSize: "var(--fs-lg)", textDecoration: "none" }} onClick={(e) => e.stopPropagation()}>
          {o.id}
        </Link>
      </td>
      <td>
        <span className={`chip ${o.branch.code === "ROSH_HAAYIN" ? "chip--rosh" : "chip--ramat"}`}>{o.branch.display_name}</span>
      </td>
      <td>
        <StatusBadge status={o.status} />
      </td>
      <td className="c num">{o.item_count}</td>
      <td className="c num qty-cell qty-cell--muted">{o.requested_units}</td>
      <td className="c num qty-cell">
        {o.supplied_units ?? he.common.none}
        {o.has_changes && <span className="diff diff--short" style={{ marginInlineStart: 6 }}>שינוי</span>}
      </td>
      <td className="queue-row__time num">{isToday(o.submitted_at) ? fmtTime(o.submitted_at) : fmtDateTime(o.submitted_at)}</td>
      <td className="queue-row__notes">{o.customer_notes ?? ""}</td>
    </tr>
  );
}
