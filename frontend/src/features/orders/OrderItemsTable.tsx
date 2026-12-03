import type { OrderItem } from "@/api/types";
import { he } from "@/i18n/he";

/** Requested vs supplied for a finalized (or in-preparation) order. Shared by branch and kitchen views. */
export function OrderItemsTable({ items, showSupplied }: { items: OrderItem[]; showSupplied: boolean }) {
  const totalReq = items.reduce((s, i) => s + i.requested_quantity, 0);
  const totalSup = items.reduce((s, i) => s + (i.supplied_quantity ?? 0), 0);
  const allKnown = items.every((i) => i.supplied_quantity !== null);
  return (
    <div className="table-wrap">
      <table className="table items-table">
        <thead>
          <tr>
            <th>מוצר</th>
            <th className="c">{he.common.requested}</th>
            {showSupplied && (
              <>
                <th className="c">{he.common.supplied}</th>
                <th>{he.common.diff}</th>
              </>
            )}
          </tr>
        </thead>
        <tbody>
          {items.map((it) => {
            const diff = it.supplied_quantity === null ? null : it.supplied_quantity - it.requested_quantity;
            return (
              <tr key={it.id}>
                <td className="name">
                  {it.product_name_snapshot}
                  <span className="cat">{he.categorySingular[it.category_snapshot]}</span>
                  {it.product_request_id && <span className="cat">· {he.summary.newProposal}</span>}
                </td>
                <td className={`c num qty-cell ${showSupplied ? "qty-cell--muted" : ""}`}>{it.requested_quantity}</td>
                {showSupplied && (
                  <>
                    <td className="c num qty-cell">{it.supplied_quantity ?? he.common.none}</td>
                    <td>
                      {diff === null ? null : diff === 0 ? (
                        <span className="diff diff--zero">{he.kitchen.asRequested}</span>
                      ) : (
                        <>
                          <span className={`diff ${diff < 0 ? "diff--short" : "diff--over"}`}>
                            {diff < 0 ? he.kitchen.shortage(-diff) : he.kitchen.over(diff)}
                          </span>
                          {it.change_reason && <div className="reason">{it.change_reason}</div>}
                        </>
                      )}
                    </td>
                  </>
                )}
              </tr>
            );
          })}
        </tbody>
        <tfoot>
          <tr>
            <th>{he.common.total}</th>
            <th className="c num">{totalReq}</th>
            {showSupplied && (
              <>
                <th className="c num">{allKnown ? totalSup : he.common.none}</th>
                <th>
                  {allKnown && totalSup !== totalReq && (
                    <span className={`diff ${totalSup < totalReq ? "diff--short" : "diff--over"}`}>
                      {totalSup < totalReq ? he.kitchen.shortage(totalReq - totalSup) : he.kitchen.over(totalSup - totalReq)}
                    </span>
                  )}
                </th>
              </>
            )}
          </tr>
        </tfoot>
      </table>
    </div>
  );
}
