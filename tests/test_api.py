from sqlalchemy.orm import sessionmaker

from app.models import Payment, PaymentStatus
from tests.conftest import admin_headers


def test_health_is_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_payment_endpoints_require_bearer_auth(client, seeded_payment):
    assert client.get("/payments").status_code == 401
    assert client.get(f"/payments/{seeded_payment}").status_code == 401
    assert client.get("/audit-logs").status_code == 401
    assert client.get("/webhook-events").status_code == 401


def test_payment_detail_and_inr_amount(client, seeded_payment):
    response = client.get(f"/payments/{seeded_payment}", headers=admin_headers())
    assert response.status_code == 200
    assert response.json()["amount_paise"] == 125000
    assert response.json()["amount_inr"] == "1250"


def test_pagination_and_page_size_validation(client, seeded_payment, test_engine):
    Session = sessionmaker(bind=test_engine)
    with Session() as db:
        db.add(Payment(id="pay_ngo_1002", amount_paise=100, currency="INR", status=PaymentStatus.PENDING))
        db.commit()
    response = client.get("/payments?page=2&page_size=1", headers=admin_headers())
    assert response.status_code == 200
    assert response.json()["pagination"] == {"page": 2, "page_size": 1, "total": 2, "pages": 2}
    invalid = client.get("/payments?page_size=500", headers=admin_headers())
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"


def test_event_and_audit_endpoints_report_records(client, seeded_payment):
    from tests.conftest import signed_headers, webhook_body

    body = webhook_body()
    client.post("/webhooks/payment", content=body, headers=signed_headers(body))
    events = client.get("/webhook-events", headers=admin_headers())
    audits = client.get("/audit-logs", headers=admin_headers())
    assert events.status_code == audits.status_code == 200
    assert events.json()["items"][0]["event_id"] == "evt_001"
    assert audits.json()["items"][0]["new_value"] == "SUCCESS"