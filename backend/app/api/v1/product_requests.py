from fastapi import APIRouter, status

from app.api.deps import CurrentPrincipal, CustomerPrincipal, DbDep, SupplierPrincipal, visible_branch_ids
from app.models.enums import ProductRequestStatus
from app.schemas.catalog import ProductRequestApprove, ProductRequestCreate, ProductRequestOut
from app.services import catalog

router = APIRouter(prefix="/product-requests", tags=["product-requests"])


@router.get("", response_model=list[ProductRequestOut], summary="הצעות למוצרים חדשים")
def list_requests(
    principal: CurrentPrincipal, db: DbDep, status_filter: ProductRequestStatus | None = None
) -> list[ProductRequestOut]:
    rows = catalog.list_product_requests(
        db, branch_ids=visible_branch_ids(principal), status=status_filter.value if status_filter else None
    )
    return [ProductRequestOut.model_validate(r) for r in rows]


@router.post("", response_model=ProductRequestOut, status_code=status.HTTP_201_CREATED, summary="הצעת מוצר חדש")
def create_request(body: ProductRequestCreate, principal: CustomerPrincipal, db: DbDep) -> ProductRequestOut:
    req = catalog.create_product_request(db, user=principal.user, name=body.name, category=body.category.value)
    return ProductRequestOut.model_validate(req)


@router.get("/{request_id}", response_model=ProductRequestOut)
def get_request(request_id: int, principal: CurrentPrincipal, db: DbDep) -> ProductRequestOut:
    req = catalog.get_product_request(db, request_id, branch_ids=visible_branch_ids(principal))
    return ProductRequestOut.model_validate(req)


@router.post("/{request_id}/approve", response_model=ProductRequestOut, summary="אישור הצעה")
def approve(
    request_id: int, principal: SupplierPrincipal, db: DbDep, body: ProductRequestApprove | None = None
) -> ProductRequestOut:
    product_id = body.product_id if body else None
    req = catalog.approve_product_request(db, request_id, reviewer=principal.user, product_id=product_id)
    return ProductRequestOut.model_validate(req)


@router.post("/{request_id}/reject", response_model=ProductRequestOut, summary="דחיית הצעה")
def reject(request_id: int, principal: SupplierPrincipal, db: DbDep) -> ProductRequestOut:
    req = catalog.reject_product_request(db, request_id, reviewer=principal.user)
    return ProductRequestOut.model_validate(req)
