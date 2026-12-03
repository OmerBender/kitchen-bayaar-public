from fastapi import APIRouter, Request, Response, status

from app.api.deps import (
    AuthServiceDep,
    ClientIpDep,
    CurrentPrincipal,
    DbDep,
    SettingsDep,
    load_branch,
)
from app.core import errors
from app.core.config import Settings
from app.models import AuthSession, UserRole
from app.schemas.auth import BranchOut, LoginRequest, MeOut
from app.services.auth import AuthError, RateLimited

router = APIRouter(prefix="/auth", tags=["auth"])


def _me(db, principal_user, session: AuthSession) -> MeOut:
    branch = load_branch(db, principal_user.branch_id)
    return MeOut(
        id=principal_user.id,
        username=principal_user.username,
        role=UserRole(principal_user.role),
        branch=BranchOut.model_validate(branch) if branch else None,
        csrf_token=session.csrf_token,
        remembered=session.persistent,
    )


def set_session_cookie(response: Response, settings: Settings, raw_token: str, *, remember: bool) -> None:
    """The cookie lives exactly as long as the server-side session it carries."""
    max_age = settings.session_remember_days * 86400 if remember else settings.session_absolute_hours * 3600
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure_effective,
        samesite="lax",
        domain=settings.cookie_domain,
        path="/api",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        domain=settings.cookie_domain,
        path="/api",
        httponly=True,
        secure=settings.cookie_secure_effective,
        samesite="lax",
    )


def _login(
    portal_role: UserRole,
    body: LoginRequest,
    request: Request,
    response: Response,
    db,
    settings: Settings,
    auth,
    ip: str | None,
) -> MeOut:
    try:
        result = auth.login(
            db,
            username=body.username,
            password=body.password,
            portal_role=portal_role,
            ip_address=ip,
            user_agent=request.headers.get("user-agent"),
            remember=body.remember,
        )
    except RateLimited as exc:
        raise errors.too_many_attempts(exc.retry_after) from None
    except AuthError:
        raise errors.invalid_credentials() from None
    set_session_cookie(response, settings, result.raw_token, remember=body.remember)
    return _me(db, result.user, result.session)


@router.post("/login/branch", response_model=MeOut, summary="כניסת סניף")
def login_branch(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    auth: AuthServiceDep,
    ip: ClientIpDep,
) -> MeOut:
    """Login portal for the two branch (CUSTOMER) accounts."""
    return _login(UserRole.CUSTOMER, body, request, response, db, settings, auth, ip)


@router.post("/login/kitchen", response_model=MeOut, summary="כניסת מטבח")
def login_kitchen(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    auth: AuthServiceDep,
    ip: ClientIpDep,
) -> MeOut:
    """Login portal for the kitchen (SUPPLIER) account."""
    return _login(UserRole.SUPPLIER, body, request, response, db, settings, auth, ip)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="יציאה")
def logout(
    principal: CurrentPrincipal, response: Response, db: DbDep, settings: SettingsDep, auth: AuthServiceDep
) -> Response:
    """Ends the session on the server (also a "remember me" one) and clears the cookie."""
    auth.logout(db, principal.session)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response, settings)
    return response


@router.get("/me", response_model=MeOut, summary="המשתמש המחובר")
def me(principal: CurrentPrincipal, db: DbDep) -> MeOut:
    return _me(db, principal.user, principal.session)
