import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api, POLL_MS } from "@/api";
import { DocLink } from "@/features/documents/DocLink";
import { ApiError, type OrderDetail, type OrderItem } from "@/api/types";
import { Button, Card, ErrorBox, Field, Loading, Modal, StatusBadge, Stepper } from "@/components/ui";
import { useToast } from "@/components/ui/Toast";
import { he } from "@/i18n/he";
import { fmtDateTime } from "@/lib/format";
import { OrderItemsTable } from "@/features/orders/OrderItemsTable";
import { OrderTimeline } from "@/features/orders/OrderTimeline";
import "@/features/orders/orders.css";
import "./kitchen.css";

type Draft = Record<number, { qty: number; reason: string }>;

export function KitchenOrderPage() {
  const id = Number(useParams().id);
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["orders", id], queryFn: () => api.getOrder(id), refetchInterval: POLL_MS });
  const [draft, setDraft] = useState<Draft>({});
  const [notes, setNotes] = useState<string>("");
  const [modal, setModal] = useState<null | "finalize" | "reject">(null);
  const [rejectReason, setRejectReason] = useState("");

  // reset the editor whenever the server copy changes
  useEffect(() => {
    if (!q.data) return;
    setDraft(Object.fromEntries(q.data.items.map((i) => [i.id, { qty: i.supplied_quantity ?? i.requested_quantity, reason: i.change_reason ?? "" }])));
    setNotes(q.data.kitchen_notes ?? "");
    // keyed on the version: background polling with an unchanged server copy must not wipe edits
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.data?.version]);

  const refresh = (o: OrderDetail) => {
    qc.setQueryData(["orders", id], o);
    void qc.invalidateQueries({ queryKey: ["orders", "kitchen"] });
  };
  const onError = (e: unknown) => toast.error(e instanceof ApiError ? e.message : he.common.errorTitle);

  const start = useMutation({ mutationFn: () => api.startOrder(id), onSuccess: refresh, onError });
  const save = useMutation({
    mutationFn: () =>
      api.adjustItems(id, {
        expected_version: q.data!.version,
        kitchen_notes: notes.trim() || null,
        items: q.data!.items.map((i) => ({ item_id: i.id, supplied_quantity: draft[i.id].qty, change_reason: draft[i.id].reason.trim() || null })),
      }),
    onSuccess: (o) => {
      refresh(o);
      toast.show(he.kitchen.saved);
    },
    onError,
  });
  const finalize = useMutation({
    mutationFn: async () => {
      let o = q.data!;
      if (dirty) o = await save.mutateAsync();
      return api.finalizeOrder(id, o.version);
    },
    onSuccess: (o) => {
      refresh(o);
      setModal(null);
      toast.show(he.kitchen.finalized);
    },
    onError,
  });
  const reject = useMutation({
    mutationFn: () => api.rejectOrder(id, rejectReason),
    onSuccess: (o) => {
      refresh(o);
      setModal(null);
      toast.show(he.kitchen.rejected);
    },
    onError,
  });

  const dirty = useMemo(() => {
    if (!q.data) return false;
    if ((q.data.kitchen_notes ?? "") !== notes) return true;
    return q.data.items.some((i) => draft[i.id] && (draft[i.id].qty !== (i.supplied_quantity ?? i.requested_quantity) || (draft[i.id].reason || "") !== (i.change_reason ?? "")));
  }, [q.data, draft, notes]);

  const missingReasons = useMemo(
    () => (q.data?.items ?? []).filter((i) => draft[i.id] && draft[i.id].qty !== i.requested_quantity && !draft[i.id].reason.trim()),
    [q.data, draft],
  );
  const shortages = useMemo(() => (q.data?.items ?? []).filter((i) => draft[i.id] && draft[i.id].qty !== i.requested_quantity).length, [q.data, draft]);

  if (q.isLoading) return <Loading />;
  if (q.isError || !q.data) return <ErrorBox message={(q.error as Error)?.message ?? ""} onRetry={() => void q.refetch()} />;
  const o = q.data;
  const editable = o.status === "PREPARING";
  const finalized = o.status === "READY" || o.status === "RECEIVED";

  return (
    <>
      <div className="page__head">
        <div>
          <Link to="/kitchen/dashboard" style={{ color: "var(--ink-2)", fontSize: "var(--fs-sm)", textDecoration: "none" }}>
            ‹ {he.kitchen.dashboard}
          </Link>
          <h1 className="page__title">
            {he.orders.orderNo(o.id)} · <span className={`chip ${o.branch.code === "ROSH_HAAYIN" ? "chip--rosh" : "chip--ramat"}`} style={{ fontSize: "var(--fs-md)", verticalAlign: "middle" }}>{o.branch.display_name}</span>
          </h1>
          <p className="page__sub">
            {he.orders.submittedAt} <span className="num">{fmtDateTime(o.submitted_at)}</span>
          </p>
        </div>
        <div className="sheet-actions">
          <StatusBadge status={o.status} />
          {o.status === "SUBMITTED" && (
            <>
              <Button variant="kitchen" size="lg" onClick={() => start.mutate()} disabled={start.isPending}>
                {start.isPending ? he.kitchen.starting : he.kitchen.start}
              </Button>
              <Button variant="danger" onClick={() => setModal("reject")}>{he.kitchen.reject}</Button>
            </>
          )}
          {o.status === "PREPARING" && (
            <>
              <Button variant="kitchen" size="lg" onClick={() => setModal("finalize")} disabled={missingReasons.length > 0}>
                {he.kitchen.finalize}
              </Button>
              <Button variant="danger" onClick={() => setModal("reject")}>{he.kitchen.reject}</Button>
            </>
          )}
          {o.status !== "REJECTED" && (
            <DocLink className="btn btn--ghost" orderId={o.id} slug="work" portal="kitchen">
              {he.kitchen.workPdf}
            </DocLink>
          )}
          {finalized && (
            <DocLink className="btn btn--ghost" orderId={o.id} slug="delivery" portal="kitchen">
              {he.orders.deliveryNote}
            </DocLink>
          )}
          {o.status === "RECEIVED" && (
            <DocLink className="btn btn--ghost" orderId={o.id} slug="receipt" portal="kitchen">
              {he.orders.receiptPdf}
            </DocLink>
          )}
        </div>
      </div>

      <div className="detail">
        <div className="detail__stack">
          {o.customer_notes && (
            <div className="notice notice--kitchen">
              <div>
                <div style={{ fontSize: "var(--fs-sm)", opacity: 0.8 }}>{he.orders.yourNotes.replace("שלכם", "הסניף")}</div>
                <div style={{ fontWeight: 500, whiteSpace: "pre-wrap" }}>{o.customer_notes}</div>
              </div>
            </div>
          )}
          {o.status === "REJECTED" && (
            <div className="notice notice--danger">
              {he.orders.rejectedReason}: <span style={{ fontWeight: 500 }}>{o.rejection_reason}</span>
            </div>
          )}

          {editable ? (
            <Card title={he.kitchen.adjustTitle}>
              <p className="field__hint" style={{ marginBottom: 10 }}>
                {he.kitchen.adjustHint}
              </p>
              <div className="table-wrap editor">
                <table className="table">
                  <thead>
                    <tr>
                      <th>מוצר</th>
                      <th className="c">{he.common.requested}</th>
                      <th className="c">{he.common.supplied}</th>
                      <th>{he.common.diff}</th>
                      <th>סיבת השינוי</th>
                    </tr>
                  </thead>
                  <tbody>
                    {o.items.map((i) => (
                      <EditorRow
                        key={i.id}
                        item={i}
                        value={draft[i.id] ?? { qty: i.requested_quantity, reason: "" }}
                        onChange={(v) => setDraft((d) => ({ ...d, [i.id]: v }))}
                      />
                    ))}
                  </tbody>
                </table>
              </div>
              <div style={{ marginTop: 16 }}>
                <Field label={he.kitchen.kitchenNotes} htmlFor="kitchen-notes">
                  <textarea id="kitchen-notes" className="textarea" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder={he.kitchen.kitchenNotesPlaceholder} />
                </Field>
              </div>
              {dirty && (
                <div className="savebar">
                  <span className="savebar__text">{missingReasons.length ? `נדרשת סיבת שינוי: ${missingReasons.map((m) => m.product_name_snapshot).join(", ")}` : he.kitchen.unsaved}</span>
                  <Button variant="primary" onClick={() => save.mutate()} disabled={save.isPending || missingReasons.length > 0}>
                    {he.kitchen.saveChanges}
                  </Button>
                </div>
              )}
            </Card>
          ) : (
            <Card title={he.summary.items(o.item_count)}>
              <OrderItemsTable items={o.items} showSupplied={finalized} />
            </Card>
          )}

          {!editable && o.kitchen_notes && (
            <Card title={he.orders.kitchenNotes}>
              <p className="notes-box">{o.kitchen_notes}</p>
            </Card>
          )}
        </div>

        <div className="detail__stack">
          <Card title={he.orders.timeline}>
            <OrderTimeline order={o} />
          </Card>
          <Card title="יומן">
            <ul style={{ margin: 0, paddingInlineStart: 18, color: "var(--ink-2)", fontSize: "var(--fs-sm)" }}>
              {o.events.slice().reverse().map((e) => (
                <li key={e.id}>
                  <span className="num">{fmtDateTime(e.created_at)}</span> · {eventLabel(e.event_type, e.payload)}
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>

      <Modal
        open={modal === "finalize"}
        title={he.kitchen.finalizeTitle}
        onClose={() => setModal(null)}
        actions={
          <>
            <Button variant="kitchen" size="lg" onClick={() => finalize.mutate()} disabled={finalize.isPending}>
              {he.kitchen.finalizeYes}
            </Button>
            <Button variant="ghost" onClick={() => setModal(null)}>{he.common.cancel}</Button>
          </>
        }
      >
        <p>{he.kitchen.finalizeBody(shortages)}</p>
        {shortages > 0 && (
          <ul style={{ margin: "12px 0 0", paddingInlineStart: 18 }}>
            {o.items.filter((i) => draft[i.id]?.qty !== i.requested_quantity).map((i) => (
              <li key={i.id}>
                {i.product_name_snapshot}: <span className="num">{i.requested_quantity}</span> ← <b className="num">{draft[i.id].qty}</b> ({draft[i.id].reason})
              </li>
            ))}
          </ul>
        )}
      </Modal>

      <Modal
        open={modal === "reject"}
        title={he.kitchen.rejectTitle}
        onClose={() => setModal(null)}
        actions={
          <>
            <Button variant="danger" size="lg" onClick={() => reject.mutate()} disabled={reject.isPending || rejectReason.trim().length < 2}>
              {he.kitchen.rejectYes}
            </Button>
            <Button variant="ghost" onClick={() => setModal(null)}>{he.common.cancel}</Button>
          </>
        }
      >
        <p style={{ marginBottom: 12 }}>{he.kitchen.rejectBody}</p>
        <Field label={he.kitchen.rejectReason} htmlFor="reject-reason">
          <textarea id="reject-reason" className="textarea" value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} />
        </Field>
      </Modal>
    </>
  );
}

function EditorRow({ item, value, onChange }: { item: OrderItem; value: { qty: number; reason: string }; onChange: (v: { qty: number; reason: string }) => void }) {
  const diff = value.qty - item.requested_quantity;
  const cls = diff < 0 ? "editor__row--changed" : diff > 0 ? "editor__row--over" : "";
  return (
    <tr className={cls}>
      <td className="editor__name">{item.product_name_snapshot}</td>
      <td className="c num editor__requested">{item.requested_quantity}</td>
      <td className="c">
        <Stepper value={value.qty} onChange={(qty) => onChange({ ...value, qty })} label={item.product_name_snapshot} id={`qty-${item.id}`} />
      </td>
      <td>
        {diff === 0 ? (
          <span className="diff diff--zero">{he.kitchen.asRequested}</span>
        ) : (
          <span className={`diff ${diff < 0 ? "diff--short" : "diff--over"}`}>{diff < 0 ? he.kitchen.shortage(-diff) : he.kitchen.over(diff)}</span>
        )}
      </td>
      <td>
        <input
          id={`reason-${item.id}`}
          className={`input editor__reason ${diff !== 0 && !value.reason.trim() ? "input--error" : ""}`}
          placeholder={diff !== 0 ? he.kitchen.reasonPlaceholder : ""}
          value={value.reason}
          disabled={diff === 0}
          onChange={(e) => onChange({ ...value, reason: e.target.value })}
          aria-label={`סיבת שינוי, ${item.product_name_snapshot}`}
        />
      </td>
    </tr>
  );
}

function eventLabel(type: string, payload: Record<string, unknown>): string {
  switch (type) {
    case "ORDER_SUBMITTED":
      return "ההזמנה נשלחה";
    case "PREPARATION_STARTED":
      return "ההכנה החלה";
    case "ITEM_ADJUSTED":
      return `${payload.product_name}: ${payload.old_supplied_quantity} ← ${payload.new_supplied_quantity}${payload.change_reason ? ` (${payload.change_reason})` : ""}`;
    case "KITCHEN_NOTES_UPDATED":
      return "הערות המטבח עודכנו";
    case "ORDER_FINALIZED":
      return "אישור סופי";
    case "ORDER_REJECTED":
      return `נדחתה: ${payload.reason ?? ""}`;
    case "ORDER_RECEIVED":
      return `התקבלה בסניף על ידי ${payload.receiver_name ?? ""}`;
    default:
      return type;
  }
}
