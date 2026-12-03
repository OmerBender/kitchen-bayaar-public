"""Authentication service: credential checks, session lifecycle, CSRF tokens, password changes."""

import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings
from app.core.passwords import validate_password
from app.core.security import hash_password, password_needs_rehash, verify_password
from app.models import AuthSession, User, UserRole
from app.services.rate_limit import LoginRateLimiter

logger = logging.getLogger(__name__)

# Hashing a constant when the user does not exist keeps response time independent of
# whether the username is valid (no account enumeration via timing).
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


class AuthError(Exception):
    """Credentials rejected (wrong password, unknown/inactive user, wrong portal)."""


class RateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__(retry_after)
        self.retry_after = retry_after


class PasswordInUse(Exception):
    """The new password is the account's current one or another account's current one."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class LoginResult:
    user: User
    session: AuthSession
    raw_token: str  # goes into the cookie; never persisted


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("ascii")).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


class AuthService:
    def __init__(self, settings: Settings, limiter: LoginRateLimiter):
        self.settings = settings
        self.limiter = limiter

    # --- login -------------------------------------------------------------

    def session_lifetime(self, *, remember: bool) -> timedelta:
        if remember:
            return timedelta(days=self.settings.session_remember_days)
        return timedelta(hours=self.settings.session_absolute_hours)

    def login(
        self,
        db: Session,
        *,
        username: str,
        password: str,
        portal_role: UserRole,
        ip_address: str | None,
        user_agent: str | None,
        remember: bool = False,
    ) -> LoginResult:
        username = username.strip()
        keys = (f"user:{username.lower()}", f"ip:{ip_address or 'unknown'}")

        wait = self.limiter.retry_after(*keys)
        if wait:
            logger.warning("login rate limited portal=%s ip=%s", portal_role, ip_address)
            raise RateLimited(wait)

        user = db.scalar(select(User).where(User.username == username))
        password_ok = verify_password(user.password_hash if user else _DUMMY_HASH, password)
        allowed = user is not None and password_ok and user.active and user.role == portal_role.value

        if not allowed:
            self.limiter.record_failure(*keys)
            logger.info("login failed portal=%s ip=%s", portal_role, ip_address)
            raise AuthError()

        self.limiter.reset(*keys)
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        raw_token = secrets.token_urlsafe(32)
        now = _now()
        session = AuthSession(
            token_hash=hash_token(raw_token),
            user_id=user.id,
            csrf_token=secrets.token_urlsafe(32),
            last_seen_at=now,
            expires_at=now + self.session_lifetime(remember=remember),
            persistent=remember,
            user_agent=(user_agent or "")[:255] or None,
            ip_address=(ip_address or "")[:45] or None,
        )
        user.last_login_at = now
        db.add(session)
        db.commit()
        logger.info("login ok user_id=%s portal=%s remember=%s", user.id, portal_role, remember)
        return LoginResult(user=user, session=session, raw_token=raw_token)

    def reauthenticate(self, db: Session, *, user: User, password: str, ip_address: str | None) -> None:
        """Confirm the signed-in person's own password before a sensitive action.

        Failures share the login limiter (per username and per address), so the kitchen
        manager's password cannot be guessed through the user-management screen either.
        """
        keys = (f"user:{user.username.lower()}", f"ip:{ip_address or 'unknown'}")
        wait = self.limiter.retry_after(*keys)
        if wait:
            raise RateLimited(wait)
        if not verify_password(user.password_hash, password):
            self.limiter.record_failure(*keys)
            logger.info("re-authentication failed user_id=%s ip=%s", user.id, ip_address)
            raise AuthError()

    # --- session resolution ---------------------------------------------------

    def resolve(self, db: Session, raw_token: str | None, *, touch: bool = True) -> AuthSession | None:
        """Return the live session for a cookie token; None if invalid.

        `touch=False` is used for background polling: the request is served, but it does not
        count as user activity, so an unattended screen still times out.
        """
        if not raw_token or len(raw_token) > 128:
            return None
        session = db.scalar(
            select(AuthSession)
            .options(joinedload(AuthSession.user))
            .where(AuthSession.token_hash == hash_token(raw_token))
        )
        if session is None or session.revoked_at is not None:
            return None
        now = _now()
        if now >= session.expires_at:
            self._revoke(db, session, now)
            return None
        if not session.persistent and now - session.last_seen_at > timedelta(minutes=self.settings.session_idle_minutes):
            self._revoke(db, session, now)
            return None
        changed = session.user.password_changed_at
        if changed is not None and session.created_at < changed:
            # Belt and braces: a password change revokes sessions explicitly, and this makes any
            # session that predates the change invalid even if that update was missed.
            self._revoke(db, session, now)
            return None
        if not session.user.active:
            self._revoke(db, session, now)
            return None
        # Cheap write only when it matters (once a minute) to avoid an UPDATE on every request.
        if touch and now - session.last_seen_at > timedelta(minutes=1):
            session.last_seen_at = now
            db.commit()
        return session

    def logout(self, db: Session, session: AuthSession) -> None:
        self._revoke(db, session, _now())

    def revoke_all_for_user(self, db: Session, user_id: int, *, except_session_id: int | None = None) -> int:
        """End every open session of a user ("sign out of all devices"), optionally keeping one."""
        stmt = update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        if except_session_id is not None:
            stmt = stmt.where(AuthSession.id != except_session_id)
        result = db.execute(stmt.values(revoked_at=_now()))
        db.commit()
        return result.rowcount

    def active_session_count(self, db: Session, user_id: int) -> int:
        """Sessions that would still be accepted right now (idle timeout aside)."""
        return db.scalar(
            select(func.count())
            .select_from(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None), AuthSession.expires_at > _now())
        ) or 0

    # --- password changes ------------------------------------------------------

    def change_password(self, db: Session, *, target: User, new_password: str, actor: User | None) -> int:
        """Set a new password and end every session of that account, in one transaction.

        `actor` is the signed-in manager, or None for the server command line. Raises
        PasswordPolicyError (unacceptable password) or PasswordInUse (same as the current
        password, or the current password of another account: every account keeps its own).
        Returns the number of sessions that were revoked.
        """
        validate_password(new_password, username=target.username, min_length=self.settings.password_min_length)
        if verify_password(target.password_hash, new_password):
            raise PasswordInUse("הסיסמה החדשה זהה לסיסמה הנוכחית של המשתמש.")
        others = db.scalars(select(User).where(User.id != target.id)).all()
        if any(verify_password(other.password_hash, new_password) for other in others):
            raise PasswordInUse("סיסמה זו כבר משמשת משתמש אחר במערכת; לכל חשבון חייבת להיות סיסמה משלו.")

        target.password_hash = hash_password(new_password)
        target.password_changed_at = func.now()
        result = db.execute(
            update(AuthSession)
            .where(AuthSession.user_id == target.id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=func.now())
        )
        db.commit()
        logger.info(
            "password changed user_id=%s by=%s sessions_revoked=%s",
            target.id,
            f"user_id={actor.id}" if actor is not None else "server-cli",
            result.rowcount,
        )
        return result.rowcount

    # --- housekeeping ----------------------------------------------------------

    def purge_expired(self, db: Session, older_than: timedelta = timedelta(days=7)) -> int:
        """Delete sessions that expired or were revoked more than `older_than` ago."""
        cutoff = _now() - older_than
        result = db.execute(
            delete(AuthSession).where(
                (AuthSession.expires_at < cutoff)
                | (AuthSession.revoked_at.is_not(None) & (AuthSession.revoked_at < cutoff))
            )
        )
        db.commit()
        return result.rowcount

    @staticmethod
    def _revoke(db: Session, session: AuthSession, when: datetime) -> None:
        if session.revoked_at is None:
            session.revoked_at = when
            db.commit()
