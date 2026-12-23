import hashlib
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.models import AuditLog, IdempotencyLedger, Payment, PaymentStatus, WebhookEvent
from app.schemas.webhooks import PaymentWebhookIn

ALLOWED_TRANSITIONS = {
    PaymentStatus.PENDING: {PaymentStatus.SUCCESS, PaymentStatus.FAILED},
    PaymentStatus.FAILED: {PaymentStatus.SUCCESS},
    PaymentStatus.SUCCESS: {PaymentStatus.REFUNDED},
    PaymentStatus.REFUNDED: set(),
}


def process_webhook(db: Session, webhook: PaymentWebhookIn, raw_body: bytes) -> dict:
    event_time = webhook.timestamp.astimezone(timezone.utc)
    payload_hash = hashlib.sha256(raw_body).hexdigest()
    try:
        ledger = IdempotencyLedger(event_id=webhook.event_id, processing_status="PROCESSING")
        db.add(ledger)
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.get(IdempotencyLedger, webhook.event_id)
        return {
            "event_id": webhook.event_id,
            "status": existing.processing_status.lower() if existing else "processed",
            "duplicate": True,
            "payment_status": None,
            "message": "Event was already received; no additional processing was performed",
        }

    payment = db.scalar(select(Payment).where(Payment.id == webhook.data.payment_id).with_for_update())
    if payment is None:
        db.rollback()
        raise DomainError(404, "payment_not_found", "Payment does not exist")

    previous = payment.status
    incoming = webhook.data.status
    result_status = "PROCESSED"
    message = "Webhook processed"

    if payment.last_event_at is not None and event_time < _aware(payment.last_event_at):
        message = "Older event recorded; current payment state was preserved"
    elif incoming != previous:
        if incoming not in ALLOWED_TRANSITIONS[previous]:
            result_status = "REJECTED"
            message = f"Transition from {previous.value} to {incoming.value} is not allowed"
        else:
            payment.status = incoming
            payment.last_event_at = event_time
            db.add(AuditLog(
                entity_type="payment",
                entity_id=payment.id,
                previous_value=previous.value,
                new_value=incoming.value,
                actor="payment_gateway",
                reference=webhook.event_id,
            ))
    else:
        if payment.last_event_at is None or event_time >= _aware(payment.last_event_at):
            payment.last_event_at = event_time
        message = "Webhook processed; payment state was unchanged"

    db.add(WebhookEvent(
        event_id=webhook.event_id,
        payment_id=payment.id,
        event_type=webhook.event_type,
        occurred_at=event_time,
        processing_status=result_status,
        payload_sha256=payload_hash,
    ))
    ledger.processing_status = result_status
    ledger.completed_at = datetime.now(timezone.utc)
    db.commit()
    return {
        "event_id": webhook.event_id,
        "status": result_status.lower(),
        "duplicate": False,
        "payment_status": payment.status,
        "message": message,
    }


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def paginate(db: Session, model: type, page: int, page_size: int, filters: tuple = ()) -> tuple[list, int]:
    sort_column = getattr(model, "created_at", None)
    if sort_column is None:
        sort_column = model.received_at
    query = select(model).where(*filters).order_by(sort_column.desc(), model.id.desc())
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(db.scalars(query.offset((page - 1) * page_size).limit(page_size)).all())
    return rows, total