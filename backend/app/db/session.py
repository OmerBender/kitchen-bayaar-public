"""Engine and session factory (created lazily so tests can point at another DB)."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url.get_secret_value(),
        pool_pre_ping=True,
        connect_args=UTC_CONNECT_ARGS,
    )


# All timestamps are stored and returned in UTC; the UI converts to Asia/Jerusalem.
UTC_CONNECT_ARGS = {"options": "-c timezone=UTC"}


def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with get_session_factory()() as session:
        yield session
