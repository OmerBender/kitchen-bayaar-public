"""Account maintenance from the server command line (no browser session needed).

    python -m app.accounts list
    python -m app.accounts set-password <username>            # asks for the password twice, hidden
    python -m app.accounts set-password <username> --password-stdin   # one line on stdin (scripts)
    python -m app.accounts revoke-sessions <username>         # sign that account out everywhere

This is the safe way to reset a password on the production server, for example after a
deployment or when the kitchen manager is locked out of the web UI: the password is never passed
as a command-line argument (arguments end up in shell history and in `ps` output), is never
printed or logged, and goes through the same policy (`app/core/passwords.py`) and the same
code path as the kitchen's user-management screen (`AuthService.change_password`): the hash is
replaced and every open session of that account ends, in one transaction. Nothing else is
touched: orders, receipts, signatures, documents and the other accounts stay exactly as they are.

In Docker (see DEPLOY.md):
    docker compose -f docker-compose.prod.yml exec app python -m app.accounts set-password kitchen
"""

import argparse
import getpass
import logging
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.passwords import PasswordPolicyError, policy_hint
from app.db.session import get_session_factory
from app.models import User, UserRole
from app.services.auth import AuthService, PasswordInUse
from app.services.rate_limit import LoginRateLimiter

logger = logging.getLogger("app.accounts")


class AccountsError(Exception):
    pass


def _service(settings: Settings) -> AuthService:
    # The limiter only matters for logins; the CLI never authenticates anyone.
    return AuthService(settings, LoginRateLimiter(settings.login_max_attempts, settings.login_window_seconds))


def _load_user(session: Session, username: str) -> User:
    user = session.scalar(select(User).where(User.username == username.strip()))
    if user is None:
        known = ", ".join(session.scalars(select(User.username).order_by(User.username)))
        raise AccountsError(f"no account named {username!r} (accounts: {known or 'none yet'})")
    return user


def _read_password(*, from_stdin: bool) -> str:
    if from_stdin:
        line = sys.stdin.readline()
        if not line:
            raise AccountsError("expected the new password on stdin")
        return line.rstrip("\r\n")
    if not sys.stdin.isatty():
        raise AccountsError("no terminal to prompt on; run interactively (docker compose exec -it) or use --password-stdin")
    first = getpass.getpass("New password: ")
    second = getpass.getpass("Repeat new password: ")
    if first != second:
        raise AccountsError("the two entries do not match; nothing was changed")
    return first


def _fmt(value: datetime | None) -> str:
    """Israel local time, like the rest of the product (the container itself runs in UTC)."""
    return value.astimezone(ZoneInfo("Asia/Jerusalem")).strftime("%Y-%m-%d %H:%M") if value else "-"


def list_accounts(session: Session, settings: Settings) -> int:
    auth = _service(settings)
    order = case((User.role == UserRole.SUPPLIER.value, 0), else_=1)
    rows = session.scalars(select(User).order_by(order, User.username)).all()
    print(f"{'username':<20} {'role':<9} {'active':<7} {'last login (IL)':<17} {'password changed':<17} sessions")
    for user in rows:
        print(
            f"{user.username:<20} {user.role:<9} {'yes' if user.active else 'no':<7} "
            f"{_fmt(user.last_login_at):<17} {_fmt(user.password_changed_at):<17} "
            f"{auth.active_session_count(session, user.id)}"
        )
    return 0


def set_password(session: Session, settings: Settings, username: str, *, from_stdin: bool) -> int:
    user = _load_user(session, username)
    print(f"Setting a new password for {user.username!r} ({user.role}). Policy: {policy_hint(settings.password_min_length)}")
    password = _read_password(from_stdin=from_stdin)
    try:
        revoked = _service(settings).change_password(session, target=user, new_password=password, actor=None)
    except PasswordPolicyError as exc:
        raise AccountsError(f"password rejected: {exc.message}") from None
    except PasswordInUse as exc:
        raise AccountsError(f"password rejected: {exc.message}") from None
    print(f"Password of {user.username!r} changed; {revoked} open session(s) ended. The person signs in again with the new password.")
    return 0


def revoke_sessions(session: Session, settings: Settings, username: str) -> int:
    user = _load_user(session, username)
    revoked = _service(settings).revoke_all_for_user(session, user.id)
    print(f"{revoked} open session(s) of {user.username!r} ended.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.accounts", description="Manage the three staff accounts.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="show the accounts, their last login and open sessions")
    p_set = sub.add_parser("set-password", help="set a new password (prompted, hidden) and end the account's sessions")
    p_set.add_argument("username")
    p_set.add_argument(
        "--password-stdin",
        action="store_true",
        help="read the password from the first line of stdin instead of prompting (for scripts; "
        "never put the password on the command line)",
    )
    p_rev = sub.add_parser("revoke-sessions", help="sign the account out of every device")
    p_rev.add_argument("username")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(message)s")

    try:
        settings = get_settings()
        with get_session_factory()() as session:
            if args.command == "list":
                return list_accounts(session, settings)
            if args.command == "set-password":
                return set_password(session, settings, args.username, from_stdin=args.password_stdin)
            if args.command == "revoke-sessions":
                return revoke_sessions(session, settings, args.username)
    except AccountsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
