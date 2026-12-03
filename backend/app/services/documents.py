"""Generated documents: work list, delivery note, signed receipt.

Each kind is generated from the database (never from client data) the first time it is
requested and stored privately with its SHA-256. Because every input of a document is immutable
by then (items/notes after submission, quantities after finalization, the receipt after signing)
one revision per order and kind is the norm. A new revision is written only when the stored
file is missing or fails its checksum, which is itself recorded as an event.
"""

import base64
import logging
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from jinja2 import Environment, PackageLoader, select_autoescape
from markupsafe import Markup
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core import errors
from app.models import Branch, DeliveryReceipt, Document, DocumentKind, Order, OrderEvent, OrderStatus, User
from app.pdf.renderer import RendererBusy, font_face_css, render_pdf
from app.storage import FileStorage, StorageError, sha256_hex

logger = logging.getLogger(__name__)

IL_TZ = ZoneInfo("Asia/Jerusalem")
CATEGORY_LABELS = {"SANDWICH": "כריך", "SALAD": "סלט", "SIDE": "תוספת", "EVENING": "מנת ערב"}
STATUS_LABELS = {
    "SUBMITTED": "נשלחה",
    "PREPARING": "בהכנה",
    "READY": "מוכנה",
    "RECEIVED": "התקבלה",
    "REJECTED": "נדחתה",
    "DRAFT": "טיוטה",
}
TITLES = {
    DocumentKind.WORK_LIST: ("דף עבודה להכנה", "רשימת מוצרים וכמויות להכנה במטבח", "דף עבודה", "work-list"),
    DocumentKind.DELIVERY_NOTE: ("תעודת משלוח", "כמויות סופיות שאושרו על ידי המטבח", "תעודת משלוח", "delivery-note"),
    DocumentKind.SIGNED_RECEIPT: ("אישור קבלה חתום", "תעודת משלוח עם אישור קבלת הסניף", "אישור קבלה", "signed-receipt"),
}

_env = Environment(loader=PackageLoader("app.pdf", "templates"), autoescape=select_autoescape(["html"]))


def fmt_dt(value: datetime | None) -> str:
    if value is None:
        return "—"
    return value.astimezone(IL_TZ).strftime("%d/%m/%Y %H:%M")


def filename_for(order: Order, kind: DocumentKind, revision: int) -> str:
    slug = TITLES[kind][3]
    return f"order-{order.id}-{slug}-r{revision}.pdf"


# --- availability rules -----------------------------------------------------------------


def ensure_available(order: Order, kind: DocumentKind) -> None:
    status = order.status
    if kind == DocumentKind.WORK_LIST and status == OrderStatus.DRAFT.value:
        raise errors.conflict("document_unavailable", "דף העבודה זמין רק לאחר שליחת ההזמנה")
    if kind == DocumentKind.DELIVERY_NOTE and status not in (OrderStatus.READY.value, OrderStatus.RECEIVED.value):
        raise errors.conflict("document_unavailable", "תעודת המשלוח זמינה רק לאחר האישור הסופי של המטבח")
    if kind == DocumentKind.SIGNED_RECEIPT and status != OrderStatus.RECEIVED.value:
        raise errors.conflict("document_unavailable", "אישור הקבלה זמין רק לאחר אישור קבלת המשלוח בסניף")


# --- rendering --------------------------------------------------------------------------


def _items_context(order: Order) -> list[dict]:
    rows = []
    for it in order.items:
        supplied = it.supplied_quantity
        rows.append(
            {
                "name": it.product_name_snapshot,
                "category_label": CATEGORY_LABELS.get(it.category_snapshot, it.category_snapshot),
                "is_proposal": it.product_request_id is not None,
                "requested": it.requested_quantity,
                "supplied": supplied,
                "diff": (supplied - it.requested_quantity) if supplied is not None else 0,
                "reason": it.change_reason,
            }
        )
    return rows


def build_html(
    order: Order,
    branch: Branch,
    kind: DocumentKind,
    *,
    revision: int,
    receipt: DeliveryReceipt | None = None,
    signature_png: bytes | None = None,
) -> str:
    title, subtitle, footer_label, _ = TITLES[kind]
    items = _items_context(order)
    ctx = {
        # Static, trusted CSS built from bundled font files; everything else stays autoescaped.
        "font_css": Markup(font_face_css()),
        "title": title,
        "subtitle": subtitle,
        "footer_label": footer_label,
        "revision": revision,
        "generated_at": fmt_dt(datetime.now(UTC)),
        "order": order,
        "branch": branch,
        "items": items,
        "status_label": STATUS_LABELS.get(order.status, order.status),
        "submitted_at": fmt_dt(order.submitted_at),
        "finalized_at": fmt_dt(order.finalized_at),
        "received_at": fmt_dt(order.received_at),
        "total_requested": sum(i["requested"] for i in items),
        "total_supplied": sum((i["supplied"] or 0) for i in items),
        "shortage_count": sum(1 for i in items if i["diff"] < 0),
        "receipt": receipt,
        "signature_b64": base64.b64encode(signature_png).decode() if signature_png else "",
    }
    template = {
        DocumentKind.WORK_LIST: "work_list.html",
        DocumentKind.DELIVERY_NOTE: "delivery_note.html",
        DocumentKind.SIGNED_RECEIPT: "signed_receipt.html",
    }[kind]
    return _env.get_template(template).render(**ctx)


# --- get or create -----------------------------------------------------------------------


def _latest(db: Session, order_id: int, kind: DocumentKind) -> Document | None:
    return db.scalar(
        select(Document)
        .where(Document.order_id == order_id, Document.kind == kind.value)
        .order_by(Document.revision.desc())
        .limit(1)
    )


def get_document(
    db: Session, order: Order, kind: DocumentKind, *, actor: User, storage: FileStorage
) -> tuple[Document, bytes]:
    """Return (metadata, pdf bytes), generating and storing the document on first request."""
    ensure_available(order, kind)

    latest = _latest(db, order.id, kind)
    if latest is not None:
        try:
            data = storage.get(latest.storage_key)
            if sha256_hex(data) == latest.sha256:
                return latest, data
            reason = "checksum_mismatch"
        except StorageError:
            reason = "file_missing"
        logger.error("document %s r%s of order %s unusable: %s", kind, latest.revision, order.id, reason)
        # Recorded in its own transaction so the audit trail survives even if regeneration fails.
        db.add(
            OrderEvent(
                order_id=order.id,
                actor_id=actor.id,
                event_type="DOCUMENT_INTEGRITY_FAILURE",
                payload={"kind": kind.value, "revision": latest.revision, "reason": reason},
            )
        )
        db.commit()
        next_revision = latest.revision + 1
    else:
        next_revision = 1

    branch = db.get(Branch, order.branch_id)
    receipt = signature = None
    if kind == DocumentKind.SIGNED_RECEIPT:
        receipt = db.scalar(select(DeliveryReceipt).where(DeliveryReceipt.order_id == order.id))
        if receipt is None:
            raise errors.conflict("document_unavailable", "לא נמצא אישור קבלה להזמנה")
        try:
            signature = storage.get(receipt.signature_storage_key)
        except StorageError:
            logger.error("signature file missing for order %s", order.id)
            raise errors.ApiError(500, "signature_integrity_failure", "אירעה שגיאה באימות החתימה השמורה") from None
        if sha256_hex(signature) != receipt.signature_sha256:
            logger.error("signature checksum mismatch for order %s", order.id)
            raise errors.ApiError(500, "signature_integrity_failure", "אירעה שגיאה באימות החתימה השמורה")

    html = build_html(order, branch, kind, revision=next_revision, receipt=receipt, signature_png=signature)
    try:
        pdf = render_pdf(html)
    except RendererBusy:
        raise errors.ApiError(503, "renderer_busy", "מערכת המסמכים עמוסה כרגע, יש לנסות שוב בעוד רגע") from None
    key, digest = storage.put("documents", filename_for(order, kind, next_revision), pdf)
    doc = Document(
        order_id=order.id,
        kind=kind.value,
        revision=next_revision,
        storage_key=key,
        sha256=digest,
        generated_by=actor.id,
    )
    db.add(doc)
    db.add(
        OrderEvent(
            order_id=order.id,
            actor_id=actor.id,
            event_type="DOCUMENT_GENERATED",
            payload={"kind": kind.value, "revision": next_revision, "sha256": digest},
        )
    )
    try:
        db.commit()
    except IntegrityError:
        # Two first requests raced on UNIQUE(order_id, kind, revision): keep the winner's file.
        db.rollback()
        storage.delete(key)
        winner = _latest(db, order.id, kind)
        if winner is None:
            raise
        return winner, storage.get(winner.storage_key)
    except Exception:
        db.rollback()
        storage.delete(key)
        raise
    db.refresh(doc)
    return doc, pdf


def list_documents(db: Session, order_id: int) -> list[Document]:
    return list(
        db.scalars(
            select(Document).where(Document.order_id == order_id).order_by(Document.kind, Document.revision)
        )
    )


def load_order_for_documents(db: Session, order_id: int, *, branch_ids: list[int] | None) -> Order:
    stmt = select(Order).options(selectinload(Order.items)).where(Order.id == order_id)
    if branch_ids is not None:
        stmt = stmt.where(Order.branch_id.in_(branch_ids))
    order = db.scalar(stmt)
    if order is None:
        raise errors.not_found("ההזמנה", "order_not_found")
    return order
