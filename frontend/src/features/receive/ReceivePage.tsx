import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, POLL_MS } from "@/api";
import { ApiError } from "@/api/types";
import { Button, Card, ErrorBox, Field, Loading } from "@/components/ui";
import { useToast } from "@/components/ui/Toast";
import { he } from "@/i18n/he";
import { OrderItemsTable } from "@/features/orders/OrderItemsTable";
import { SignaturePad, type SignaturePadHandle } from "./SignaturePad";
import "./receive.css";

export function ReceivePage() {
  const id = Number(useParams().id);
  const q = useQuery({ queryKey: ["orders", id], queryFn: () => api.getOrder(id), refetchInterval: POLL_MS });
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const pad = useRef<SignaturePadHandle>(null);
  const toast = useToast();
  const nav = useNavigate();
  const qc = useQueryClient();

  const confirm = useMutation({
    mutationFn: () => api.receiveOrder(id, { receiver_name: name.trim(), signature_png: pad.current!.toDataUrl() }),
    onSuccess: () => {
      toast.show(he.receive.confirmed);
      void qc.invalidateQueries({ queryKey: ["orders"] });
      nav(`/branch/orders/${id}`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : he.common.errorTitle),
  });

  if (q.isLoading) return <Loading />;
  if (q.isError || !q.data) return <ErrorBox message={(q.error as Error)?.message ?? ""} />;
  const o = q.data;

  const submit = () => {
    setError(null);
    if (name.trim().length < 2) return setError(he.receive.name);
    if (pad.current?.isEmpty()) return setError(he.receive.emptySignature);
    confirm.mutate();
  };

  return (
    <>
      <div className="page__head">
        <div>
          <Link to={`/branch/orders/${o.id}`} style={{ color: "var(--ink-2)", fontSize: "var(--fs-sm)", textDecoration: "none" }}>
            ‹ {he.orders.orderNo(o.id)}
          </Link>
          <h1 className="page__title">{he.receive.title}</h1>
          <p className="page__sub">{he.receive.subtitle(o.id)}</p>
        </div>
      </div>

      {o.status !== "READY" ? (
        <div className="notice">{he.receive.notReady}</div>
      ) : (
        <div className="receive">
          <Card title={he.summary.items(o.item_count)}>
            <p className="field__hint" style={{ marginBottom: 12 }}>
              {he.receive.intro}
            </p>
            <OrderItemsTable items={o.items} showSupplied />
          </Card>

          <Card title={he.receive.confirm}>
            <div className="receive__form">
              <Field label={he.receive.name} htmlFor="receiver-name" error={error && error === he.receive.name ? "יש להזין שם מלא" : null}>
                <input id="receiver-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder={he.receive.namePlaceholder} autoComplete="name" />
              </Field>
              <Field label={he.receive.signature} htmlFor="signature" error={error && error !== he.receive.name ? error : null}>
                <SignaturePad ref={pad} />
              </Field>
              <div className="receive__actions">
                <Button variant="primary" size="lg" onClick={submit} disabled={confirm.isPending}>
                  {confirm.isPending ? he.receive.confirming : he.receive.confirm}
                </Button>
                <Button variant="ghost" onClick={() => pad.current?.clear()}>
                  {he.receive.clear}
                </Button>
              </div>
              <p className="field__hint">{he.receive.disclaimer}</p>
            </div>
          </Card>
        </div>
      )}
    </>
  );
}
