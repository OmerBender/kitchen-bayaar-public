"""User management (kitchen manager only)."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import UserRole
from app.schemas.auth import BranchOut


class ManagedUserOut(BaseModel):
    id: int
    username: str
    role: UserRole
    branch: BranchOut | None
    active: bool
    created_at: datetime
    last_login_at: datetime | None
    password_changed_at: datetime | None  # None = unchanged since the account was created
    active_sessions: int  # logins that are still valid (any device)


class PasswordPolicyOut(BaseModel):
    min_length: int
    hint: str  # Hebrew, for the form


class PasswordChangeRequest(BaseModel):
    # The kitchen manager's own password: changing someone's password is a sensitive action and
    # an unlocked phone must not be enough.
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


class PasswordChangeOut(BaseModel):
    user_id: int
    sessions_revoked: int
    # True when the manager changed their own password: that session is over too, sign in again.
    self_changed: bool


class SessionsRevokedOut(BaseModel):
    user_id: int
    sessions_revoked: int
