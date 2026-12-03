import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, POLL_MS } from "@/api";
import { EmptyState, ErrorBox, Loading, StatusBadge } from "@/components/ui";
import { he } from "@/i18n/he";
import { fmtDateTime } from "@/lib/format";
import "./orders.css";

export function BranchOrdersPage() {
  const orders = useQuery({ queryKey: ["orders", "branch"], queryFn: () => api.listOrders({ page_size: 50 }), refetchInterval: POLL_MS });
  return (
    <>
      <div className="page__head">
        <h1 className="page__title">{he.orders.title}</h1>
        <Link className="btn btn--primary" to="/branch/catalog">
          {he.nav.catalog}
        </Link>
      </div>
      {orders.isLoading && <Loading />}
      {orders.isError && <ErrorBox message={(orders.error as Error).message} onRetry={() => void orders.refetch()} />}
      {orders.data?.items.length === 0 && (
        <EmptyState title={he.orders.empty} hint={he.orders.emptyHint} action={<Link className="btn btn--primary" to="/branch/catalog">{he.nav.catalog}</Link>} />
      )}
      <div className="order-list">
        {orders.data?.items.map((o) => (
          <Link key={o.id} to={`/branch/orders/${o.id}`} className="order-card">
            <span className="order-card__id num">{o.id}</span>
            <span>
              <StatusBadge status={o.status} />
              <div className="order-card__meta" style={{ marginTop: 6 }}>
                <span>
                  {he.orders.submittedAt} <span className="num">{fmtDateTime(o.submitted_at)}</span>
                </span>
                {o.finalized_at && (
                  <span>
                    {he.orders.finalizedAt} <span className="num">{fmtDateTime(o.finalized_at)}</span>
                  </span>
                )}
                {o.has_changes && <span style={{ color: "var(--short)", fontWeight: 600 }}>{he.orders.changesNotice}</span>}
              </div>
            </span>
            <span className="order-card__units">
              <span className="num">{o.supplied_units ?? o.requested_units}</span> {he.common.units}
              <small>{he.summary.items(o.item_count)}</small>
            </span>
          </Link>
        ))}
      </div>
    </>
  );
}
