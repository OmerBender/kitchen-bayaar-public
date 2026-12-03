import type { OrderDetail } from "@/api/types";
import { he } from "@/i18n/he";
import { fmtDateTime } from "@/lib/format";

export function OrderTimeline({ order }: { order: OrderDetail }) {
  const rejected = order.status === "REJECTED";
  const steps: Array<{ label: string; time: string | null; state: "done" | "pending" | "danger" }> = [
    { label: he.orders.submittedAt, time: order.submitted_at, state: "done" },
  ];
  if (rejected) {
    const ev = order.events.find((e) => e.event_type === "ORDER_REJECTED");
    steps.push({ label: he.status.REJECTED, time: ev?.created_at ?? null, state: "danger" });
  } else {
    steps.push(
      { label: he.orders.startedAt, time: order.preparation_started_at, state: order.preparation_started_at ? "done" : "pending" },
      { label: he.orders.finalizedAt, time: order.finalized_at, state: order.finalized_at ? "done" : "pending" },
      { label: he.orders.receivedAt, time: order.received_at, state: order.received_at ? "done" : "pending" },
    );
  }
  return (
    <ol className="timeline">
      {steps.map((s) => (
        <li key={s.label} className={s.state}>
          <div className="timeline__label">{s.label}</div>
          <div className="timeline__time num">{s.time ? fmtDateTime(s.time) : "—"}</div>
        </li>
      ))}
    </ol>
  );
}
