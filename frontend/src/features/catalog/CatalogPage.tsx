import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/api";
import { ApiError, CATEGORIES, type Product, type ProductCategory } from "@/api/types";
import { useAuth } from "@/auth/AuthContext";
import { Button, Card, ErrorBox, Field, Loading, Modal, Stepper } from "@/components/ui";
import { useToast } from "@/components/ui/Toast";
import { he } from "@/i18n/he";
import { useOrderDraft } from "./useOrderDraft";
import "./catalog.css";



export function CatalogPage() {
  const { user } = useAuth();
  const draft = useOrderDraft();
  const [search, setSearch] = useState("");
  const [cat, setCat] = useState<ProductCategory | "ALL">("ALL");
  const [confirm, setConfirm] = useState(false);
  const [summaryOpen, setSummaryOpen] = useState(false);
  const toast = useToast();
  const nav = useNavigate();
  const qc = useQueryClient();

  const products = useQuery({ queryKey: ["products"], queryFn: () => api.listProducts() });

  const submit = useMutation({
    mutationFn: () =>
      api.createOrder({ items: draft.toPayload(), notes: draft.notes || null, idempotency_key: crypto.randomUUID() }),
    onSuccess: (order) => {
      toast.show(he.summary.sent(order.id));
      draft.clear();
      setConfirm(false);
      void qc.invalidateQueries({ queryKey: ["orders"] });
      nav(`/branch/orders/${order.id}`);
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : he.common.errorTitle),
  });

  const grouped = useMemo(() => {
    const list = (products.data ?? []).filter((p) => (cat === "ALL" || p.category === cat) && (!search || p.name.includes(search.trim())));
    return CATEGORIES.map((c) => ({ category: c, items: list.filter((p) => p.category === c) })).filter((g) => g.items.length);
  }, [products.data, cat, search]);

  return (
    <>
      <div className="page__head">
        <div>
          <h1 className="page__title">{he.catalog.title}</h1>
          <p className="page__sub">{he.catalog.subtitle(user?.branch?.display_name ?? "")}</p>
        </div>
      </div>

      <div className="catalog">
        <div>
          <div className="catalog__toolbar">
            <input
              id="catalog-search"
              className="input catalog__search"
              type="search"
              placeholder={he.common.search}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              aria-label={he.common.search}
            />
            <div className="seg" role="tablist" aria-label="קטגוריה">
              <button role="tab" aria-selected={cat === "ALL"} className={cat === "ALL" ? "active" : ""} onClick={() => setCat("ALL")}>
                הכול
              </button>
              {CATEGORIES.map((c) => (
                <button key={c} role="tab" aria-selected={cat === c} className={cat === c ? "active" : ""} onClick={() => setCat(c)}>
                  {he.category[c]}
                </button>
              ))}
            </div>
          </div>

          {products.isLoading && <Loading />}
          {products.isError && <ErrorBox message={(products.error as Error).message} onRetry={() => void products.refetch()} />}
          {products.data && grouped.length === 0 && <p className="empty">{he.catalog.emptySearch}</p>}

          {grouped.map((g) => (
            <section className="group" key={g.category} aria-labelledby={`group-${g.category}`}>
              <h2 className="group__title" id={`group-${g.category}`}>
                {he.category[g.category]} <span className="group__count num">{g.items.length}</span>
              </h2>
              <div className="product-list">
                {g.items.map((p) => (
                  <ProductRow key={p.id} product={p} qty={draft.lines[`p${p.id}`]?.quantity ?? 0} onChange={(q) => draft.setProductQty(p, q)} />
                ))}
              </div>
            </section>
          ))}

          <SuggestProduct onAdd={draft.addNewProduct} />
        </div>

        <aside className={`summary ${summaryOpen ? "summary--open" : ""}`} aria-label={he.summary.title}>
          <button className="summary__toggle" onClick={() => setSummaryOpen((o) => !o)} aria-expanded={summaryOpen}>
            <span>
              {he.summary.title} · {he.summary.units(draft.totals.units)}
            </span>
            <span aria-hidden="true">{summaryOpen ? "▾" : "▴"}</span>
          </button>
          <div className="summary__head">
            <span className="summary__title">{he.summary.title}</span>
            <span className="summary__meta">{he.summary.items(draft.totals.items)}</span>
          </div>
          {draft.ordered.length === 0 ? (
            <div className="summary__empty">
              <p style={{ fontWeight: 600, color: "var(--ink)" }}>{he.summary.empty}</p>
              <p style={{ fontSize: "var(--fs-sm)" }}>{he.summary.emptyHint}</p>
            </div>
          ) : (
            <>
              <div className="summary__lines">
                {draft.ordered.map((l) => (
                  <div className="summary__line" key={l.key}>
                    <span className="summary__line-name">
                      {l.name}
                      {l.newProduct && <span className="product-row__badge">{he.summary.newProposal}</span>}
                    </span>
                    <span className="summary__qty num">{l.quantity}</span>
                    <button className="summary__remove" onClick={() => draft.setLineQty(l.key, 0)} aria-label={`הסרת ${l.name}`}>
                      ×
                    </button>
                  </div>
                ))}
              </div>
              <div className="summary__foot">
                <div className="summary__total">
                  <span>{he.common.total}</span>
                  <span>
                    <b className="num">{draft.totals.units}</b> {he.common.units}
                  </span>
                </div>
                <Field label={he.summary.notesLabel} htmlFor="order-notes">
                  <textarea id="order-notes" className="textarea" placeholder={he.summary.notesPlaceholder} value={draft.notes} onChange={(e) => setNotesSafe(e.target.value)} />
                </Field>
                <Button variant="primary" size="lg" block onClick={() => setConfirm(true)}>
                  {he.summary.submit}
                </Button>
                <Button variant="ghost" size="sm" onClick={draft.clear}>
                  {he.summary.clear}
                </Button>
              </div>
            </>
          )}
        </aside>
      </div>

      <Modal
        open={confirm}
        title={he.summary.confirmTitle}
        onClose={() => setConfirm(false)}
        actions={
          <>
            <Button variant="primary" size="lg" onClick={() => submit.mutate()} disabled={submit.isPending}>
              {submit.isPending ? he.summary.submitting : he.summary.confirmYes}
            </Button>
            <Button variant="ghost" onClick={() => setConfirm(false)}>
              {he.common.cancel}
            </Button>
          </>
        }
      >
        <p>{he.summary.confirmBody(draft.totals.items, draft.totals.units)}</p>
        <ul style={{ margin: "12px 0 0", paddingInlineStart: 18 }}>
          {draft.ordered.map((l) => (
            <li key={l.key}>
              {l.name} — <span className="num">{l.quantity}</span>
            </li>
          ))}
        </ul>
      </Modal>
    </>
  );

  function setNotesSafe(v: string) {
    draft.setNotes(v.slice(0, 2000));
  }
}

function ProductRow({ product, qty, onChange }: { product: Product; qty: number; onChange: (q: number) => void }) {
  return (
    <div className={`product-row ${qty > 0 ? "product-row--selected" : ""}`}>
      <span className="product-row__name">{product.name}</span>
      <Stepper value={qty} onChange={onChange} label={product.name} />
    </div>
  );
}

function SuggestProduct({ onAdd }: { onAdd: (name: string, category: ProductCategory, qty: number) => void }) {
  const [name, setName] = useState("");
  const [category, setCategory] = useState<ProductCategory>("SANDWICH");
  const [qty, setQty] = useState(1);
  const toast = useToast();
  return (
    <Card title={he.catalog.suggestNew} className="suggest">
      <p className="field__hint" style={{ marginBottom: 12 }}>
        {he.catalog.suggestHint}
      </p>
      <div className="suggest__form">
        <Field label={he.catalog.suggestName} htmlFor="suggest-name">
          <input id="suggest-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="למשל: כריך סביח" />
        </Field>
        <Field label={he.catalog.suggestCategory} htmlFor="suggest-cat">
          <select id="suggest-cat" className="select" value={category} onChange={(e) => setCategory(e.target.value as ProductCategory)}>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {he.category[c]}
              </option>
            ))}
          </select>
        </Field>
        <Stepper value={qty} onChange={setQty} min={1} label={he.catalog.suggestNew} />
        <Button
          variant="primary"
          onClick={() => {
            const n = name.trim().replace(/\s+/g, " ");
            if (n.length < 2) return;
            onAdd(n, category, qty);
            toast.show(`"${n}" נוסף להזמנה כהצעה`);
            setName("");
            setQty(1);
          }}
          disabled={name.trim().length < 2}
        >
          {he.catalog.suggestAdd}
        </Button>
      </div>
    </Card>
  );
}
