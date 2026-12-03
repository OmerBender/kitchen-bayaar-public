"""Supplier analytics: SQL aggregates over finalized orders (READY/RECEIVED), by finalized_at.

Rules (CLAUDE.md "Mandatory analytics rules", docs/08):
  * only READY/RECEIVED orders; SUBMITTED/PREPARING/REJECTED never appear;
  * an order is counted exactly once (RECEIVED adds nothing);
  * all four measures come from the item rows: requested, supplied, shortage, fulfillment rate;
  * time buckets and filters use finalized_at in Asia/Jerusalem; every bucket is zero-filled.
No counters or summary tables: everything is computed here on demand.
"""

import calendar
import csv
import io
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.core import errors
from app.models.enums import CATEGORY_ORDER
from app.models import Branch, Order, OrderItem, Product, ProductRequest
from app.schemas.analytics import (
    AnalyticsFilters,
    Bucket,
    Measures,
    NotSuppliedRow,
    ProductOption,
    ProductRow,
    RankingFilters,
    RankingOut,
    RankingSummary,
    SummaryOut,
    TimeseriesOut,
)

IL_TZ = ZoneInfo("Asia/Jerusalem")
ELIGIBLE = ("READY", "RECEIVED")


# --- period ----------------------------------------------------------------------


def period_bounds(f: AnalyticsFilters) -> tuple[datetime, datetime]:
    """[start, end) of the selected month/year as aware datetimes in Asia/Jerusalem."""
    if f.view == "month":
        start = datetime(f.year, f.month, 1, tzinfo=IL_TZ)  # type: ignore[arg-type]
        end = datetime(f.year + (f.month == 12), 1 if f.month == 12 else f.month + 1, 1, tzinfo=IL_TZ)  # type: ignore[operator]
    else:
        start = datetime(f.year, 1, 1, tzinfo=IL_TZ)
        end = datetime(f.year + 1, 1, 1, tzinfo=IL_TZ)
    return start, end


def _bucket_keys(f: AnalyticsFilters) -> list[tuple[str, str]]:
    if f.view == "month":
        days = calendar.monthrange(f.year, f.month)[1]  # type: ignore[arg-type]
        return [(date(f.year, f.month, d).isoformat(), str(d)) for d in range(1, days + 1)]  # type: ignore[arg-type]
    return [(f"{f.year}-{m:02d}", str(m)) for m in range(1, 13)]


# --- query building ---------------------------------------------------------------


def _validate_filters(db: Session, f: AnalyticsFilters) -> None:
    if f.branch_id is not None and db.get(Branch, f.branch_id) is None:
        raise errors.not_found("הסניף", "branch_not_found")
    if f.product_id is not None and db.get(Product, f.product_id) is None:
        raise errors.not_found("המוצר", "product_not_found")
    if f.product_request_id is not None and db.get(ProductRequest, f.product_request_id) is None:
        raise errors.not_found("הצעת המוצר", "product_request_not_found")


def _local_finalized():
    """finalized_at as a naive timestamp in Asia/Jerusalem (PostgreSQL AT TIME ZONE)."""
    return func.timezone("Asia/Jerusalem", Order.finalized_at)


def _where(f: AnalyticsFilters):
    start, end = period_bounds(f)
    conds = [
        Order.status.in_(ELIGIBLE),
        Order.finalized_at.is_not(None),
        Order.finalized_at >= start,
        Order.finalized_at < end,
    ]
    if f.branch_id is not None:
        conds.append(Order.branch_id == f.branch_id)
    if f.product_id is not None:
        conds.append(OrderItem.product_id == f.product_id)
    if f.product_request_id is not None:
        conds.append(OrderItem.product_request_id == f.product_request_id)
    if f.category is not None:
        conds.append(OrderItem.category_snapshot == f.category.value)
    return and_(*conds)


_requested = func.coalesce(func.sum(OrderItem.requested_quantity), 0)
_supplied = func.coalesce(func.sum(OrderItem.supplied_quantity), 0)
_shortage = func.coalesce(func.sum(func.greatest(OrderItem.requested_quantity - OrderItem.supplied_quantity, 0)), 0)
_orders = func.count(func.distinct(Order.id))


def _measures(row) -> Measures:
    req, sup, short, n = int(row.requested or 0), int(row.supplied or 0), int(row.shortage or 0), int(row.orders or 0)
    return Measures(
        requested_units=req,
        supplied_units=sup,
        shortage_units=short,
        fulfillment_rate=(sup / req) if req else None,
        order_count=n,
    )


# --- public API --------------------------------------------------------------------


def summary(db: Session, f: AnalyticsFilters) -> SummaryOut:
    _validate_filters(db, f)
    row = db.execute(
        select(
            _requested.label("requested"),
            _supplied.label("supplied"),
            _shortage.label("shortage"),
            _orders.label("orders"),
        )
        .select_from(Order)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(_where(f))
    ).one()
    start, end = period_bounds(f)
    return SummaryOut(
        **_measures(row).model_dump(),
        view=f.view,
        year=f.year,
        month=f.month,
        period_start=start.isoformat(),
        period_end=end.isoformat(),
    )


def timeseries(db: Session, f: AnalyticsFilters) -> TimeseriesOut:
    _validate_filters(db, f)
    local = _local_finalized()
    key = func.to_char(local, "YYYY-MM-DD") if f.view == "month" else func.to_char(local, "YYYY-MM")
    rows = db.execute(
        select(
            key.label("key"),
            _requested.label("requested"),
            _supplied.label("supplied"),
            _shortage.label("shortage"),
            _orders.label("orders"),
        )
        .select_from(Order)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(_where(f))
        .group_by(key)
    ).all()
    by_key = {r.key: _measures(r) for r in rows}
    empty = Measures(requested_units=0, supplied_units=0, shortage_units=0, fulfillment_rate=None, order_count=0)
    buckets = [Bucket(key=k, label=label, **(by_key.get(k) or empty).model_dump()) for k, label in _bucket_keys(f)]
    return TimeseriesOut(view=f.view, year=f.year, month=f.month, buckets=buckets)


def products(db: Session, f: AnalyticsFilters) -> list[ProductRow]:
    _validate_filters(db, f)
    # the snapshot keeps historical names; prefer the current catalog name when it exists
    name_expr = func.coalesce(Product.name, func.max(OrderItem.product_name_snapshot)).label("name")
    rows = db.execute(
        select(
            OrderItem.product_id,
            OrderItem.product_request_id,
            name_expr,
            func.max(OrderItem.category_snapshot).label("category"),
            Product.active,
            _requested.label("requested"),
            _supplied.label("supplied"),
            _shortage.label("shortage"),
            _orders.label("orders"),
        )
        .select_from(Order)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .outerjoin(Product, Product.id == OrderItem.product_id)
        .where(_where(f))
        .group_by(OrderItem.product_id, OrderItem.product_request_id, Product.name, Product.active)
        .order_by(_supplied.desc(), name_expr)
    ).all()
    return [
        ProductRow(
            product_id=r.product_id,
            product_request_id=r.product_request_id,
            name=r.name,
            category=r.category,
            active=r.active,
            **_measures(r).model_dump(),
        )
        for r in rows
    ]


def product_options(db: Session) -> list[ProductOption]:
    """Everything the product filter may name: all catalog products (active or not) and every
    proposal that was supplied as a one-off in a finalized order."""
    catalog = [
        ProductOption(product_id=p.id, product_request_id=None, name=p.name, category=p.category, active=p.active)
        for p in db.scalars(
            select(Product).order_by(
                case(CATEGORY_ORDER, value=Product.category, else_=len(CATEGORY_ORDER)), Product.active.desc(), Product.name
            )
        )
    ]
    proposals = db.execute(
        select(OrderItem.product_request_id, func.max(OrderItem.product_name_snapshot), func.max(OrderItem.category_snapshot))
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.status.in_(ELIGIBLE), OrderItem.product_request_id.is_not(None))
        .group_by(OrderItem.product_request_id)
        .order_by(func.max(OrderItem.product_name_snapshot))
    ).all()
    return catalog + [
        ProductOption(product_id=None, product_request_id=rid, name=name, category=cat, active=None) for rid, name, cat in proposals
    ]


def products_ranking(db: Session, rf: RankingFilters) -> RankingOut:
    """Rank products by units actually supplied in the period (one branch or both).

    Only products with supplied > 0 are ranked; products ordered-but-not-supplied or not ordered
    at all in the period are returned separately so they are never the "least supplied".
    """
    base = AnalyticsFilters(view=rf.view, year=rf.year, month=rf.month, branch_id=rf.branch_id)
    rows = products(db, base)
    needle = (rf.search or "").strip().lower()
    if needle:
        rows = [r for r in rows if needle in r.name.lower()]

    supplied = [r for r in rows if r.supplied_units > 0]
    supplied.sort(key=lambda r: (r.supplied_units, r.name) if rf.sort == "asc" else (-r.supplied_units, r.name))
    supplied_keys = {(r.product_id, r.product_request_id) for r in supplied}

    # ordered in the period but nothing supplied
    not_supplied: list[NotSuppliedRow] = [
        NotSuppliedRow(
            product_id=r.product_id,
            product_request_id=r.product_request_id,
            name=r.name,
            category=r.category,
            active=r.active,
            requested_units=r.requested_units,
            reason="ordered_not_supplied",
        )
        for r in rows
        if r.supplied_units == 0
    ]
    seen = supplied_keys | {(r.product_id, r.product_request_id) for r in not_supplied}
    # catalog products (and known proposals) with no finalized order in the period
    for opt in product_options(db):
        key = (opt.product_id, opt.product_request_id)
        if key in seen or (needle and needle not in opt.name.lower()):
            continue
        not_supplied.append(NotSuppliedRow(**opt.model_dump(), requested_units=0, reason="not_ordered"))
    not_supplied.sort(key=lambda r: (r.reason != "ordered_not_supplied", r.name))

    if supplied:
        hi = max(r.supplied_units for r in supplied)
        lo = min(r.supplied_units for r in supplied)
        top = sorted((r for r in supplied if r.supplied_units == hi), key=lambda r: r.name)
        bottom = sorted((r for r in supplied if r.supplied_units == lo), key=lambda r: r.name)
    else:
        top, bottom = [], []
    summary = RankingSummary(
        total_supplied_units=sum(r.supplied_units for r in supplied),
        distinct_products=len(supplied),
        top=top,
        bottom=bottom,
        top_tied=len(top) > 1,
        bottom_tied=len(bottom) > 1,
    )
    return RankingOut(
        view=rf.view,
        year=rf.year,
        month=rf.month,
        branch_id=rf.branch_id,
        sort=rf.sort,
        search=rf.search or None,
        summary=summary,
        supplied=supplied,
        not_supplied=not_supplied,
    )


def export_csv(db: Session, f: AnalyticsFilters) -> str:
    """Timeseries + product rows, same filters and definitions, as UTF-8 CSV (with BOM for Excel)."""
    ts = timeseries(db, f)
    rows = products(db, f)
    out = io.StringIO()
    out.write("﻿")
    w = csv.writer(out)
    w.writerow(["תקופה", "מבוקש", "סופק", "חוסר", "אחוז אספקה", "הזמנות"])
    for b in ts.buckets:
        w.writerow([b.key, b.requested_units, b.supplied_units, b.shortage_units, _pct(b.fulfillment_rate), b.order_count])
    w.writerow([])
    w.writerow(["מוצר", "קטגוריה", "פעיל", "מבוקש", "סופק", "חוסר", "אחוז אספקה", "הזמנות"])
    for r in rows:
        active = "" if r.active is None else ("כן" if r.active else "לא")
        w.writerow([_csv_safe(r.name), r.category, active, r.requested_units, r.supplied_units, r.shortage_units, _pct(r.fulfillment_rate), r.order_count])
    return out.getvalue()


def _csv_safe(value: str) -> str:
    """Product names are branch-supplied text; neutralise spreadsheet formula injection."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def _pct(rate: float | None) -> str:
    return "" if rate is None else f"{rate * 100:.1f}%"
