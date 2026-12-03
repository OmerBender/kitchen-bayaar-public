"""Database-level integrity: constraints must hold even if application code has a bug."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import (
    DeliveryReceipt,
    Document,
    Order,
    OrderEvent,
    OrderItem,
    Product,
    ProductRequest,
    User,
)
from tests.helpers import (
    make_branch,
    make_item,
    make_product,
    make_submitted_order,
    make_user,
    now,
    violates,
)

SHA = "a" * 64


@pytest.fixture
def world(session):
    """Two branches with a customer each, one supplier, one product - committed."""
    rosh = make_branch(session, "ROSH_HAAYIN", "ראש העין")
    ramat = make_branch(session, "RAMAT_HASHARON", "רמת השרון")
    data = {
        "rosh": rosh,
        "ramat": ramat,
        "rosh_user": make_user(session, "rosh", "CUSTOMER", rosh),
        "ramat_user": make_user(session, "ramat", "CUSTOMER", ramat),
        "kitchen": make_user(session, "kitchen", "SUPPLIER"),
        "product": make_product(session),
    }
    session.commit()
    return data


# --- users -----------------------------------------------------------------


def test_customer_requires_branch(session):
    with violates(session, "ck_users_role_branch_consistent"):
        session.add(User(username="x", password_hash="h", role="CUSTOMER", branch_id=None))


def test_supplier_must_not_have_branch(session, world):
    with violates(session, "ck_users_role_branch_consistent"):
        session.add(User(username="y", password_hash="h", role="SUPPLIER", branch_id=world["rosh"].id))


def test_unknown_role_rejected(session):
    with violates(session, "ck_users_role_valid", "ck_users_role_branch_consistent"):
        session.add(User(username="z", password_hash="h", role="ADMIN", branch_id=None))


def test_username_is_unique(session, world):
    with violates(session, "uq_users_username"):
        session.add(User(username="kitchen", password_hash="h", role="SUPPLIER"))


def test_blank_username_rejected(session):
    with violates(session, "ck_users_username_not_blank"):
        session.add(User(username="   ", password_hash="h", role="SUPPLIER"))


# --- catalog ---------------------------------------------------------------


def test_product_category_must_be_known(session):
    with violates(session, "ck_products_category_valid"):
        session.add(Product(name="שתייה", category="DRINK"))


def test_product_request_link_requires_approval(session, world):
    with violates(session, "ck_product_requests_resolved_product_requires_approval"):
        session.add(
            ProductRequest(
                branch_id=world["rosh"].id,
                requested_by=world["rosh_user"].id,
                name="בייגל",
                category="SANDWICH",
                status="PENDING",
                resolved_product_id=world["product"].id,
            )
        )


def test_reviewed_request_needs_reviewer(session, world):
    with violates(session, "ck_product_requests_review_recorded"):
        session.add(
            ProductRequest(
                branch_id=world["rosh"].id,
                requested_by=world["rosh_user"].id,
                name="בייגל",
                category="SANDWICH",
                status="REJECTED",
            )
        )


# --- orders ----------------------------------------------------------------


def test_order_must_have_valid_status(session, world):
    with violates(session, "ck_orders_status_valid"):
        make_submitted_order(session, world["rosh"], world["rosh_user"], status="SHIPPED")


def test_submitted_order_needs_submission_time(session, world):
    with violates(session, "ck_orders_submitted_at_required"):
        make_submitted_order(session, world["rosh"], world["rosh_user"], submitted_at=None)


def test_order_requires_branch(session, world):
    with pytest.raises(IntegrityError, match="branch_id"):
        make_submitted_order(session, world["rosh"], world["rosh_user"], branch_id=None)
    session.rollback()


def test_rejected_order_needs_reason(session, world):
    with violates(session, "ck_orders_rejection_reason_required"):
        make_submitted_order(session, world["rosh"], world["rosh_user"], status="REJECTED")
    with violates(session, "ck_orders_rejection_reason_required"):
        make_submitted_order(
            session, world["rosh"], world["rosh_user"], status="REJECTED", rejection_reason="  "
        )


def test_preparing_order_needs_start_time(session, world):
    with violates(session, "ck_orders_preparation_started_at_required"):
        make_submitted_order(session, world["rosh"], world["rosh_user"], status="PREPARING")


def test_ready_order_needs_finalization_record(session, world):
    with violates(session, "ck_orders_finalization_recorded"):
        make_submitted_order(
            session,
            world["rosh"],
            world["rosh_user"],
            status="READY",
            preparation_started_at=now(),
            finalized_at=now(),
            finalized_by=None,
        )


def test_received_order_needs_receipt_time(session, world):
    with violates(session, "ck_orders_received_at_required"):
        make_submitted_order(
            session,
            world["rosh"],
            world["rosh_user"],
            status="RECEIVED",
            preparation_started_at=now(),
            finalized_at=now(),
            finalized_by=world["kitchen"].id,
        )


def test_version_must_be_positive(session, world):
    with violates(session, "ck_orders_version_positive"):
        make_submitted_order(session, world["rosh"], world["rosh_user"], version=0)


# --- order items -----------------------------------------------------------


@pytest.fixture
def order(session, world):
    order = make_submitted_order(session, world["rosh"], world["rosh_user"])
    session.commit()
    return order


def _item(order, **overrides):
    fields = dict(
        order_id=order.id,
        product_name_snapshot="כריך",
        category_snapshot="SANDWICH",
        requested_quantity=3,
        sort_order=0,
    )
    fields.update(overrides)
    return OrderItem(**fields)


def test_item_needs_exactly_one_product_reference(session, world, order):
    with violates(session, "ck_order_items_exactly_one_product_reference"):
        session.add(_item(order))  # neither
    with violates(session, "ck_order_items_exactly_one_product_reference"):
        request = ProductRequest(
            branch_id=world["rosh"].id,
            requested_by=world["rosh_user"].id,
            name="חדש",
            category="SALAD",
        )
        session.add(request)
        session.flush()
        session.add(_item(order, product_id=world["product"].id, product_request_id=request.id))  # both


def test_item_for_unapproved_proposal_is_allowed(session, world, order):
    request = ProductRequest(
        branch_id=world["rosh"].id, requested_by=world["rosh_user"].id, name="חדש", category="SALAD"
    )
    session.add(request)
    session.flush()
    session.add(_item(order, product_request_id=request.id, category_snapshot="SALAD"))
    session.flush()


def test_requested_quantity_must_be_positive(session, world, order):
    with violates(session, "ck_order_items_requested_quantity_positive"):
        session.add(_item(order, product_id=world["product"].id, requested_quantity=0))


def test_supplied_quantity_zero_allowed_negative_rejected(session, world, order):
    session.add(_item(order, product_id=world["product"].id, supplied_quantity=0))
    session.flush()
    with violates(session, "ck_order_items_supplied_quantity_nonnegative"):
        session.add(_item(order, product_id=world["product"].id, sort_order=1, supplied_quantity=-1))


def test_item_sort_order_unique_per_order(session, world, order):
    make_item(session, order, world["product"], sort_order=0)
    session.commit()
    with violates(session, "uq_order_items_order_id_sort_order"):
        make_item(session, order, world["product"], sort_order=0)


def test_history_survives_product_rename_and_deactivation(session, world, order):
    item = make_item(session, order, world["product"], quantity=7)
    session.commit()
    original_name = item.product_name_snapshot

    world["product"].name = "שם חדש"
    world["product"].active = False
    session.commit()

    reloaded = session.scalar(select(OrderItem).where(OrderItem.id == item.id))
    assert reloaded.product_name_snapshot == original_name
    assert reloaded.requested_quantity == 7


# --- referential integrity (no physical deletion of history) ----------------


def test_cannot_delete_branch_with_orders(session, world, order):
    # The branch is referenced by both its user and its order; either FK must block the delete.
    with violates(session, "fk_orders_branch_id_branches", "fk_users_branch_id_branches"):
        session.delete(world["rosh"])


def test_cannot_delete_product_used_by_an_order(session, world, order):
    make_item(session, order, world["product"])
    session.commit()
    with violates(session, "fk_order_items_product_id_products"):
        session.delete(world["product"])


def test_cannot_delete_order_with_items(session, world, order):
    make_item(session, order, world["product"])
    session.commit()
    with violates(session, "fk_order_items_order_id_orders"):
        session.execute(Order.__table__.delete().where(Order.id == order.id))


# --- events, receipts, documents -------------------------------------------


def test_event_status_values_validated(session, world, order):
    with violates(session, "ck_order_events_new_status_valid"):
        session.add(
            OrderEvent(order_id=order.id, actor_id=world["kitchen"].id, event_type="X", new_status="NOPE")
        )


def test_event_payload_defaults_to_empty_json(session, world, order):
    event = OrderEvent(order_id=order.id, actor_id=world["kitchen"].id, event_type="STARTED")
    session.add(event)
    session.commit()
    session.refresh(event)
    assert event.payload == {}


def test_only_one_receipt_per_order(session, world, order):
    def receipt(**kw):
        return DeliveryReceipt(
            order_id=order.id,
            receiver_name="דנה כהן",
            signature_storage_key="sig/abc.png",
            signed_at=now(),
            recorded_by=world["rosh_user"].id,
            signature_sha256=SHA,
            **kw,
        )

    session.add(receipt())
    session.commit()
    with violates(session, "uq_delivery_receipts_order_id"):
        session.add(receipt())


def test_receipt_requires_receiver_name_and_valid_checksum(session, world, order):
    base = dict(
        order_id=order.id,
        signature_storage_key="sig/abc.png",
        signed_at=now(),
        recorded_by=world["rosh_user"].id,
    )
    with violates(session, "ck_delivery_receipts_receiver_name_not_blank"):
        session.add(DeliveryReceipt(receiver_name=" ", signature_sha256=SHA, **base))
    with violates(session, "ck_delivery_receipts_signature_sha256_length"):
        session.add(DeliveryReceipt(receiver_name="דנה", signature_sha256="short", **base))


def test_document_revisions_are_unique_per_order_and_kind(session, world, order):
    def doc(kind="WORK_LIST", revision=1):
        return Document(
            order_id=order.id,
            kind=kind,
            revision=revision,
            storage_key=f"docs/{kind}-{revision}.pdf",
            sha256=SHA,
            generated_by=world["kitchen"].id,
        )

    session.add_all([doc(), doc(revision=2), doc(kind="DELIVERY_NOTE")])
    session.commit()
    with violates(session, "uq_documents_order_id_kind_revision"):
        session.add(doc())


def test_document_kind_and_revision_validated(session, world, order):
    base = dict(order_id=order.id, storage_key="k", sha256=SHA, generated_by=world["kitchen"].id)
    with violates(session, "ck_documents_kind_valid"):
        session.add(Document(kind="INVOICE", revision=1, **base))
    with violates(session, "ck_documents_revision_positive"):
        session.add(Document(kind="WORK_LIST", revision=0, **base))
