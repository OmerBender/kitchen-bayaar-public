"""User management for the kitchen manager: the three accounts, their passwords and sessions.

Every route requires the SUPPLIER role (401 unauthenticated, 403 for a branch account) and the
CSRF header on mutations. Changing a password additionally requires the manager's own current
password (re-authentication), which is rate limited like a login.
"""

from fastapi import APIRouter, Response
from sqlalchemy import case, select

from app.api.deps import AuthServiceDep, ClientIpDep, DbDep, SettingsDep, SupplierPrincipal, load_branch
from app.api.v1.auth import clear_session_cookie
from app.core import errors
from app.core.passwords import PasswordPolicyError, policy_hint
from app.models import User, UserRole
from app.schemas.admin import (
    ManagedUserOut,
    PasswordChangeOut,
    PasswordChangeRequest,
    PasswordPolicyOut,
    SessionsRevokedOut,
)
from app.schemas.auth import BranchOut
from app.services.auth import AuthError, PasswordInUse, RateLimited

router = APIRouter(prefix="/admin", tags=["admin"])


def _user_out(db, auth, user: User) -> ManagedUserOut:
    branch = load_branch(db, user.branch_id)
    return ManagedUserOut(
        id=user.id,
        username=user.username,
        role=UserRole(user.role),
        branch=BranchOut.model_validate(branch) if branch else None,
        active=user.active,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        password_changed_at=user.password_changed_at,
        active_sessions=auth.active_session_count(db, user.id),
    )


def _load_user(db, user_id: int) -> User:
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise errors.not_found("המשתמש", code="user_not_found")
    return user


@router.get("/users", response_model=list[ManagedUserOut], summary="המשתמשים במערכת")
def list_users(principal: SupplierPrincipal, db: DbDep, auth: AuthServiceDep) -> list[ManagedUserOut]:
    """The kitchen account first, then the branches."""
    order = case((User.role == UserRole.SUPPLIER.value, 0), else_=1)
    users = db.scalars(select(User).order_by(order, User.username)).all()
    return [_user_out(db, auth, u) for u in users]


@router.get("/password-policy", response_model=PasswordPolicyOut, summary="כללי הסיסמה")
def password_policy(principal: SupplierPrincipal, settings: SettingsDep) -> PasswordPolicyOut:
    return PasswordPolicyOut(min_length=settings.password_min_length, hint=policy_hint(settings.password_min_length))


@router.post("/users/{user_id}/password", response_model=PasswordChangeOut, summary="שינוי סיסמה")
def change_password(
    user_id: int,
    body: PasswordChangeRequest,
    principal: SupplierPrincipal,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    auth: AuthServiceDep,
    ip: ClientIpDep,
) -> PasswordChangeOut:
    """Set a new password for any of the three accounts.

    Requires the manager's own current password. The new password must pass the policy and be
    different from every account's current password. All sessions of that account end
    immediately (including this one when the manager changes their own password).
    """
    target = _load_user(db, user_id)
    try:
        auth.reauthenticate(db, user=principal.user, password=body.current_password, ip_address=ip)
    except RateLimited as exc:
        raise errors.too_many_attempts(exc.retry_after) from None
    except AuthError:
        raise errors.reauth_failed() from None
    try:
        revoked = auth.change_password(db, target=target, new_password=body.new_password, actor=principal.user)
    except PasswordPolicyError as exc:
        raise errors.password_rejected(exc.message) from None
    except PasswordInUse as exc:
        raise errors.password_rejected(exc.message) from None

    self_changed = target.id == principal.user.id
    if self_changed:
        clear_session_cookie(response, settings)
    return PasswordChangeOut(user_id=target.id, sessions_revoked=revoked, self_changed=self_changed)


@router.post("/users/{user_id}/sessions/revoke", response_model=SessionsRevokedOut, summary="ניתוק מכל המכשירים")
def revoke_sessions(
    user_id: int, principal: SupplierPrincipal, db: DbDep, auth: AuthServiceDep
) -> SessionsRevokedOut:
    """Sign the account out everywhere (lost phone, shared device). The manager's own current
    session is kept when they do this for their own account."""
    target = _load_user(db, user_id)
    keep = principal.session.id if target.id == principal.user.id else None
    revoked = auth.revoke_all_for_user(db, target.id, except_session_id=keep)
    return SessionsRevokedOut(user_id=target.id, sessions_revoked=revoked)
