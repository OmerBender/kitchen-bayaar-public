from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app.db.base import Base
from tests.conftest import alembic_config

EXPECTED_TABLES = {
    "branches",
    "users",
    "products",
    "product_requests",
    "orders",
    "order_items",
    "order_events",
    "delivery_receipts",
    "documents",
    "sessions",
}


def test_upgrade_downgrade_upgrade_roundtrip(make_database):
    url = make_database()
    cfg = alembic_config(url)
    engine = create_engine(url)
    try:
        command.upgrade(cfg, "head")
        assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())

        command.downgrade(cfg, "base")
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}

        command.upgrade(cfg, "head")
        assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_models_and_migrations_have_no_drift(engine):
    """The migrated schema must match the ORM metadata exactly."""
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == []


def test_required_indexes_exist(engine):
    inspector = inspect(engine)
    order_indexes = {tuple(ix["column_names"]) for ix in inspector.get_indexes("orders")}
    assert ("branch_id", "submitted_at") in order_indexes
    assert ("status", "submitted_at") in order_indexes
    assert ("product_id",) in {tuple(ix["column_names"]) for ix in inspector.get_indexes("order_items")}
    assert ("order_id", "created_at") in {
        tuple(ix["column_names"]) for ix in inspector.get_indexes("order_events")
    }
