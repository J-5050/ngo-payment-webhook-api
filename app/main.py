from fastapi import FastAPI

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.routes import events, health, payments, webhooks

settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Secure NGO donation payment webhook and transaction API. Admin endpoints require "
        "HTTP Bearer authentication. Payment gateway webhooks require an HMAC-SHA256 signature "
        "over the exact raw request body in X-Webhook-Signature. Amounts are represented in INR and paise."
    ),
    openapi_tags=[
        {"name": "Webhooks", "description": "Authenticated payment gateway callbacks."},
        {"name": "Payments", "description": "Protected payment transaction queries."},
        {"name": "Webhook events", "description": "Protected webhook processing history."},
        {"name": "Audit logs", "description": "Protected append-only state-change history."},
        {"name": "Health", "description": "Liveness and database connectivity."},
    ],
)
install_error_handlers(app)


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {
        "service": settings.app_name,
        "status": "ok",
        "docs": "/docs",
        "health": "/health",
    }


app.include_router(webhooks.router)
app.include_router(payments.router)
app.include_router(events.router)
app.include_router(health.router)