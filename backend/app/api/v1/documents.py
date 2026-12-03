"""Delivery confirmation and PDF documents, mounted under /orders/{id}/..."""

from fastapi import APIRouter, Query, Response

from app.api.deps import (
    CurrentPrincipal,
    CustomerPrincipal,
    DbDep,
    SettingsDep,
    StorageDep,
    SupplierPrincipal,
    load_branch,
    visible_branch_ids,
)
from app.core import errors
from app.models import DeliveryReceipt, DocumentKind
from app.schemas.orders import OrderDetailOut
from app.schemas.receipt import DocumentOut, ReceiptOut, ReceiveRequest
from app.services import documents as doc_service
from app.services import orders as order_service
from app.services.receipt import receive_order
from app.services.signatures import decode_signature_payload, validate_signature_png
from sqlalchemy import select

router = APIRouter(prefix="/orders", tags=["delivery & documents"])


@router.post("/{order_id}/receive", response_model=OrderDetailOut, summary="אישור קבלת משלוח")
def receive(
    order_id: int,
    body: ReceiveRequest,
    principal: CustomerPrincipal,
    db: DbDep,
    settings: SettingsDep,
    storage: StorageDep,
) -> OrderDetailOut:
    """READY -> RECEIVED by the owning branch, with receiver name and a drawn signature."""
    raw = decode_signature_payload(body.signature_png, max_bytes=settings.signature_max_bytes)
    png = validate_signature_png(raw, max_bytes=settings.signature_max_bytes)
    order = receive_order(
        db, order_id, actor=principal.user, receiver_name=body.receiver_name, signature_png=png, storage=storage
    )
    return order_service.to_detail(order, load_branch(db, order.branch_id), supplier_view=False)


@router.get("/{order_id}/receipt", response_model=ReceiptOut, summary="פרטי אישור הקבלה")
def get_receipt(order_id: int, principal: CurrentPrincipal, db: DbDep) -> ReceiptOut:
    order = doc_service.load_order_for_documents(db, order_id, branch_ids=visible_branch_ids(principal))
    receipt = db.scalar(select(DeliveryReceipt).where(DeliveryReceipt.order_id == order.id))
    if receipt is None:
        raise errors.not_found("אישור הקבלה", "receipt_not_found")
    return ReceiptOut.model_validate(receipt)


@router.get("/{order_id}/documents", response_model=list[DocumentOut], summary="מסמכים שהופקו")
def list_documents(order_id: int, principal: CurrentPrincipal, db: DbDep) -> list[DocumentOut]:
    order = doc_service.load_order_for_documents(db, order_id, branch_ids=visible_branch_ids(principal))
    docs = doc_service.list_documents(db, order.id)
    if not principal.is_supplier:
        docs = [d for d in docs if d.kind != DocumentKind.WORK_LIST.value]
    return [DocumentOut.model_validate(d) for d in docs]


def _pdf_response(doc, pdf: bytes, order, inline: bool = False) -> Response:
    """`inline` lets the browser display the PDF in a tab (phones and desktops alike);
    the default asks for a download. Either way the file is served, never printed by the browser."""
    filename = doc_service.filename_for(order, DocumentKind(doc.kind), doc.revision)
    disposition = "inline" if inline else "attachment"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "X-Document-Revision": str(doc.revision),
            "X-Document-SHA256": doc.sha256,
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/{order_id}/work-pdf", summary="דף עבודה (PDF) – מטבח בלבד", response_class=Response)
def work_pdf(
    order_id: int, principal: SupplierPrincipal, db: DbDep, storage: StorageDep, inline: bool = Query(default=False)
) -> Response:
    order = doc_service.load_order_for_documents(db, order_id, branch_ids=None)
    doc, pdf = doc_service.get_document(db, order, DocumentKind.WORK_LIST, actor=principal.user, storage=storage)
    return _pdf_response(doc, pdf, order, inline)


@router.get("/{order_id}/delivery-pdf", summary="תעודת משלוח (PDF)", response_class=Response)
def delivery_pdf(
    order_id: int, principal: CurrentPrincipal, db: DbDep, storage: StorageDep, inline: bool = Query(default=False)
) -> Response:
    order = doc_service.load_order_for_documents(db, order_id, branch_ids=visible_branch_ids(principal))
    doc, pdf = doc_service.get_document(db, order, DocumentKind.DELIVERY_NOTE, actor=principal.user, storage=storage)
    return _pdf_response(doc, pdf, order, inline)


@router.get("/{order_id}/receipt-pdf", summary="אישור קבלה חתום (PDF)", response_class=Response)
def receipt_pdf(
    order_id: int, principal: CurrentPrincipal, db: DbDep, storage: StorageDep, inline: bool = Query(default=False)
) -> Response:
    order = doc_service.load_order_for_documents(db, order_id, branch_ids=visible_branch_ids(principal))
    doc, pdf = doc_service.get_document(db, order, DocumentKind.SIGNED_RECEIPT, actor=principal.user, storage=storage)
    return _pdf_response(doc, pdf, order, inline)
