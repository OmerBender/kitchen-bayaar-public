"""Idempotent seed: two branches and exactly three pre-provisioned accounts.

Usage (from backend/):
    python -m app.seed                    # create anything that is missing
    python -m app.seed --reset-passwords  # also overwrite the passwords of existing accounts

Usernames and passwords are read from environment variables (see .env.example).
Passwords are never printed, logged or given defaults. Existing accounts are left
untouched unless --reset-passwords is passed explicitly.

A SEED_*_PASSWORD is required only while its account does not exist yet (or with
--reset-passwords). Once the three accounts exist the password lines can be removed from `.env`;
from then on passwords are managed in the kitchen UI or with `python -m app.accounts`.
"""

import argparse
import logging
import sys
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.passwords import PasswordPolicyError, validate_password
from app.core.security import hash_password
from app.db.session import get_session_factory
from app.models import AuthSession, Branch, User, UserRole

logger = logging.getLogger("app.seed")

# Fixed business data: the system serves exactly these two branches.
BRANCHES = (
    ("ROSH_HAAYIN", "ראש העין"),
    ("RAMAT_HASHARON", "רמת השרון"),
)


class SeedError(Exception):
    """Raised when the environment does not allow a safe seed."""


@dataclass(frozen=True)
class AccountSpec:
    label: str  # human readable, used in messages only
    username: str
    password: str | None  # None = not configured; fine for an account that already exists
    role: UserRole
    branch_code: str | None
    password_var: str  # environment variable name, used in messages only


def _secret(value) -> str | None:
    """An unset or empty SEED_*_PASSWORD means "not configured" (the compose file passes
    empty strings for variables that were removed from .env)."""
    return (value.get_secret_value() or None) if value is not None else None


def build_account_specs(settings: Settings) -> list[AccountSpec]:
    """Validate the seed configuration and return the three accounts.

    Usernames are mandatory. A password is optional here (the account may already exist); when
    it is set it must not be a placeholder and must differ from the other configured passwords.
    The password *policy* is applied by `run_seed`, and only to passwords that are about to be
    written (a new account, or --reset-passwords): the policy may change over time, and a
    `.env` written under an older policy must never stop an existing server from starting.
    Whether a missing password is a problem is also decided by `run_seed`, which knows which
    accounts exist.
    """
    raw = [
        ("kitchen", settings.seed_kitchen_username, _secret(settings.seed_kitchen_password),
         UserRole.SUPPLIER, None, "SEED_KITCHEN_USERNAME", "SEED_KITCHEN_PASSWORD"),
        ("rosh_haayin", settings.seed_rosh_haayin_username, _secret(settings.seed_rosh_haayin_password),
         UserRole.CUSTOMER, "ROSH_HAAYIN", "SEED_ROSH_HAAYIN_USERNAME", "SEED_ROSH_HAAYIN_PASSWORD"),
        ("ramat_hasharon", settings.seed_ramat_hasharon_username,
         _secret(settings.seed_ramat_hasharon_password),
         UserRole.CUSTOMER, "RAMAT_HASHARON", "SEED_RAMAT_HASHARON_USERNAME", "SEED_RAMAT_HASHARON_PASSWORD"),
    ]

    specs: list[AccountSpec] = []
    problems: list[str] = []
    for label, username, password, role, branch_code, user_var, password_var in raw:
        username = (username or "").strip()
        if not username:
            problems.append(f"{user_var} must be set")
            continue
        if password is not None and "change_me" in password.lower():
            problems.append(f"password for '{label}' still contains the CHANGE_ME placeholder")
            continue
        specs.append(AccountSpec(label, username, password, role, branch_code, password_var))

    if len({s.username for s in specs}) != len(specs):
        problems.append("usernames must be unique")
    configured = [s.password for s in specs if s.password is not None]
    if len(set(configured)) != len(configured):
        problems.append("each account must have its own, different password")

    if problems:
        raise SeedError("; ".join(problems))
    return specs


def _policy_violation(spec: AccountSpec, settings: Settings) -> list[PasswordPolicyError]:
    try:
        validate_password(spec.password or "", username=spec.username, min_length=settings.password_min_length)
    except PasswordPolicyError as exc:
        return [exc]
    return []


def run_seed(session: Session, settings: Settings, *, reset_passwords: bool = False) -> dict[str, int]:
    """Create missing branches/users in one transaction. Returns counters (no secrets).

    Passwords are needed only for accounts that do not exist yet, or for every account with
    `reset_passwords`. A reset also ends every open session of that account (the person signs in
    again with the new password) — nothing else about the account or its orders changes.
    """
    specs = build_account_specs(settings)  # validate everything before touching the DB
    counters = {"branches_created": 0, "users_created": 0, "passwords_reset": 0}

    existing = {u.username: u for u in session.scalars(select(User).where(User.username.in_([s.username for s in specs])))}
    missing_passwords = [
        s.password_var
        for s in specs
        if s.password is None and (s.username not in existing or reset_passwords)
    ]
    if missing_passwords:
        why = "to reset passwords" if reset_passwords else "to create the account"
        raise SeedError(f"{', '.join(missing_passwords)} must be set {why}")
    # The policy applies only to passwords that are about to be written. Existing accounts keep
    # whatever they have until an explicit reset, whatever today's rules say about their `.env`.
    policy_problems = [
        f"password for '{s.label}' is not acceptable: {exc.message}"
        for s in specs
        if s.password is not None and (s.username not in existing or reset_passwords)
        for exc in _policy_violation(s, settings)
    ]
    if policy_problems:
        raise SeedError("; ".join(policy_problems))

    branches: dict[str, Branch] = {}
    for code, display_name in BRANCHES:
        branch = session.scalar(select(Branch).where(Branch.code == code))
        if branch is None:
            branch = Branch(code=code, display_name=display_name)
            session.add(branch)
            counters["branches_created"] += 1
        branches[code] = branch
    session.flush()

    for spec in specs:
        user = existing.get(spec.username)
        branch_id = branches[spec.branch_code].id if spec.branch_code else None
        if user is None:
            assert spec.password is not None  # guaranteed above
            session.add(
                User(
                    username=spec.username,
                    password_hash=hash_password(spec.password),
                    role=spec.role.value,
                    branch_id=branch_id,
                )
            )
            counters["users_created"] += 1
            continue
        if user.role != spec.role.value or user.branch_id != branch_id:
            raise SeedError(
                f"existing user for '{spec.label}' has a different role/branch than configured; "
                "refusing to modify it"
            )
        if reset_passwords:
            assert spec.password is not None  # guaranteed above
            user.password_hash = hash_password(spec.password)
            user.password_changed_at = func.now()
            session.execute(
                AuthSession.__table__.update()
                .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
                .values(revoked_at=func.now())
            )
            counters["passwords_reset"] += 1

    session.commit()
    return counters


def seed_catalog(
    session: Session, path: str, *, deactivate_unlisted: bool = False, only_if_empty: bool = False
) -> dict[str, int]:
    """Load a catalog JSON file (`[{"name", "category"}]`). Safe to run any number of times.

    - A product is matched by its normalised name against *all* products, active or not, so
      re-running never creates a duplicate and never re-activates a product the kitchen switched off.
    - Existing products are not modified (the kitchen owns them through the UI); a category that
      differs from the file is only reported.
    - Names are compared case-insensitively, like the uniqueness check in the kitchen UI.
    - `only_if_empty=True` does nothing once any product exists. The container start uses it, so a
      restart never brings back a product the kitchen renamed in the UI.
    - `deactivate_unlisted=True` switches off every active product that is not in the file (e.g.
      sample products from a demo). Nothing is ever deleted, so order history and statistics stay.
    """
    import json

    from app.models import Product
    from app.schemas.catalog import ProductCreate

    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SeedError(f"cannot read catalog file: {exc}") from None
    if not isinstance(raw, list) or not raw:
        raise SeedError("catalog file must be a non-empty JSON list")
    try:
        specs = [ProductCreate.model_validate(entry) for entry in raw]
    except ValueError as exc:
        raise SeedError(f"invalid catalog entry: {exc}") from None
    names = [spec.name for spec in specs]
    folded = [n.casefold() for n in names]
    duplicates = sorted({n for n in names if folded.count(n.casefold()) > 1})
    if duplicates:
        raise SeedError(f"duplicate names in catalog file: {', '.join(duplicates)}")

    counters = {"products_created": 0, "products_existing": 0, "category_differs": 0, "products_deactivated": 0}
    if only_if_empty and session.scalar(select(Product.id).limit(1)) is not None:
        counters["skipped_catalog_not_empty"] = 1
        return counters
    by_name: dict[str, list[Product]] = {}
    for product in session.scalars(select(Product)):
        by_name.setdefault(product.name.casefold(), []).append(product)

    for spec in specs:
        found = by_name.get(spec.name.casefold())
        if found:
            counters["products_existing"] += 1
            if all(p.category != spec.category.value for p in found):
                counters["category_differs"] += 1
                logger.warning("product %r exists with a different category; left unchanged", spec.name)
            continue
        session.add(Product(name=spec.name, category=spec.category.value))
        counters["products_created"] += 1

    if deactivate_unlisted:
        listed = set(folded)
        for product in session.scalars(select(Product).where(Product.active.is_(True))):
            if product.name.casefold() not in listed:
                product.active = False
                counters["products_deactivated"] += 1
    session.commit()
    return counters


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed branches, the three initial accounts and (optionally) a catalog.")
    parser.add_argument(
        "--reset-passwords",
        action="store_true",
        help="overwrite passwords of existing accounts with the values from the environment",
    )
    parser.add_argument(
        "--catalog",
        metavar="FILE.json",
        help="also create the products listed in this JSON file (the real catalog: seed/catalog.json)",
    )
    parser.add_argument(
        "--deactivate-unlisted",
        action="store_true",
        help="with --catalog: deactivate (never delete) active products that are not in the file",
    )
    parser.add_argument(
        "--catalog-if-empty",
        action="store_true",
        help="with --catalog: load it only when there are no products yet (used at container start)",
    )
    args = parser.parse_args(argv)
    if (args.deactivate_unlisted or args.catalog_if_empty) and not args.catalog:
        parser.error("--deactivate-unlisted / --catalog-if-empty require --catalog")
    if args.deactivate_unlisted and args.catalog_if_empty:
        parser.error("--deactivate-unlisted cannot be combined with --catalog-if-empty")
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    try:
        with get_session_factory()() as session:
            counters = run_seed(session, get_settings(), reset_passwords=args.reset_passwords)
            if args.catalog:
                counters.update(
                    seed_catalog(
                        session,
                        args.catalog,
                        deactivate_unlisted=args.deactivate_unlisted,
                        only_if_empty=args.catalog_if_empty,
                    )
                )
    except SeedError as exc:
        logger.error("Seed aborted: %s", exc)
        return 1
    logger.info("Seed finished: %s", counters)
    return 0


if __name__ == "__main__":
    sys.exit(main())
