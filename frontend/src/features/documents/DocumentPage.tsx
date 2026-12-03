import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "@/api";
import type { DocumentKind, OrderDetail, Receipt } from "@/api/types";
import { useAuth } from "@/auth/AuthContext";
import { Button, ErrorBox, Loading } from "@/components/ui";
import { he } from "@/i18n/he";
import { fmtDateTime } from "@/lib/format";
import "./document.css";

const KIND_BY_SLUG: Record<string, DocumentKind> = { work: "WORK_LIST", delivery: "DELIVERY_NOTE", receipt: "SIGNED_RECEIPT" };
const T = he.documents;

/**
 * Print-ready rendering of the three documents, laid out like the server PDF templates
 * (backend/app/pdf/templates). In production the buttons download the server PDF; here the
 * browser's "print → save as PDF" produces the file, on phones and desktops alike.
 */
export function DocumentPage() {
  const { id, kind: slug = "" } = useParams();
  const orderId = Number(id);
  const kind = KIND_BY_SLUG[slug];
  const { user } = useAuth();
  const q = useQuery({ queryKey: ["orders", orderId], queryFn: () => api.getOrder(orderId) });
  const r = useQuery({ queryKey: ["receipt", orderId], queryFn: () => api.getReceipt(orderId), enabled: kind === "SIGNED_RECEIPT" });

  if (!kind) return <ErrorBox message={T.unknown} />;
  const pdfKind = kind === "WORK_LIST" ? "work-pdf" : kind === "DELIVERY_NOTE" ? "delivery-pdf" : "receipt-pdf";
  const inlineUrl = api.documentUrl(orderId, pdfKind);
  if (inlineUrl) {
    // Real server: show the server-generated PDF itself; no browser-print stand-in.
    const back = user?.role === "SUPPLIER" ? `/kitchen/orders/${orderId}` : `/branch/orders/${orderId}`;
    const downloadUrl = inlineUrl.replace(/[?&]inline=1/, "");
    return (
      <div className="doc-page">
        <div className="doc-toolbar no-print">
          <Link to={back} className="btn btn--ghost">
            ‹ {he.common.back}
          </Link>
          <span className="doc-toolbar__hint">{T.pdfHint}</span>
          <a className="btn btn--ghost" href={inlineUrl} target="_blank" rel="noopener">
            {T.openPdf}
          </a>
          <a className="btn btn--primary" href={downloadUrl}>
            {T.downloadPdf}
          </a>
        </div>
        <iframe className="doc-frame" src={inlineUrl} title={T.titles[kind].title} />
      </div>
    );
  }
  if (q.isLoading || (kind === "SIGNED_RECEIPT" && r.isLoading)) return <Loading />;
  if (q.isError || !q.data) return <ErrorBox message={(q.error as Error)?.message ?? ""} />;
  const o = q.data;
  const unavailable = availability(o, kind);
  const back = user?.role === "SUPPLIER" ? `/kitchen/orders/${o.id}` : `/branch/orders/${o.id}`;

  return (
    <div className="doc-page">
      <div className="doc-toolbar no-print">
        <Link to={back} className="btn btn--ghost">
          ‹ {he.common.back}
        </Link>
        <span className="doc-toolbar__hint">{T.printHint}</span>
        <Button variant={user?.role === "SUPPLIER" ? "kitchen" : "primary"} onClick={() => window.print()} disabled={!!unavailable}>
          {T.print}
        </Button>
      </div>
      {unavailable ? (
        <div className="notice">{unavailable}</div>
      ) : (
        <Document order={o} kind={kind} receipt={r.data ?? null} />
      )}
    </div>
  );
}

function availability(o: OrderDetail, kind: DocumentKind): string | null {
  if (kind === "DELIVERY_NOTE" && !(o.status === "READY" || o.status === "RECEIVED")) return T.deliveryUnavailable;
  if (kind === "SIGNED_RECEIPT" && o.status !== "RECEIVED") return T.receiptUnavailable;
  return null;
}

function Document({ order: o, kind, receipt }: { order: OrderDetail; kind: DocumentKind; receipt: Receipt | null }) {
  const work = kind === "WORK_LIST";
  const titles = T.titles[kind];
  const totalReq = o.items.reduce((s, i) => s + i.requested_quantity, 0);
  const totalSup = o.items.reduce((s, i) => s + (i.supplied_quantity ?? 0), 0);
  const shortages = o.items.filter((i) => (i.supplied_quantity ?? i.requested_quantity) < i.requested_quantity).length;

  return (
    <article className="doc">
      <header className="doc__head">
        <div>
          <h1 className="doc__title">{titles.title}</h1>
          <p className="doc__sub">{titles.subtitle}</p>
        </div>
        <div className="doc__brand">
          <b>{he.appName}</b>
          {he.orders.orderNo(o.id)}
        </div>
      </header>

      {work && <p><span className="doc__badge">{T.workBadge}</span></p>}

      <div className="doc__meta">
        <div><span>{T.branch}</span><b>{o.branch.display_name}</b></div>
        <div><span>{T.submitted}</span><b className="num">{fmtDateTime(o.submitted_at)}</b></div>
        {work ? (
          <div><span>{T.status}</span><b>{he.status[o.status]}</b></div>
        ) : (
          <div><span>{T.finalized}</span><b className="num">{fmtDateTime(o.finalized_at)}</b></div>
        )}
      </div>

      <table className="doc__table">
        <thead>
          <tr>
            <th className="c">#</th>
            <th>{T.product}</th>
            {work ? (
              <>
                <th>{T.category}</th>
                <th className="c">{he.common.requested}</th>
                <th className="c">{T.prepared}</th>
              </>
            ) : (
              <>
                <th className="c">{he.common.requested}</th>
                <th className="c">{he.common.supplied}</th>
                <th className="c">{he.common.diff}</th>
                <th>{T.note}</th>
              </>
            )}
          </tr>
        </thead>
        <tbody>
          {o.items.map((it, idx) => {
            const sup = it.supplied_quantity ?? 0;
            const diff = sup - it.requested_quantity;
            return (
              <tr key={it.id}>
                <td className="c num">{idx + 1}</td>
                <td>
                  {it.product_name_snapshot}
                  {it.product_request_id && <span className="doc__cat"> ({T.proposal})</span>}
                  {!work && <span className="doc__cat"> · {he.categorySingular[it.category_snapshot]}</span>}
                </td>
                {work ? (
                  <>
                    <td className="doc__cat">{he.categorySingular[it.category_snapshot]}</td>
                    <td className="c num"><b>{it.requested_quantity}</b></td>
                    <td className="c"><span className="doc__check" /></td>
                  </>
                ) : (
                  <>
                    <td className="c num">{it.requested_quantity}</td>
                    <td className="c num"><b>{sup}</b></td>
                    <td className={`c num ${diff < 0 ? "short" : diff > 0 ? "over" : "ok"}`}>{diff === 0 ? "–" : diff > 0 ? `+${diff}` : diff}</td>
                    <td>
                      {diff < 0 && <span className="short">{he.kitchen.shortage(-diff)}</span>}
                      {diff > 0 && <span className="over">{he.kitchen.over(diff)}</span>}
                      {it.change_reason && ` – ${it.change_reason}`}
                    </td>
                  </>
                )}
              </tr>
            );
          })}
        </tbody>
        <tfoot>
          <tr>
            <th colSpan={work ? 3 : 2}>{T.totalUnits}</th>
            <th className="c num">{totalReq}</th>
            {work ? (
              <th />
            ) : (
              <>
                <th className="c num">{totalSup}</th>
                <th className={`c num ${totalSup < totalReq ? "short" : ""}`}>{totalSup === totalReq ? "–" : totalSup > totalReq ? `+${totalSup - totalReq}` : totalSup - totalReq}</th>
                <th>{shortages ? T.shortItems(shortages) : T.fullySupplied}</th>
              </>
            )}
          </tr>
        </tfoot>
      </table>

      {o.customer_notes && (
        <div className="doc__notes"><h3>{T.branchNotes}</h3><p>{o.customer_notes}</p></div>
      )}
      {!work && o.kitchen_notes && (
        <div className="doc__notes"><h3>{T.kitchenNotes}</h3><p>{o.kitchen_notes}</p></div>
      )}

      {kind === "DELIVERY_NOTE" && (
        <div className="doc__sig-grid">
          <div className="doc__sig-box"><h3>{T.receiverName}</h3><div className="doc__sig-line" /></div>
          <div className="doc__sig-box"><h3>{T.receiverSignature}</h3><div className="doc__sig-line" /></div>
        </div>
      )}
      {kind === "SIGNED_RECEIPT" && receipt && (
        <div className="doc__sig-grid">
          <div className="doc__sig-box">
            <h3>{T.receiptTitle}</h3>
            <p>{T.receiverName}: <b>{receipt.receiver_name}</b></p>
            <p>{T.receivedAt}: <b className="num">{fmtDateTime(receipt.signed_at)}</b></p>
            <p className="doc__cat">{T.signatureId}: <span className="num">{receipt.signature_sha256.slice(0, 16)}</span></p>
          </div>
          <div className="doc__sig-box">
            <h3>{T.receiverSignature}</h3>
            {receipt.signature_data_url ? <img src={receipt.signature_data_url} alt={T.receiverSignature} /> : <p className="doc__cat">{T.signatureOnServer}</p>}
          </div>
        </div>
      )}

      <p className="doc__disclaimer">{T.disclaimers[kind]}</p>
      <footer className="doc__foot">
        <span>{titles.footer} · {T.version} <span className="num">1</span></span>
        <span>{T.generated}: <span className="num">{fmtDateTime(new Date().toISOString())}</span></span>
      </footer>
    </article>
  );
}
