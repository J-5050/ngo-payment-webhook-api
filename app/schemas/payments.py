from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, computed_field

from app.models.entities import PaymentStatus


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    donor_id: str | None
    amount_paise: int
    currency: str
    status: PaymentStatus
    description: str | None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def amount_inr(self) -> Decimal:
        return Decimal(self.amount_paise) / Decimal(100)

    @computed_field
    @property
    def amount_inr_display(self) -> str:
        return f"₹{self.amount_inr:,.2f}"