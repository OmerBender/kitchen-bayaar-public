"""Phase 5: delivery confirmation (READY -> RECEIVED) and the three Hebrew PDF documents."""

import io
import threading

import pytest
from pypdf import PdfReader
from sqlalchemy import func, select

from app.models import DeliveryReceipt, Document, Order, OrderEvent, OrderItem
from tests.signature_helpers import blank_signature, data_url, drawn_signature

API = "/api/v1/orders"


# ----- fixtures -------------------------------------------------------------------------------


@pytest.fixture
def catalog(as_kitchen):
    return {
        k: as_kitchen.post("/api/v1/products", json={"name": n, "category": c}).json()
        for k, n, c in [("tuna", "כריך טונה", "SANDWICH"), ("salad", "סלט ירקות", "SALAD")]
    }


@pytest.fixture
def ready(as_rosh, as_kitchen, catalog):
    """A Rosh HaAyin order finalized with one shortage (tuna 10 -> 7) and kitchen notes."""
    order = as_rosh.post(
        API,
        json={
            "items": [
                {"product_id": catalog["tuna"]["id"], "quantity": 10},
                {"product_id": catalog["salad"]["id"], "quantity": 4},
                {"new_product": {"name": "כריך סביח"}, "quantity": 2},
            ],
            "notes": "בלי בצל בבקשה, לשעה 11:00",
        },
    ).json()
    as_kitchen.post(f"{API}/{order['id']}/start")
    cur = as_kitchen.get(f"{API}/{order['id']}").json()
    tuna = next(i for i in cur["items"] if i["product_name_snapshot"] == "כריך טונה")
    as_kitchen.patch(
        f"{API}/{order['id']}/items",
        json={
            "items": [{"item_id": tuna["id"], "supplied_quantity": 7, "change_reason": "חסר לחם"}],
            "expected_version": cur["version"],
            "kitchen_notes": "נשלח עם השליח של 10:30",
        },
    )
    r = as_kitchen.post(f"{API}/{order['id']}/finalize")
    assert r.status_code == 200 and r.json()["status"] == "READY"
    return r.json()


def receive(who, order_id, name="דנה כהן", png=None):
    return who.post(f"{API}/{order_id}/receive", json={"receiver_name": name, "signature_png": data_url(png or drawn_signature())})


def pdf_text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def contains_hebrew(text: str, phrase: str) -> bool:
    """PDF text extraction returns visual runs: Hebrew may come back with reversed word order,
    reversed characters, or doubled spaces. Accept any of those renderings of the phrase."""
    norm = " ".join(text.split())
    words = phrase.split()
    candidates = {
        " ".join(words),
        " ".join(reversed(words)),
        phrase[::-1],
        " ".join(w[::-1] for w in words),
    }
    return any(c in norm for c in candidates)


# ===== delivery confirmation ===================================================================


def test_branch_confirms_delivery(as_rosh, ready, accounts, session, app):
    r = receive(as_rosh, ready["id"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "RECEIVED" and body["received_at"]
    assert body["finalized_at"] == ready["finalized_at"]  # unchanged
    assert body["version"] == ready["version"] + 1
    # final quantities untouched
    assert {i["product_name_snapshot"]: i["supplied_quantity"] for i in body["items"]} == {"כריך טונה": 7, "סלט ירקות": 4, "כריך סביח": 2}
    assert body["events"][-1]["event_type"] == "ORDER_RECEIVED"
    assert body["events"][-1]["payload"]["receiver_name"] == "דנה כהן"

    receipt = session.scalar(select(DeliveryReceipt).where(DeliveryReceipt.order_id == ready["id"]))
    assert receipt.receiver_name == "דנה כהן"
    assert receipt.recorded_by == accounts["rosh"][0].id
    assert len(receipt.signature_sha256) == 64
    assert receipt.signature_storage_key.startswith("signatures/")
    storage = app.state.storage
    assert storage.exists(receipt.signature_storage_key)
    from app.storage import sha256_hex

    assert sha256_hex(storage.get(receipt.signature_storage_key)) == receipt.signature_sha256
    # stored privately, under a random key, not world-readable
    import os

    path = storage._path(receipt.signature_storage_key)
    assert oct(os.stat(path).st_mode & 0o777) == "0o600"


def test_receipt_endpoint(as_rosh, as_kitchen, as_ramat, ready):
    assert as_rosh.get(f"{API}/{ready['id']}/receipt").status_code == 404
    receive(as_rosh, ready["id"])
    r = as_rosh.get(f"{API}/{ready['id']}/receipt")
    assert r.status_code == 200 and r.json()["receiver_name"] == "דנה כהן"
    assert "signature_storage_key" not in r.text and "signatures/" not in r.text  # path never exposed
    assert as_kitchen.get(f"{API}/{ready['id']}/receipt").status_code == 200
    assert as_ramat.get(f"{API}/{ready['id']}/receipt").status_code == 404


def test_duplicate_confirmation_rejected(as_rosh, ready, session):
    assert receive(as_rosh, ready["id"]).status_code == 200
    r = receive(as_rosh, ready["id"], name="מישהו אחר")
    assert r.status_code == 409 and r.json()["code"] == "already_received"
    assert session.scalar(select(func.count()).select_from(DeliveryReceipt)) == 1
    receipt = session.scalar(select(DeliveryReceipt))
    assert receipt.receiver_name == "דנה כהן"


def test_concurrent_confirmations_single_receipt(app, engine, accounts, ready):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from app.db.session import get_db
    from tests.conftest import ROSH_PW, LoggedIn, login

    def fresh():
        with Session(engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[get_db] = fresh
    c = TestClient(app, base_url="http://localhost")
    who = LoggedIn(c, login(c, "branch", "rosh", ROSH_PW).json())
    barrier, results = threading.Barrier(2), []

    def go():
        barrier.wait()
        results.append(receive(who, ready["id"]).status_code)

    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join(20) for t in ts]
    assert sorted(results) == [200, 409]
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(DeliveryReceipt).where(DeliveryReceipt.order_id == ready["id"])) == 1
        # the loser's signature file was removed
        import os

        sig_dir = os.path.join(app.state.storage.root, "signatures")
        assert len(os.listdir(sig_dir)) == 1


def test_failed_confirmation_leaves_no_file(as_rosh, as_kitchen, catalog, app):
    order = as_rosh.post(API, json={"items": [{"product_id": catalog["tuna"]["id"], "quantity": 1}]}).json()
    r = receive(as_rosh, order["id"])  # still SUBMITTED
    assert r.status_code == 409 and r.json()["code"] == "invalid_status"
    import os

    assert not os.path.exists(os.path.join(app.state.storage.root, "signatures")) or os.listdir(os.path.join(app.state.storage.root, "signatures")) == []


def test_only_ready_orders_can_be_received(as_rosh, as_kitchen, catalog):
    order = as_rosh.post(API, json={"items": [{"product_id": catalog["tuna"]["id"], "quantity": 1}]}).json()
    assert receive(as_rosh, order["id"]).status_code == 409
    as_kitchen.post(f"{API}/{order['id']}/start")
    assert receive(as_rosh, order["id"]).status_code == 409
    as_kitchen.post(f"{API}/{order['id']}/reject", json={"reason": "x"})
    assert receive(as_rosh, order["id"]).status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"receiver_name": "", "signature_png": "x" * 20},
        {"receiver_name": "א", "signature_png": "x" * 20},
        {"signature_png": "x" * 20},
        {"receiver_name": "דנה כהן"},
    ],
)
def test_receive_validation(as_rosh, ready, body):
    r = as_rosh.post(f"{API}/{ready['id']}/receive", json=body)
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_blank_signature_rejected_and_order_unchanged(as_rosh, ready, session):
    r = receive(as_rosh, ready["id"], png=blank_signature())
    assert r.status_code == 422 and r.json()["code"] == "invalid_signature"
    assert session.get(Order, ready["id"]).status == "READY"
    assert session.scalar(select(func.count()).select_from(DeliveryReceipt)) == 0


def test_other_branch_and_kitchen_cannot_confirm(as_ramat, as_kitchen, ready, session):
    r = receive(as_ramat, ready["id"])
    assert r.status_code == 404 and r.json()["code"] == "order_not_found"
    assert as_kitchen.post(f"{API}/{ready['id']}/receive", json={"receiver_name": "מטבח", "signature_png": data_url(drawn_signature())}).status_code == 403
    assert session.get(Order, ready["id"]).status == "READY"


def test_receipt_is_immutable_in_db(as_rosh, ready, session):
    receive(as_rosh, ready["id"])
    receipt = session.scalar(select(DeliveryReceipt))
    from sqlalchemy.exc import DBAPIError

    # the order itself is frozen by the trigger; the receipt row is only ever inserted
    order = session.get(Order, ready["id"])
    with pytest.raises(DBAPIError):
        order.received_at = order.finalized_at
        session.flush()
    session.rollback()
    with pytest.raises(DBAPIError):
        session.get(OrderItem, ready["items"][0]["id"]).supplied_quantity = 99
        session.flush()
    session.rollback()
    assert session.get(DeliveryReceipt, receipt.id).receiver_name == "דנה כהן"


def test_receipt_adds_no_analytics_contribution(as_rosh, ready, session):
    before = session.execute(
        select(Order.finalized_at, func.sum(OrderItem.supplied_quantity), func.sum(OrderItem.requested_quantity))
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(Order.id == ready["id"])
        .group_by(Order.id)
    ).one()
    receive(as_rosh, ready["id"])
    session.expire_all()
    after = session.execute(
        select(Order.finalized_at, func.sum(OrderItem.supplied_quantity), func.sum(OrderItem.requested_quantity))
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(Order.id == ready["id"])
        .group_by(Order.id)
    ).one()
    assert tuple(before) == tuple(after)
    # exactly one finalized order, counted once, status moved to RECEIVED
    assert session.scalar(select(func.count()).select_from(Order).where(Order.finalized_at.is_not(None))) == 1
    assert session.get(Order, ready["id"]).status == "RECEIVED"


# ===== PDF documents =================================================================================


def test_work_pdf_kitchen_only_with_hebrew_content(as_kitchen, as_rosh, ready, session):
    r = as_kitchen.get(f"{API}/{ready['id']}/work-pdf")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("attachment; filename=")
    assert f"order-{ready['id']}-work-list-r1.pdf" in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "private, no-store"
    assert r.content.startswith(b"%PDF")
    text = pdf_text(r.content)
    for word in ("דף עבודה", "ראש העין", "כריך טונה", "סלט ירקות", "כריך סביח", "בלי בצל", "מסמך הכנה"):
        assert contains_hebrew(text, word), f"{word!r} missing from work list"
    assert "10" in text and "4" in text and "16" in text  # requested quantities and total
    assert not contains_hebrew(text, "חסר לחם")  # supplied data is NOT on the work list

    assert as_rosh.get(f"{API}/{ready['id']}/work-pdf").status_code == 403


def test_work_pdf_available_from_submission(as_kitchen, as_rosh, catalog):
    order = as_rosh.post(API, json={"items": [{"product_id": catalog["tuna"]["id"], "quantity": 3}]}).json()
    assert as_kitchen.get(f"{API}/{order['id']}/work-pdf").status_code == 200


def test_delivery_pdf_only_after_finalization(as_kitchen, as_rosh, catalog):
    order = as_rosh.post(API, json={"items": [{"product_id": catalog["tuna"]["id"], "quantity": 3}]}).json()
    for who in (as_kitchen, as_rosh):
        r = who.get(f"{API}/{order['id']}/delivery-pdf")
        assert r.status_code == 409 and r.json()["code"] == "document_unavailable"
    as_kitchen.post(f"{API}/{order['id']}/start")
    assert as_kitchen.get(f"{API}/{order['id']}/delivery-pdf").status_code == 409


def test_delivery_pdf_content_and_access(as_kitchen, as_rosh, as_ramat, ready):
    r = as_rosh.get(f"{API}/{ready['id']}/delivery-pdf")
    assert r.status_code == 200
    text = pdf_text(r.content)
    for word in ("תעודת משלוח", "ראש העין", "כריך טונה", "חוסר", "חסר לחם", "נשלח עם השליח", "בלי בצל"):
        assert contains_hebrew(text, word), f"{word!r} missing from delivery note"
    assert "7" in text and "10" in text and "16" in text and "13" in text  # supplied, requested, totals
    assert as_kitchen.get(f"{API}/{ready['id']}/delivery-pdf").status_code == 200
    assert as_ramat.get(f"{API}/{ready['id']}/delivery-pdf").status_code == 404


def test_receipt_pdf_only_after_receipt_and_contains_signature(as_kitchen, as_rosh, as_ramat, ready):
    r = as_rosh.get(f"{API}/{ready['id']}/receipt-pdf")
    assert r.status_code == 409 and r.json()["code"] == "document_unavailable"
    receive(as_rosh, ready["id"], name="יוסי לוי")
    r = as_rosh.get(f"{API}/{ready['id']}/receipt-pdf")
    assert r.status_code == 200
    text = pdf_text(r.content)
    for word in ("אישור קבלה", "יוסי לוי", "כריך טונה", "חתימת"):
        assert contains_hebrew(text, word), f"{word!r} missing from signed receipt"
    reader = PdfReader(io.BytesIO(r.content))
    assert any(reader.pages[0].images), "signature image not embedded"
    assert as_kitchen.get(f"{API}/{ready['id']}/receipt-pdf").status_code == 200
    assert as_ramat.get(f"{API}/{ready['id']}/receipt-pdf").status_code == 404


def test_documents_are_generated_once_and_immutable(as_kitchen, as_rosh, ready, session, app):
    a = as_rosh.get(f"{API}/{ready['id']}/delivery-pdf")
    b = as_kitchen.get(f"{API}/{ready['id']}/delivery-pdf")
    assert a.content == b.content
    assert a.headers["x-document-revision"] == b.headers["x-document-revision"] == "1"
    assert a.headers["x-document-sha256"] == b.headers["x-document-sha256"]
    docs = session.scalars(select(Document).where(Document.order_id == ready["id"])).all()
    assert [(d.kind, d.revision) for d in docs] == [("DELIVERY_NOTE", 1)]
    from app.storage import sha256_hex

    assert sha256_hex(a.content) == docs[0].sha256
    # audit event
    ev = session.scalars(select(OrderEvent).where(OrderEvent.order_id == ready["id"], OrderEvent.event_type == "DOCUMENT_GENERATED")).all()
    assert len(ev) == 1 and ev[0].payload["kind"] == "DELIVERY_NOTE"


def test_tampered_stored_document_gets_new_revision_and_integrity_event(as_kitchen, ready, session, app):
    first = as_kitchen.get(f"{API}/{ready['id']}/delivery-pdf")
    doc = session.scalar(select(Document).where(Document.order_id == ready["id"]))
    path = app.state.storage._path(doc.storage_key)
    path.write_bytes(b"%PDF-1.4 tampered")
    second = as_kitchen.get(f"{API}/{ready['id']}/delivery-pdf")
    assert second.status_code == 200 and second.headers["x-document-revision"] == "2"
    assert second.content.startswith(b"%PDF") and len(second.content) > 1000
    kinds = [e.event_type for e in session.scalars(select(OrderEvent).where(OrderEvent.order_id == ready["id"])).all()]
    assert "DOCUMENT_INTEGRITY_FAILURE" in kinds
    # the first revision row is kept (never overwritten)
    assert [d.revision for d in session.scalars(select(Document).where(Document.order_id == ready["id"]).order_by(Document.revision))] == [1, 2]
    assert first.content != second.content


def test_documents_listing_scoped(as_kitchen, as_rosh, as_ramat, ready):
    as_kitchen.get(f"{API}/{ready['id']}/work-pdf")
    as_rosh.get(f"{API}/{ready['id']}/delivery-pdf")
    kitchen_view = as_kitchen.get(f"{API}/{ready['id']}/documents").json()
    assert sorted(d["kind"] for d in kitchen_view) == ["DELIVERY_NOTE", "WORK_LIST"]
    branch_view = as_rosh.get(f"{API}/{ready['id']}/documents").json()
    assert [d["kind"] for d in branch_view] == ["DELIVERY_NOTE"]  # work list is kitchen-internal
    assert "storage_key" not in as_kitchen.get(f"{API}/{ready['id']}/documents").text
    assert as_ramat.get(f"{API}/{ready['id']}/documents").status_code == 404


def test_documents_require_login(app, ready):
    from fastapi.testclient import TestClient

    anonymous = TestClient(app, base_url="http://localhost")
    for path in ("work-pdf", "delivery-pdf", "receipt-pdf", "documents", "receipt"):
        assert anonymous.get(f"{API}/{ready['id']}/{path}").status_code == 401
    assert anonymous.post(f"{API}/{ready['id']}/receive", json={"receiver_name": "x y", "signature_png": "x" * 20}).status_code == 401


def test_pdf_embeds_bundled_hebrew_font(as_kitchen, ready):
    """The document must carry Heebo, never a host fallback font (the autoescape regression)."""
    r = as_kitchen.get(f"{API}/{ready['id']}/work-pdf")
    reader = PdfReader(io.BytesIO(r.content))
    fonts = set()
    for page in reader.pages:
        for f in (page.get("/Resources") or {}).get("/Font", {}).values():
            fonts.add(str(f.get_object().get("/BaseFont")))
    assert any("Heebo" in f for f in fonts), fonts
    assert not any("Liberation" in f or "DejaVu" in f for f in fonts), fonts


def test_unauthorised_receive_writes_nothing_to_disk(as_ramat, ready, app):
    import os

    receive(as_ramat, ready["id"])  # other branch -> 404
    sig_dir = os.path.join(app.state.storage.root, "signatures")
    assert not os.path.exists(sig_dir) or os.listdir(sig_dir) == []


def test_decompression_bomb_rejected_before_decoding():
    import zlib, struct

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    # a tiny file declaring 13000 x 13000 pixels
    ihdr = struct.pack(">IIBBBBB", 13000, 13000, 8, 6, 0, 0, 0)
    bomb = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"\x00" * 100)) + chunk(b"IEND", b"")
    from app.core.errors import ApiError
    from app.services.signatures import validate_signature_png

    with pytest.raises(ApiError) as exc:
        validate_signature_png(bomb, max_bytes=512 * 1024)
    assert "מידות" in exc.value.message


def test_storage_rejects_bad_keys(app):
    from app.storage import StorageError

    storage = app.state.storage
    for bad in ("../etc/passwd", "documents/../../x.pdf", "documents/abc/x.pdf", "signatures/" + "0" * 32 + "/x.exe"):
        with pytest.raises(StorageError):
            storage.get(bad)


def test_pdf_disposition_download_by_default_inline_on_request(as_rosh, ready):
    r = as_rosh.get(f"{API}/{ready['id']}/delivery-pdf")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.headers["content-disposition"].startswith("attachment;")
    assert r.headers["x-frame-options"] == "SAMEORIGIN"  # the app embeds its own PDFs
    r2 = as_rosh.get(f"{API}/{ready['id']}/delivery-pdf", params={"inline": 1})
    assert r2.status_code == 200
    assert r2.headers["content-disposition"].startswith("inline;")
    assert r2.content[:5] == b"%PDF-"
    assert r2.headers["cache-control"] == "private, no-store"
