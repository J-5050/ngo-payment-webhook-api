import json

from fastapi import APIRouter, Depends, Header, Request, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import DomainError
from app.core.security import verify_event_freshness, verify_webhook_signature
from app.database import get_db
from app.schemas.webhooks import PaymentWebhookIn, WebhookAck
from app.services.payment_service import process_webhook

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])

WEBHOOK_OPENAPI = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "required": ["event_id", "event_type", "timestamp", "data"],
                    "properties": {
                        "event_id": {"type": "string", "example": "evt_01JABC123"},
                        "event_type": {"type": "string", "enum": ["payment.status_changed"]},
                        "timestamp": {"type": "string", "format": "date-time", "example": "2026-12-18T10:30:00Z"},
                        "data": {"type": "object", "required": ["payment_id", "status"], "properties": {
                            "payment_id": {"type": "string", "example": "pay_ngo_1001"},
                            "status": {"type": "string", "enum": ["PENDING", "SUCCESS", "FAILED", "REFUNDED"]},
                        }},
                    },
                    "example": {"event_id": "evt_01JABC123", "event_type": "payment.status_changed", "timestamp": "2026-12-18T10:30:00Z", "data": {"payment_id": "pay_ngo_1001", "status": "SUCCESS"}},
                }
            }
        },
    },
    "parameters": [{"name": "X-Webhook-Signature", "in": "header", "required": True, "schema": {"type": "string", "example": "sha256=hex_digest"}, "description": "HMAC-SHA256 of the exact raw request body."}],
}


@router.post(
    "/payment",
    response_model=WebhookAck,
    status_code=status.HTTP_200_OK,
    summary="Receive a payment gateway event",
    description="Authenticates the exact raw JSON body using HMAC-SHA256 before parsing. Retries with an already-seen event ID are acknowledged without reprocessing.",
    openapi_extra=WEBHOOK_OPENAPI,
    responses={401: {"description": "Invalid signature or stale event"}, 404: {"description": "Unknown payment"}, 409: {"description": "Invalid payment-state transition"}},
)
async def receive_payment_webhook(
    request: Request,
    x_webhook_signature: str | None = Header(None, alias="X-Webhook-Signature"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WebhookAck:
    if not settings.webhook_secret:
        raise DomainError(503, "webhook_not_configured", "Webhook signing secret is not configured")
    raw_body = await request.body()
    if not verify_webhook_signature(raw_body, x_webhook_signature, settings.webhook_secret):
        raise DomainError(401, "invalid_signature", "Webhook signature is invalid")
    try:
        webhook = PaymentWebhookIn.model_validate(json.loads(raw_body))
    except (json.JSONDecodeError, ValidationError, TypeError, UnicodeDecodeError) as exc:
        details = exc.errors() if isinstance(exc, ValidationError) else None
        raise DomainError(422, "invalid_webhook", "Webhook body is not valid", details) from exc
    verify_event_freshness(webhook.timestamp, settings)
    result = process_webhook(db, webhook, raw_body)
    if result["status"] == "rejected":
        raise DomainError(409, "invalid_transition", result["message"])
    return WebhookAck(**result)