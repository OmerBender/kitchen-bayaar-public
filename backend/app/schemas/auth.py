from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import UserRole


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)
    # "זכור אותי": a long-lived session on this device (no idle timeout). Default: a normal login.
    remember: bool = False


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    display_name: str


class MeOut(BaseModel):
    id: int
    username: str
    role: UserRole
    branch: BranchOut | None
    csrf_token: str
    # Whether this login was made with "remember me" (so the UI can say so).
    remembered: bool = False
