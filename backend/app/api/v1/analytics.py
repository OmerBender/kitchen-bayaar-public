"""Supplier-only analytics. Every route depends on SupplierPrincipal: 401 / 403 otherwise."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import DbDep, SupplierPrincipal
from app.schemas.analytics import AnalyticsFilters, ProductOption, ProductRow, RankingFilters, RankingOut, SummaryOut, TimeseriesOut
from app.services import analytics

router = APIRouter(prefix="/analytics", tags=["analytics (kitchen only)"])

Filters = Annotated[AnalyticsFilters, Query()]


@router.get("/summary", response_model=SummaryOut, summary="סיכום מספרי לתקופה")
def summary(f: Filters, _: SupplierPrincipal, db: DbDep) -> SummaryOut:
    return analytics.summary(db, f)


@router.get("/timeseries", response_model=TimeseriesOut, summary="ימים בחודש / חודשים בשנה")
def timeseries(f: Filters, _: SupplierPrincipal, db: DbDep) -> TimeseriesOut:
    return analytics.timeseries(db, f)


@router.get("/products", response_model=list[ProductRow], summary="פירוט לפי מוצר")
def products(f: Filters, _: SupplierPrincipal, db: DbDep) -> list[ProductRow]:
    return analytics.products(db, f)


@router.get("/products-ranking", response_model=RankingOut, summary="דירוג מוצרים לפי יחידות שסופקו")
def products_ranking(f: Annotated[RankingFilters, Query()], _: SupplierPrincipal, db: DbDep) -> RankingOut:
    return analytics.products_ranking(db, f)


@router.get("/product-options", response_model=list[ProductOption], summary="מוצרים לסינון, כולל לא פעילים")
def product_options(_: SupplierPrincipal, db: DbDep) -> list[ProductOption]:
    return analytics.product_options(db)


@router.get("/export", summary="ייצוא CSV באותם מסננים", response_class=Response)
def export(f: Filters, _: SupplierPrincipal, db: DbDep, format: str = "csv") -> Response:
    if format != "csv":
        from app.core import errors

        raise errors.unprocessable("unsupported_format", "פורמט הייצוא הנתמך הוא CSV")
    body = analytics.export_csv(db, f)
    period = f"{f.year}-{f.month:02d}" if f.view == "month" and f.month else str(f.year)
    return Response(
        content=body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="analytics-{period}.csv"', "Cache-Control": "private, no-store"},
    )
