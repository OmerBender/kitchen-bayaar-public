import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api, POLL_MS } from "@/api";
import { DocLink } from "@/features/documents/DocLink";
import { Card, ErrorBox, Loading, StatusBadge } from "@/components/ui";
import { he } from "@/i18n/he";
import { fmtDateTime } from "@/lib/format";
import { OrderItemsTable } from "./OrderItemsTable";
import { OrderTimeline } from "./OrderTimeline";
import "./orders.css";

export function BranchOrderPage() {
  const id = Number(useParams().id);
  const q = useQuery({ queryKey: ["orders", id], queryFn: () => api.getOrder(id), refetchInterval: POLL_MS });
  if (q.isLoading) return <Loading />;
  if (q.isError || !q.data) return <ErrorBox message={(q.error as Error)?.message ?? ""} onRetry={() => void q.refetch()} />;
  const o = q.data;
  const finalized = o.status === "READY" || o.status === "RECEIVED";
  const receivedEvent = o.events.find((e) => e.event_type === "ORDER_RECEIVED");

  return (
    <>
      <div className="page__head">
        <div>
          <Link to="/branch/orders" style={{ color: "var(--ink-2)", fontSize: "var(--fs-sm)", textDecoration: "none" }}>
            ‹ {he.orders.title}
          </Link>
          <h1 className="page__title">{he.orders.orderNo(o.id)}</h1>
          <p className="page__sub">
            {he.orders.submittedAt} <span className="num">{fmtDateTime(o.submitted_at)}</span>
          </p>
        </div>
        <StatusBadge status={o.status} />
      </div>

      <div className="detail">
        <div className="detail__stack">
          {o.status === "READY" && (
            <div className="notice notice--ok">
              <span>המשלוח מוכן. כשהוא מגיע לסניף, אשרו את הקבלה עם שם וחתימה.</span>
              <Link className="btn btn--primary" to={`/branch/receive/${o.id}`} style={{ marginInlineStart: "auto" }}>
                {he.orders.receiveCta}
              </Link>
            </div>
          )}
          {o.status === "RECEIVED" && receivedEvent && (
            <div className="notice notice--ok">
              {he.kitchen.receivedBy(String(receivedEvent.payload.receiver_name ?? ""))} · <span className="num">{fmtDateTime(o.received_at)}</span>
            </div>
          )}
          {o.status === "REJECTED" && (
            <div className="notice notice--danger">
              <div>
                <div>{he.orders.rejectedReason}</div>
                <div style={{ fontWeight: 500 }}>{o.rejection_reason}</div>
              </div>
            </div>
          )}
          {finalized && (o.has_changes ? <div className="notice">{he.orders.changesNotice}</div> : <div className="notice notice--ok">{he.orders.noChanges}</div>)}

          <Card title={he.summary.items(o.item_count)}>
            <OrderItemsTable items={o.items} showSupplied={finalized} />
          </Card>

          {o.customer_notes && (
            <Card title={he.orders.yourNotes}>
              <p className="notes-box">{o.customer_notes}</p>
            </Card>
          )}
          {finalized && o.kitchen_notes && (
            <Card title={he.orders.kitchenNotes}>
              <p className="notes-box">{o.kitchen_notes}</p>
            </Card>
          )}
        </div>

        <div className="detail__stack">
          <Card title={he.orders.timeline}>
            <OrderTimeline order={o} />
          </Card>
          {finalized && (
            <Card title={he.orders.documents}>
              <DocLink className="doc-link" orderId={o.id} slug="delivery" portal="branch">
                <span>{he.orders.deliveryNote}</span>
                <span className="doc-link__cta">{he.orders.openDoc}</span>
              </DocLink>
              {o.status === "RECEIVED" && (
                <DocLink className="doc-link" orderId={o.id} slug="receipt" portal="branch">
                  <span>{he.orders.receiptPdf}</span>
                  <span className="doc-link__cta">{he.orders.openDoc}</span>
                </DocLink>
              )}
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
