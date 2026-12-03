"""FastAPI dependencies: settings, auth service, current user, role and branch guards.

Authorization lives here and in the services, never in the UI.
"""

import hmac
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import errors
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models import AuthSession, Branch, User, UserRole
from app.services.auth import AuthService
from app.storage import FileStorage

MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CSRF_HEADER = "X-CSRF-Token"
# Sent by the web app on automatic refreshes (polling) when nobody has touched the screen for a
# while. Such requests are served normally but do not count as activity for the idle timeout.
# The header can only *shorten* a session's life, so it needs no protection against spoofing.
BACKGROUND_HEADER = "X-Background"

DbDep = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_auth_service(request: Request) -> AuthService:
    return request.app.state.auth_service


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_storage(request: Request) -> FileStorage:
    return request.app.state.storage


StorageDep = Annotated[FileStorage, Depends(get_storage)]


def client_ip(request: Request) -> str | None:
    """The client address for rate limiting and session records.

    Never read from X-Forwarded-For here: a client can put anything in that header. In production
    Uvicorn runs with `--proxy-headers --forwarded-allow-ips <Caddy's address>` and rewrites
    `request.client` from the forwarded headers only when the TCP peer is that proxy, so this
    value is either the real peer or the address Caddy observed. Proxy trust has one source.
    """
    return request.client.host[:45] if request.client else None


ClientIpDep = Annotated[str | None, Depends(client_ip)]


@dataclass(frozen=True)
class Principal:
    user: User
    session: AuthSession

    @property
    def role(self) -> UserRole:
        return UserRole(self.user.role)

    @property
    def is_supplier(self) -> bool:
        return self.user.role == UserRole.SUPPLIER

    @property
    def branch_id(self) -> int | None:
        return self.user.branch_id


def get_current_principal(
    request: Request, db: DbDep, settings: SettingsDep, auth: AuthServiceDep
) -> Principal:
    """Resolve the session cookie; enforce CSRF on mutating requests."""
    raw = request.cookies.get(settings.session_cookie_name)
    if not raw:
        raise errors.unauthenticated()
    background = request.headers.get(BACKGROUND_HEADER) == "1" and request.method == "GET"
    session = auth.resolve(db, raw, touch=not background)
    if session is None:
        raise errors.session_expired()
    if request.method in MUTATING_METHODS:
        header = request.headers.get(CSRF_HEADER, "")
        if not header or not _constant_time_eq(header, session.csrf_token):
            raise errors.csrf_invalid()
    return Principal(user=session.user, session=session)


def _constant_time_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]


def require_supplier(principal: CurrentPrincipal) -> Principal:
    if not principal.is_supplier:
        raise errors.forbidden()
    return principal


def require_customer(principal: CurrentPrincipal) -> Principal:
    if principal.is_supplier or principal.branch_id is None:
        raise errors.forbidden()
    return principal


SupplierPrincipal = Annotated[Principal, Depends(require_supplier)]
CustomerPrincipal = Annotated[Principal, Depends(require_customer)]


def visible_branch_ids(principal: Principal) -> list[int] | None:
    """Branches the principal may see: None = all (supplier), otherwise exactly its own."""
    return None if principal.is_supplier else [principal.branch_id]  # type: ignore[list-item]


def assert_branch_access(principal: Principal, branch_id: int) -> None:
    """Customers may touch only their own branch. Raises 404 so other branches stay invisible."""
    if principal.is_supplier or principal.branch_id == branch_id:
        return
    raise errors.not_found()


def load_branch(db: Session, branch_id: int | None) -> Branch | None:
    if branch_id is None:
        return None
    return db.scalar(select(Branch).where(Branch.id == branch_id))
