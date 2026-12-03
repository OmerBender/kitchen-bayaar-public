import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/api";
import type { AnalyticsBucket, AnalyticsFilters, AnalyticsProductRow, AnalyticsView, Measures, ProductOption, RankingFilters } from "@/api/types";
import { Card, ErrorBox, Loading } from "@/components/ui";
import { he } from "@/i18n/he";
import "./analytics.css";

const T = he.analytics;
const MONTHS = ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"];
const BRANCHES = [
  { id: undefined, label: T.bothBranches },
  { id: 1, label: "ראש העין" },
  { id: 2, label: "רמת השרון" },
];

function ilNow() {
  const p = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jerusalem", year: "numeric", month: "2-digit" }).formatToParts(new Date());
  return { year: Number(p.find((x) => x.type === "year")!.value), month: Number(p.find((x) => x.type === "month")!.value) };
}

const pct = (r: number | null) => (r === null ? "—" : `${Math.round(r * 1000) / 10}%`);
const n = (v: number) => v.toLocaleString("he-IL");

type Mode = "time" | "product";

export function AnalyticsPage() {
  const [mode, setMode] = useState<Mode>(() => {
    try {
      return (localStorage.getItem("analytics-mode") as Mode) || "time";
    } catch {
      return "time";
    }
  });
  const pick = (m: Mode) => {
    setMode(m);
    try {
      localStorage.setItem("analytics-mode", m);
    } catch {
      /* ignore */
    }
  };
  return (
    <>
      <div className="page__head">
        <div>
          <h1 className="page__title">{T.title}</h1>
          <p className="page__sub">{T.subtitle}</p>
        </div>
        <div className="seg an-mode" role="tablist" aria-label={T.mode}>
          <button role="tab" aria-selected={mode === "time"} className={mode === "time" ? "active" : ""} onClick={() => pick("time")}>
            {T.byTime}
          </button>
          <button role="tab" aria-selected={mode === "product"} className={mode === "product" ? "active" : ""} onClick={() => pick("product")}>
            {T.byProductView}
          </button>
        </div>
      </div>
      {mode === "time" ? <TimeAnalysis /> : <ProductAnalysis />}
    </>
  );
}

/* =============================== view 1: by time =============================== */
function TimeAnalysis() {
  const now = ilNow();
  const [view, setView] = useState<AnalyticsView>("month");
  const [year, setYear] = useState(now.year);
  const [month, setMonth] = useState(now.month);
  const [branchId, setBranchId] = useState<number | undefined>(undefined);
  const [product, setProduct] = useState<ProductOption | null>(null);
  const [selected, setSelected] = useState<AnalyticsBucket | null>(null);

  const filters: AnalyticsFilters = useMemo(
    () => ({
      view,
      year,
      ...(view === "month" ? { month } : {}),
      ...(branchId !== undefined ? { branch_id: branchId } : {}),
      ...(product?.product_id ? { product_id: product.product_id } : {}),
      ...(product?.product_request_id ? { product_request_id: product.product_request_id } : {}),
    }),
    [view, year, month, branchId, product],
  );

  const summary = useQuery({ queryKey: ["analytics", "summary", filters], queryFn: () => api.analyticsSummary(filters) });
  const series = useQuery({ queryKey: ["analytics", "timeseries", filters], queryFn: () => api.analyticsTimeseries(filters) });
  const products = useQuery({ queryKey: ["analytics", "products", filters], queryFn: () => api.analyticsProducts(filters) });
  const options = useQuery({ queryKey: ["analytics", "options"], queryFn: () => api.analyticsProductOptions() });

  useEffect(() => setSelected(null), [filters]);

  const periodLabel = view === "month" ? `${MONTHS[month - 1]} ${year}` : String(year);
  const years = Array.from({ length: 4 }, (_, i) => now.year - 2 + i);

  return (
    <>
      <div className="an-filters" role="group" aria-label={T.filters}>
        <BranchFilter value={branchId} onChange={setBranchId} />
        <div className="an-filters__group">
          <span className="an-filters__label">{T.timeView}</span>
          <div className="seg" role="tablist" aria-label={T.timeView}>
            <button role="tab" aria-selected={view === "month"} className={view === "month" ? "active" : ""} onClick={() => setView("month")}>
              {T.daysInMonth}
            </button>
            <button role="tab" aria-selected={view === "year"} className={view === "year" ? "active" : ""} onClick={() => setView("year")}>
              {T.monthsInYear}
            </button>
          </div>
        </div>
        <PeriodPickers view={view} year={year} month={month} years={years} onYear={setYear} onMonth={setMonth} idPrefix="an" />
        <ProductPicker options={options.data ?? []} value={product} onChange={setProduct} />
      </div>

      <p className="an-basis">
        {T.basis(periodLabel)}
        {product && (
          <>
            {" · "}
            {T.productOnly(product.name)}
            {product.active === false && ` (${T.inactive})`}
            {product.active === null && ` (${T.proposal})`}
          </>
        )}
      </p>

      {summary.isError && <ErrorBox message={(summary.error as Error).message} onRetry={() => void summary.refetch()} />}
      {summary.data && <Tiles m={summary.data} />}

      <section className="an-chart" aria-label={T.suppliedChart}>
        <div className="an-chart__head">
          <h2 className="an-chart__title">{T.suppliedChart}</h2>
          <div className="an-legend">
            <span style={{ "--sw": "var(--chart-supplied)" } as React.CSSProperties}>{T.supplied}</span>
            <span className="outline" style={{ "--sw": "var(--chart-requested)" } as React.CSSProperties}>
              {T.requestedGap}
            </span>
          </div>
        </div>
        {series.isLoading && <Loading />}
        {series.data && (
          <>
            <div className="an-chart__body">
              <UnitsChart buckets={series.data.buckets} view={view} onPick={setSelected} selected={selected} />
            </div>
            <SelectedBucket bucket={selected} view={view} />
          </>
        )}
      </section>

      <section className="an-chart" aria-label={T.shortageChart}>
        <div className="an-chart__head">
          <h2 className="an-chart__title">{T.shortageChart}</h2>
          <div className="an-legend">
            <span style={{ "--sw": "var(--chart-short)" } as React.CSSProperties}>{T.shortage}</span>
          </div>
        </div>
        {series.data && (
          <div className="an-chart__body">
            <ShortageChart buckets={series.data.buckets} view={view} onPick={setSelected} />
          </div>
        )}
      </section>

      <Card title={T.byProduct}>
        {products.isLoading && <Loading />}
        {products.data && products.data.length === 0 && <p className="an-empty">{T.noData}</p>}
        {products.data && products.data.length > 0 && (
          <div className="table-wrap">
            <table className="table an-table">
              <thead>
                <tr>
                  <th>{T.product}</th>
                  <th className="c">{T.requested}</th>
                  <th className="c">{T.supplied}</th>
                  <th className="c">{T.shortage}</th>
                  <th className="c">{T.rate}</th>
                  <th className="c">{T.orders}</th>
                </tr>
              </thead>
              <tbody>
                {products.data.map((r) => (
                  <tr key={`${r.product_id}-${r.product_request_id}`} className={r.active === false ? "inactive" : ""}>
                    <td>
                      {r.name} <span className="cat" style={{ color: "var(--ink-3)", fontSize: "var(--fs-xs)" }}>{he.categorySingular[r.category]}</span>
                      {r.active === false && <span className="badge badge--plain" style={{ marginInlineStart: 6 }}>{T.inactive}</span>}
                      {r.active === null && <span className="badge badge--plain" style={{ marginInlineStart: 6 }}>{T.proposal}</span>}
                    </td>
                    <td className="c num">{n(r.requested_units)}</td>
                    <td className="c num" style={{ fontWeight: 700 }}>{n(r.supplied_units)}</td>
                    <td className="c num" style={{ color: r.shortage_units ? "var(--chart-short)" : undefined, fontWeight: r.shortage_units ? 700 : 400 }}>{n(r.shortage_units)}</td>
                    <td className="c num">{pct(r.fulfillment_rate)}</td>
                    <td className="c num">{n(r.order_count)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

/* ---------- summary tiles ---------- */
function Tiles({ m }: { m: Measures }) {
  return (
    <div className="an-tiles">
      <div className="an-tile an-tile--supplied">
        <div className="an-tile__label">{T.supplied}</div>
        <div className="an-tile__value num">{n(m.supplied_units)}</div>
        <div className="an-tile__sub">{T.unitsSub}</div>
      </div>
      <div className="an-tile">
        <div className="an-tile__label">{T.requested}</div>
        <div className="an-tile__value num">{n(m.requested_units)}</div>
        <div className="an-tile__sub">{T.unitsSub}</div>
      </div>
      <div className="an-tile an-tile--short">
        <div className="an-tile__label">{T.shortage}</div>
        <div className="an-tile__value num">{n(m.shortage_units)}</div>
        <div className="an-tile__sub">{T.unitsSub}</div>
      </div>
      <div className="an-tile">
        <div className="an-tile__label">{T.rate}</div>
        <div className="an-tile__value num">{pct(m.fulfillment_rate)}</div>
        <div className="an-tile__sub">{T.rateSub}</div>
      </div>
      <div className="an-tile">
        <div className="an-tile__label">{T.orders}</div>
        <div className="an-tile__value num">{n(m.order_count)}</div>
        <div className="an-tile__sub">{T.ordersSub}</div>
      </div>
    </div>
  );
}

/* ---------- charts ---------- */
function bucketTitle(b: AnalyticsBucket, view: AnalyticsView) {
  if (view === "year") return `${MONTHS[Number(b.label) - 1]} ${b.key.slice(0, 4)}`;
  const [y, m, d] = b.key.split("-");
  return `${d}/${m}/${y}`;
}

function UnitsTooltip({ active, payload, view }: { active?: boolean; payload?: Array<{ payload: AnalyticsBucket }>; view: AnalyticsView }) {
  if (!active || !payload?.length) return null;
  const b = payload[0].payload;
  return (
    <div className="an-tooltip">
      <b>{bucketTitle(b, view)}</b>
      <div><span>{T.supplied}</span><span className="num">{n(b.supplied_units)}</span></div>
      <div><span>{T.requested}</span><span className="num">{n(b.requested_units)}</span></div>
      <div><span>{T.shortage}</span><span className="num">{n(b.shortage_units)}</span></div>
      <div><span>{T.rate}</span><span className="num">{pct(b.fulfillment_rate)}</span></div>
      <div><span>{T.orders}</span><span className="num">{n(b.order_count)}</span></div>
    </div>
  );
}

function useChartWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current!;
    const ro = new ResizeObserver(() => setW(el.clientWidth));
    ro.observe(el);
    setW(el.clientWidth);
    return () => ro.disconnect();
  }, []);
  return { ref, w };
}

function UnitsChart({ buckets, view, onPick, selected }: { buckets: AnalyticsBucket[]; view: AnalyticsView; onPick: (b: AnalyticsBucket) => void; selected: AnalyticsBucket | null }) {
  const { ref, w } = useChartWidth();
  const showLabels = w / buckets.length > 34; // exact values on the bars when there is room
  // Stacked: the filled part is what was supplied; the dashed remainder reaches the requested
  // total, so the hollow top of a bar is exactly the shortage. Over-supply shows in the tooltip.
  const data = buckets.map((b) => ({
    ...b,
    name: view === "year" ? MONTHS[Number(b.label) - 1].slice(0, 3) : b.label,
    remainder: Math.max(b.requested_units - b.supplied_units, 0),
    top: Math.max(b.requested_units, b.supplied_units),
  }));
  return (
    <div ref={ref}>
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={data} margin={{ top: 18, right: 4, left: 0, bottom: 0 }} barCategoryGap="22%" onClick={(s) => s?.activePayload?.[0] && onPick(s.activePayload[0].payload as AnalyticsBucket)}>
          <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
          <XAxis dataKey="name" tick={{ fill: "var(--ink-2)", fontSize: 12 }} tickLine={false} axisLine={{ stroke: "var(--line-strong)" }} interval={view === "month" && w < 520 ? 1 : 0} />
          <YAxis tick={{ fill: "var(--ink-3)", fontSize: 12 }} tickLine={false} axisLine={false} allowDecimals={false} width={yAxisWidth(data.map((d) => d.top))} tickFormatter={(v: number) => n(v)} />
          <Tooltip content={<UnitsTooltip view={view} />} cursor={{ fill: "var(--surface-2)" }} />
          <Bar dataKey="supplied_units" stackId="u" fill="var(--chart-supplied)" isAnimationActive={false} />
          <Bar dataKey="remainder" stackId="u" fill="transparent" stroke="var(--chart-requested)" strokeWidth={1.5} strokeDasharray="4 3" radius={[4, 4, 0, 0]} isAnimationActive={false}>
            {showLabels && <LabelList dataKey="supplied_units" position="top" formatter={(v: number) => (v ? n(v) : "")} style={{ fill: "var(--ink)", fontSize: 11, fontWeight: 700 }} />}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      {selected && <span className="visually-hidden">{bucketTitle(selected, view)}</span>}
    </div>
  );
}

/** Enough room for the largest tick label (thousands separators included). */
function yAxisWidth(values: number[]): number {
  const max = Math.max(0, ...values);
  return 22 + n(max).length * 8;
}

function ShortageChart({ buckets, view, onPick }: { buckets: AnalyticsBucket[]; view: AnalyticsView; onPick: (b: AnalyticsBucket) => void }) {
  const { ref, w } = useChartWidth();
  const showLabels = w / buckets.length > 34;
  const data = buckets.map((b) => ({ ...b, name: view === "year" ? MONTHS[Number(b.label) - 1].slice(0, 3) : b.label }));
  const max = Math.max(0, ...buckets.map((b) => b.shortage_units));
  return (
    <div ref={ref}>
      <ResponsiveContainer width="100%" height={180}>
        <BarChart data={data} margin={{ top: 18, right: 4, left: 0, bottom: 0 }} barCategoryGap="22%" onClick={(s) => s?.activePayload?.[0] && onPick(s.activePayload[0].payload as AnalyticsBucket)}>
          <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
          <XAxis dataKey="name" tick={{ fill: "var(--ink-2)", fontSize: 12 }} tickLine={false} axisLine={{ stroke: "var(--line-strong)" }} interval={view === "month" && w < 520 ? 1 : 0} />
          <YAxis tick={{ fill: "var(--ink-3)", fontSize: 12 }} tickLine={false} axisLine={false} allowDecimals={false} width={yAxisWidth([max || 4])} domain={[0, max || 4]} tickFormatter={(v: number) => n(v)} />
          <Tooltip content={<UnitsTooltip view={view} />} cursor={{ fill: "var(--surface-2)" }} />
          <Bar dataKey="shortage_units" fill="var(--chart-short)" radius={[4, 4, 0, 0]} isAnimationActive={false}>
            {showLabels && <LabelList dataKey="shortage_units" position="top" formatter={(v: number) => (v ? n(v) : "")} style={{ fill: "var(--ink)", fontSize: 11, fontWeight: 700 }} />}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Tap target on phones: the clicked bar's exact numbers, kept visible under the chart. */
function SelectedBucket({ bucket, view }: { bucket: AnalyticsBucket | null; view: AnalyticsView }) {
  if (!bucket) return <p className="field__hint" style={{ margin: "4px 0 8px" }}>{T.tapHint}</p>;
  return (
    <div className="an-selected" role="status">
      <span>
        <b>{bucketTitle(bucket, view)}</b>
      </span>
      <span>{T.supplied}: <b className="num">{n(bucket.supplied_units)}</b></span>
      <span>{T.requested}: <b className="num">{n(bucket.requested_units)}</b></span>
      <span>{T.shortage}: <b className="num">{n(bucket.shortage_units)}</b></span>
      <span>{T.rate}: <b className="num">{pct(bucket.fulfillment_rate)}</b></span>
      <span>{T.orders}: <b className="num">{n(bucket.order_count)}</b></span>
    </div>
  );
}

/* ---------- product search (includes inactive products and proposals) ---------- */
function ProductPicker({ options, value, onChange }: { options: ProductOption[]; value: ProductOption | null; onChange: (p: ProductOption | null) => void }) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const matches = useMemo(() => {
    const q = text.trim();
    return options.filter((o) => !q || o.name.includes(q)).slice(0, 40);
  }, [options, text]);
  return (
    <div className="an-product an-filters__group">
      <label className="an-filters__label" htmlFor="an-product">
        {T.product}
      </label>
      <input
        id="an-product"
        className="input"
        role="combobox"
        aria-expanded={open}
        aria-controls="an-product-list"
        placeholder={T.allProducts}
        value={value ? value.name : text}
        onChange={(e) => {
          onChange(null);
          setText(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
      />
      {value && (
        <button type="button" className="an-product__clear" aria-label={T.clearProduct} onClick={() => { onChange(null); setText(""); }}>
          ×
        </button>
      )}
      {open && !value && (
        <div className="an-product__list" id="an-product-list" role="listbox">
          {matches.length === 0 && <p className="an-empty">{T.noProducts}</p>}
          {matches.map((o) => (
            <button
              key={`${o.product_id}-${o.product_request_id}`}
              type="button"
              role="option"
              aria-selected={false}
              className="an-product__opt"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                onChange(o);
                setText("");
                setOpen(false);
              }}
            >
              <span>
                {o.name} <span className="an-product__tag">{he.categorySingular[o.category]}</span>
              </span>
              <span className="an-product__tag">{o.active === false ? T.inactive : o.active === null ? T.proposal : ""}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/* =============================== shared filter pieces =============================== */
function BranchFilter({ value, onChange }: { value: number | undefined; onChange: (v: number | undefined) => void }) {
  return (
    <div className="an-filters__group">
      <span className="an-filters__label">{T.branch}</span>
      <div className="seg" role="tablist" aria-label={T.branch}>
        {BRANCHES.map((b) => (
          <button key={String(b.id)} role="tab" aria-selected={value === b.id} className={value === b.id ? "active" : ""} onClick={() => onChange(b.id)}>
            {b.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function PeriodPickers({ view, year, month, years, onYear, onMonth, idPrefix }: { view: AnalyticsView; year: number; month: number; years: number[]; onYear: (y: number) => void; onMonth: (m: number) => void; idPrefix: string }) {
  return (
    <>
      {view === "month" && (
        <div className="an-filters__group">
          <label className="an-filters__label" htmlFor={`${idPrefix}-month`}>
            {T.month}
          </label>
          <select id={`${idPrefix}-month`} className="select" value={month} onChange={(e) => onMonth(Number(e.target.value))}>
            {MONTHS.map((m, i) => (
              <option key={m} value={i + 1}>
                {m}
              </option>
            ))}
          </select>
        </div>
      )}
      <div className="an-filters__group">
        <label className="an-filters__label" htmlFor={`${idPrefix}-year`}>
          {T.year}
        </label>
        <select id={`${idPrefix}-year`} className="select" value={year} onChange={(e) => onYear(Number(e.target.value))}>
          {years.map((y) => (
            <option key={y} value={y}>
              {y}
            </option>
          ))}
        </select>
      </div>
    </>
  );
}

/* =============================== view 2: by product =============================== */
function ProductAnalysis() {
  const now = ilNow();
  const [view, setView] = useState<AnalyticsView>("month");
  const [year, setYear] = useState(now.year);
  const [month, setMonth] = useState(now.month);
  const [branchId, setBranchId] = useState<number | undefined>(undefined);
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<"desc" | "asc">("desc");
  const years = Array.from({ length: 4 }, (_, i) => now.year - 2 + i);

  const filters: RankingFilters = useMemo(
    () => ({ view, year, ...(view === "month" ? { month } : {}), ...(branchId !== undefined ? { branch_id: branchId } : {}), ...(search.trim() ? { search: search.trim() } : {}), sort }),
    [view, year, month, branchId, search, sort],
  );
  const q = useQuery({ queryKey: ["analytics", "ranking", filters], queryFn: () => api.analyticsProductsRanking(filters) });
  const periodLabel = view === "month" ? `${MONTHS[month - 1]} ${year}` : String(year);
  const d = q.data;

  return (
    <>
      <div className="an-filters" role="group" aria-label={T.filters}>
        <BranchFilter value={branchId} onChange={setBranchId} />
        <div className="an-filters__group">
          <span className="an-filters__label">{T.period}</span>
          <div className="seg" role="tablist" aria-label={T.period}>
            <button role="tab" aria-selected={view === "month"} className={view === "month" ? "active" : ""} onClick={() => setView("month")}>
              {T.aMonth}
            </button>
            <button role="tab" aria-selected={view === "year"} className={view === "year" ? "active" : ""} onClick={() => setView("year")}>
              {T.aYear}
            </button>
          </div>
        </div>
        <PeriodPickers view={view} year={year} month={month} years={years} onYear={setYear} onMonth={setMonth} idPrefix="rk" />
        <div className="an-filters__group">
          <span className="an-filters__label">{T.sort}</span>
          <div className="seg" role="tablist" aria-label={T.sort}>
            <button role="tab" aria-selected={sort === "desc"} className={sort === "desc" ? "active" : ""} onClick={() => setSort("desc")}>
              {T.sortDesc}
            </button>
            <button role="tab" aria-selected={sort === "asc"} className={sort === "asc" ? "active" : ""} onClick={() => setSort("asc")}>
              {T.sortAsc}
            </button>
          </div>
        </div>
        <div className="an-filters__group an-search">
          <label className="an-filters__label" htmlFor="rk-search">
            {T.product}
          </label>
          <input id="rk-search" className="input" type="search" placeholder={T.searchPlaceholder} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
      </div>

      <p className="an-basis">{T.basis(periodLabel)}{search.trim() && ` · ${T.searchOnly(search.trim())}`}</p>

      {q.isError && <ErrorBox message={(q.error as Error).message} onRetry={() => void q.refetch()} />}
      {q.isLoading && <Loading />}
      {d && (
        <>
          <div className="an-tiles an-tiles--4">
            <RankTile label={T.topProduct} rows={d.summary.top} tied={d.summary.top_tied} tone="supplied" />
            <RankTile label={T.bottomProduct} rows={d.summary.bottom} tied={d.summary.bottom_tied} tone="short" hint={T.bottomHint} />
            <div className="an-tile">
              <div className="an-tile__label">{T.totalSupplied}</div>
              <div className="an-tile__value num">{n(d.summary.total_supplied_units)}</div>
              <div className="an-tile__sub">{T.unitsSub}</div>
            </div>
            <div className="an-tile">
              <div className="an-tile__label">{T.distinctProducts}</div>
              <div className="an-tile__value num">{n(d.summary.distinct_products)}</div>
              <div className="an-tile__sub">{T.distinctSub}</div>
            </div>
          </div>

          <section className="an-chart" aria-label={T.rankingChart}>
            <div className="an-chart__head">
              <h2 className="an-chart__title">{T.rankingChart}</h2>
              <div className="an-legend">
                <span style={{ "--sw": "var(--chart-supplied)" } as React.CSSProperties}>{T.supplied}</span>
              </div>
            </div>
            {d.supplied.length === 0 ? <p className="an-empty">{T.noData}</p> : <RankingChart rows={d.supplied} />}
          </section>

          <Card title={T.notSupplied}>
            {d.not_supplied.length === 0 ? (
              <p className="an-empty">{T.allSupplied}</p>
            ) : (
              <>
                <p className="field__hint" style={{ marginBottom: 10 }}>{T.notSuppliedHint}</p>
                <ul className="an-zero">
                  {d.not_supplied.map((r) => (
                    <li key={`${r.product_id}-${r.product_request_id}`} className={r.reason === "ordered_not_supplied" ? "an-zero__item an-zero__item--ordered" : "an-zero__item"}>
                      <span>
                        {r.name}
                        {r.active === false && <span className="an-product__tag"> · {T.inactive}</span>}
                        {r.active === null && <span className="an-product__tag"> · {T.proposal}</span>}
                      </span>
                      <span className="an-product__tag">{r.reason === "ordered_not_supplied" ? T.orderedNotSupplied(r.requested_units) : T.notOrdered}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </Card>
        </>
      )}
    </>
  );
}

function RankTile({ label, rows, tied, tone, hint }: { label: string; rows: AnalyticsProductRow[]; tied: boolean; tone: "supplied" | "short"; hint?: string }) {
  return (
    <div className={`an-tile an-tile--rank an-tile--${tone}`}>
      <div className="an-tile__label">{label}</div>
      {rows.length === 0 ? (
        <div className="an-tile__value" style={{ fontSize: "var(--fs-lg)" }}>—</div>
      ) : (
        <>
          <div className="an-tile__value num">{n(rows[0].supplied_units)}</div>
          <div className="an-tile__names">
            {rows.map((r) => (
              <span key={`${r.product_id}-${r.product_request_id}`}>{r.name}</span>
            ))}
          </div>
          {tied && <div className="an-tile__tie">{T.tie(rows.length)}</div>}
        </>
      )}
      {hint && !tied && <div className="an-tile__sub">{hint}</div>}
    </div>
  );
}

/** Horizontal bar per product, growing from the name (right) leftwards, exact units beside it.
 *  Plain HTML rather than SVG: natively RTL, readable at any width, and every value is visible. */
function RankingChart({ rows }: { rows: AnalyticsProductRow[] }) {
  const max = Math.max(1, ...rows.map((r) => r.supplied_units));
  return (
    <ol className="an-bars">
      {rows.map((r) => (
        <li
          key={`${r.product_id}-${r.product_request_id}`}
          className="an-bars__row"
          title={`${T.supplied}: ${n(r.supplied_units)} · ${T.requested}: ${n(r.requested_units)} · ${T.shortage}: ${n(r.shortage_units)} · ${T.orders}: ${n(r.order_count)}`}
        >
          <span className="an-bars__name">
            {r.name}
            {r.active === false && <span className="an-product__tag"> ({T.inactive})</span>}
            {r.active === null && <span className="an-product__tag"> ({T.proposal})</span>}
          </span>
          <span className="an-bars__value num">{n(r.supplied_units)}</span>
          <span className="an-bars__track">
            <span className="an-bars__fill" style={{ width: `${(r.supplied_units / max) * 100}%` }} />
          </span>
          <span className="an-bars__meta">
            {T.requested} <span className="num">{n(r.requested_units)}</span>
            {r.shortage_units > 0 && (
              <>
                {" · "}
                <span className="an-bars__short">{T.shortage} <span className="num">{n(r.shortage_units)}</span></span>
              </>
            )}
            {" · "}
            {T.orders} <span className="num">{n(r.order_count)}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

