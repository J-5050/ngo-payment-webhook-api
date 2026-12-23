from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.entities import PaymentStatus


class WebhookPaymentData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_id: str = Field(min_length=1, max_length=100)
    status: PaymentStatus


class PaymentWebhookIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1, max_length=160)
    event_type: Literal["payment.status_changed"]
    timestamp: datetime
    data: WebhookPaymentData

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        return value


class WebhookAck(BaseModel):
    event_id: str
    status: str
    duplicate: bool
    payment_status: PaymentStatus | None = None
    message: str