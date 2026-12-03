import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api";
import { CATEGORIES, ApiError, type ProductCategory } from "@/api/types";
import { Button, Card, Field, Loading } from "@/components/ui";
import { useToast } from "@/components/ui/Toast";
import { he } from "@/i18n/he";
import { fmtDateTime } from "@/lib/format";
import "./kitchen.css";

const T = he.kitchen.products;

export function ProductsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const [showInactive, setShowInactive] = useState(false);
  const [name, setName] = useState("");
  const [category, setCategory] = useState<ProductCategory>("SANDWICH");

  const products = useQuery({ queryKey: ["products", "kitchen", showInactive], queryFn: () => api.listProducts({ active: showInactive ? "all" : "true" }) });
  const requests = useQuery({ queryKey: ["product-requests"], queryFn: () => api.listProductRequests() });
  const onError = (e: unknown) => toast.error(e instanceof ApiError ? e.message : he.common.errorTitle);
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["products"] });
    void qc.invalidateQueries({ queryKey: ["product-requests"] });
  };

  const create = useMutation({
    mutationFn: () => api.createProduct({ name, category }),
    onSuccess: (p) => {
      toast.show(`"${p.name}" נוסף לקטלוג`);
      setName("");
      invalidate();
    },
    onError,
  });
  const toggle = useMutation({ mutationFn: (p: { id: number; active: boolean }) => api.updateProduct(p.id, { active: p.active }), onSuccess: invalidate, onError });
  // inline edit (rename / move category). History keeps the name snapshot of every past order.
  const [editing, setEditing] = useState<{ id: number; name: string; category: ProductCategory } | null>(null);
  const edit = useMutation({
    mutationFn: (e: { id: number; name: string; category: ProductCategory }) => api.updateProduct(e.id, { name: e.name.trim(), category: e.category }),
    onSuccess: (p) => {
      toast.show(`"${p.name}" עודכן`);
      setEditing(null);
      invalidate();
    },
    onError,
  });
  const approve = useMutation({ mutationFn: (id: number) => api.approveProductRequest(id), onSuccess: () => { toast.show("ההצעה אושרה והמוצר נוסף לקטלוג"); invalidate(); }, onError });
  const decline = useMutation({ mutationFn: (id: number) => api.rejectProductRequest(id), onSuccess: () => { toast.show("ההצעה נדחתה"); invalidate(); }, onError });

  return (
    <>
      <div className="page__head">
        <h1 className="page__title">{T.title}</h1>
        <label className="toggle">
          <input type="checkbox" id="show-inactive" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} /> {T.showInactive}
        </label>
      </div>
      <div className="products-grid">
        <div className="detail__stack">
          <Card title={T.add}>
            <div className="suggest__form" style={{ gridTemplateColumns: "minmax(0,1fr) 140px auto" }}>
              <Field label={T.name} htmlFor="new-product-name">
                <input id="new-product-name" className="input" value={name} onChange={(e) => setName(e.target.value)} />
              </Field>
              <Field label={he.catalog.suggestCategory} htmlFor="new-product-cat">
                <select id="new-product-cat" className="select" value={category} onChange={(e) => setCategory(e.target.value as ProductCategory)}>
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {he.category[c]}
                    </option>
                  ))}
                </select>
              </Field>
              <Button variant="kitchen" onClick={() => create.mutate()} disabled={name.trim().length < 2 || create.isPending}>
                {T.add}
              </Button>
            </div>
          </Card>
          <Card>
            <p className="field__hint" style={{ marginBottom: 10 }}>{T.deactivateHint}</p>
            {products.isLoading && <Loading />}
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>{T.name}</th>
                    <th>קטגוריה</th>
                    <th>מצב</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {products.data?.map((p) =>
                    editing?.id === p.id ? (
                      <tr key={p.id} className="product-edit-row">
                        <td>
                          <input
                            className="input"
                            aria-label={T.name}
                            value={editing.name}
                            onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                            onKeyDown={(e) => e.key === "Enter" && editing.name.trim().length >= 2 && edit.mutate(editing)}
                            autoFocus
                          />
                        </td>
                        <td>
                          <select className="select" aria-label="קטגוריה" value={editing.category} onChange={(e) => setEditing({ ...editing, category: e.target.value as ProductCategory })}>
                            {CATEGORIES.map((c) => (
                              <option key={c} value={c}>
                                {he.category[c]}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td>
                          <span className={`badge badge--plain ${p.active ? "badge--READY" : ""}`}>{p.active ? T.active : T.inactive}</span>
                        </td>
                        <td style={{ textAlign: "left", whiteSpace: "nowrap" }}>
                          <Button size="sm" variant="kitchen" onClick={() => edit.mutate(editing)} disabled={edit.isPending || editing.name.trim().length < 2}>
                            {T.save}
                          </Button>{" "}
                          <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>
                            {he.common.cancel}
                          </Button>
                        </td>
                      </tr>
                    ) : (
                      <tr key={p.id} style={{ opacity: p.active ? 1 : 0.6 }}>
                        <td style={{ fontWeight: 600 }}>{p.name}</td>
                        <td>{he.category[p.category]}</td>
                        <td>
                          <span className={`badge badge--plain ${p.active ? "badge--READY" : ""}`}>{p.active ? T.active : T.inactive}</span>
                        </td>
                        <td style={{ textAlign: "left", whiteSpace: "nowrap" }}>
                          <Button size="sm" variant="ghost" onClick={() => setEditing({ id: p.id, name: p.name, category: p.category })} aria-label={`${T.edit}, ${p.name}`}>
                            {T.edit}
                          </Button>{" "}
                          <Button size="sm" variant={p.active ? "ghost" : "primary"} onClick={() => toggle.mutate({ id: p.id, active: !p.active })}>
                            {p.active ? T.deactivate : T.activate}
                          </Button>
                        </td>
                      </tr>
                    ),
                  )}
                </tbody>
              </table>
            </div>
          </Card>
        </div>

        <Card title={T.requests}>
          {requests.isLoading && <Loading />}
          {requests.data?.length === 0 && <p className="field__hint">אין הצעות חדשות מהסניפים</p>}
          {requests.data?.map((r) => (
            <div className="req-item" key={r.id}>
              <div>
                <div style={{ fontWeight: 600 }}>
                  {r.name} <span className="cat" style={{ color: "var(--ink-3)", fontSize: "var(--fs-xs)" }}>{he.categorySingular[r.category]}</span>
                </div>
                <div className="field__hint">
                  {T.fromBranch(r.branch_id === 1 ? "ראש העין" : "רמת השרון")} · <span className="num">{fmtDateTime(r.created_at)}</span>
                </div>
              </div>
              <span className={`badge badge--plain ${r.status === "PENDING" ? "badge--SUBMITTED" : r.status === "APPROVED" ? "badge--READY" : "badge--REJECTED"}`}>
                {r.status === "PENDING" ? T.pending : r.status === "APPROVED" ? T.approved : T.declined}
              </span>
              {r.status === "PENDING" && (
                <div className="req-item__actions">
                  <Button size="sm" variant="kitchen" onClick={() => approve.mutate(r.id)}>{T.approve}</Button>
                  <Button size="sm" variant="ghost" onClick={() => decline.mutate(r.id)}>{T.decline}</Button>
                </div>
              )}
            </div>
          ))}
        </Card>
      </div>
    </>
  );
}
