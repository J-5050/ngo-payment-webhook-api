import math

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.database import get_db
from app.models import Payment, PaymentStatus
from app.routes.deps import require_admin
from app.schemas.payments import PaymentOut
from app.services.payment_service import paginate

router = APIRouter(prefix="/payments", tags=["Payments"], dependencies=[Depends(require_admin)])


@router.get("", summary="List payments", response_description="A page of payments")
def list_payments(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: PaymentStatus | None = Query(None),
    db: Session = Depends(get_db),
) -> dict:
    filters = (Payment.status == status,) if status else ()
    rows, total = paginate(db, Payment, page, page_size, filters)
    return {
        "items": [PaymentOut.model_validate(row).model_dump(mode="json") for row in rows],
        "pagination": {"page": page, "page_size": page_size, "total": total, "pages": math.ceil(total / page_size)},
    }


@router.get("/{payment_id}", response_model=PaymentOut, summary="Get a payment")
def get_payment(payment_id: str, db: Session = Depends(get_db)) -> PaymentOut:
    payment = db.scalar(select(Payment).where(Payment.id == payment_id))
    if payment is None:
        raise DomainError(404, "payment_not_found", "Payment does not exist")
    return PaymentOut.model_validate(payment)