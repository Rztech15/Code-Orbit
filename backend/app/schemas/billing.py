import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PlanOut(_Out):
    id: uuid.UUID
    key: str
    name: str
    price_minor: int
    currency: str
    interval: str | None
    features: dict | None


class PlanAdmin(PlanOut):
    is_active: bool


class PlanIn(_In):
    key: str = Field(min_length=2, max_length=40, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=1, max_length=100)
    price_minor: int = Field(ge=100, le=100_000_000)
    currency: str = "PKR"
    interval: Literal["month", "year"]
    features: dict | None = None


class PlanPatch(_In):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    price_minor: int | None = Field(default=None, ge=100, le=100_000_000)
    features: dict | None = None
    is_active: bool | None = None


class InstructionsOut(BaseModel):
    """Where to send money. Empty when payments are switched off."""

    available: bool
    method: str
    account_number: str
    account_title: str
    support_whatsapp: str
    support_email: str
    steps: list[str]


class PaymentIn(_In):
    plan_id: uuid.UUID
    transaction_id: str = Field(min_length=1, max_length=60)
    sender_number: str | None = Field(default=None, max_length=30)


class PaymentOut(_Out):
    id: uuid.UUID
    plan_name: str
    provider_reference: str
    amount_minor: int
    currency: str
    status: str
    created_at: datetime
    verified_at: datetime | None
    reason: str | None = None


class SubscriptionOut(BaseModel):
    active: bool
    plan_name: str | None
    expires_at: datetime | None


class ReviewIn(_In):
    outcome: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, max_length=500)


class AdminPaymentOut(PaymentOut):
    user_id: uuid.UUID
    student_name: str
    sender_number: str | None
