from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import DocumentKind


class ReceiveRequest(BaseModel):
    receiver_name: str = Field(min_length=2, max_length=200, description="שם מלא של מקבל/ת המשלוח")
    # PNG from the signature canvas, as a data URL (data:image/png;base64,...) or bare base64.
    signature_png: str = Field(min_length=16, max_length=2_000_000)

    @field_validator("receiver_name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("receiver name too short")
        return v


class ReceiptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: int
    receiver_name: str
    signed_at: datetime
    signature_sha256: str


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: DocumentKind
    revision: int
    sha256: str
    generated_at: datetime
