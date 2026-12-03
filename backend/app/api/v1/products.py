from typing import Literal

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentPrincipal, DbDep, SupplierPrincipal
from app.models.enums import ProductCategory
from app.schemas.catalog import ProductCreate, ProductOut, ProductUpdate
from app.services import catalog

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=list[ProductOut], summary="קטלוג המוצרים")
def list_products(
    principal: CurrentPrincipal,
    db: DbDep,
    category: ProductCategory | None = None,
    search: str | None = Query(default=None, max_length=100),
    active: Literal["true", "false", "all"] = "true",
) -> list[ProductOut]:
    """Customers always receive active products only; the supplier may see inactive ones too."""
    if principal.is_supplier:
        active_filter = {"true": True, "false": False, "all": None}[active]
    else:
        active_filter = True
    products = catalog.list_products(
        db, category=category.value if category else None, search=search, active=active_filter
    )
    return [ProductOut.model_validate(p) for p in products]


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED, summary="הוספת מוצר")
def create_product(body: ProductCreate, _: SupplierPrincipal, db: DbDep) -> ProductOut:
    return ProductOut.model_validate(catalog.create_product(db, body))


@router.patch("/{product_id}", response_model=ProductOut, summary="עדכון מוצר")
def update_product(product_id: int, body: ProductUpdate, _: SupplierPrincipal, db: DbDep) -> ProductOut:
    return ProductOut.model_validate(catalog.update_product(db, product_id, body))
