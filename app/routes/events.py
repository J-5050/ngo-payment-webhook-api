import math

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuditLog, WebhookEvent
from app.routes.deps import require_admin
from app.services.payment_service import paginate

router = APIRouter(dependencies=[Depends(require_admin)])


@router.get("/webhook-events", tags=["Webhook events"], summary="List received webhook events")
def list_webhook_events(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)) -> dict:
    rows, total = paginate(db, WebhookEvent, page, page_size)
    return {"items": [{"event_id": row.event_id, "payment_id": row.payment_id, "event_type": row.event_type,
                       "received_at": row.received_at, "occurred_at": row.occurred_at,
                       "processing_status": row.processing_status, "payload_sha256": row.payload_sha256} for row in rows],
            "pagination": {"page": page, "page_size": page_size, "total": total, "pages": math.ceil(total / page_size)}}


@router.get("/audit-logs", tags=["Audit logs"], summary="List immutable audit records")
def list_audit_logs(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)) -> dict:
    rows, total = paginate(db, AuditLog, page, page_size)
    return {"items": [{"id": row.id, "entity_type": row.entity_type, "entity_id": row.entity_id,
                       "previous_value": row.previous_value, "new_value": row.new_value,
                       "actor": row.actor, "reference": row.reference, "created_at": row.created_at} for row in rows],
            "pagination": {"page": page, "page_size": page_size, "total": total, "pages": math.ceil(total / page_size)}}