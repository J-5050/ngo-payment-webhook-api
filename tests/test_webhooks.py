from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import Settings, get_settings
from app.database import Base, get_db
from app.main import app
from app.models import Donor
from app.models import AuditLog, IdempotencyLedger, Payment, PaymentStatus, WebhookEvent
from tests.conftest import SECRET, signed_headers, webhook_body


def test_valid_hmac_processes_payment_and_creates_audit(client, seeded_payment, test_engine):
    body = webhook_body()
    response = client.post("/webhooks/payment", content=body, headers=signed_headers(body))
    assert response.status_code == 200
    assert response.json()["status"] == "processed"
    assert response.json()["payment_status"] == "SUCCESS"
    Session = sessionmaker(bind=test_engine)
    with Session() as db:
        payment = db.get(Payment, seeded_payment)
        audit = db.scalar(select(AuditLog))
        assert payment.status == PaymentStatus.SUCCESS
        assert (audit.previous_value, audit.new_value, audit.reference) == ("PENDING", "SUCCESS", "evt_001")


def test_invalid_hmac_is_rejected(client, seeded_payment):
    response = client.post("/webhooks/payment", content=webhook_body(), headers={"X-Webhook-Signature": "sha256=bad"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_signature"


def test_duplicate_event_is_not_processed_twice(client, seeded_payment, test_engine):
    body = webhook_body()
    first = client.post("/webhooks/payment", content=body, headers=signed_headers(body))
    second = client.post("/webhooks/payment", content=body, headers=signed_headers(body))
    assert first.status_code == second.status_code == 200
    assert second.json()["duplicate"] is True
    Session = sessionmaker(bind=test_engine)
    with Session() as db:
        assert db.scalar(select(func.count()).select_from(WebhookEvent)) == 1
        assert db.scalar(select(func.count()).select_from(AuditLog)) == 1


def test_stale_replayed_event_is_rejected(client, seeded_payment):
    stale = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    body = webhook_body(timestamp=stale)
    response = client.post("/webhooks/payment", content=body, headers=signed_headers(body))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "stale_webhook"


def test_older_pending_event_cannot_overwrite_success(client, seeded_payment, test_engine):
    newer_time = datetime.now(timezone.utc) - timedelta(seconds=5)
    success = webhook_body("evt_success", "SUCCESS", timestamp=newer_time.isoformat())
    assert client.post("/webhooks/payment", content=success, headers=signed_headers(success)).status_code == 200
    older = webhook_body("evt_pending_old", "PENDING", timestamp=(newer_time - timedelta(seconds=2)).isoformat())
    response = client.post("/webhooks/payment", content=older, headers=signed_headers(older))
    assert response.status_code == 200
    assert response.json()["payment_status"] == "SUCCESS"
    Session = sessionmaker(bind=test_engine)
    with Session() as db:
        assert db.get(Payment, seeded_payment).status == PaymentStatus.SUCCESS
        assert db.scalar(select(func.count()).select_from(AuditLog)) == 1


def test_invalid_transition_is_rejected_and_recorded(client, seeded_payment, test_engine):
    body = webhook_body(status="REFUNDED")
    response = client.post("/webhooks/payment", content=body, headers=signed_headers(body))
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_transition"
    Session = sessionmaker(bind=test_engine)
    with Session() as db:
        assert db.get(Payment, seeded_payment).status == PaymentStatus.PENDING
        assert db.get(IdempotencyLedger, "evt_001").processing_status == "REJECTED"


def test_concurrent_duplicate_requests_are_idempotent(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'concurrency.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with Session() as db:
        donor = Donor(name="Concurrent Donor", email="concurrent@example.org")
        db.add(donor)
        db.flush()
        db.add(Payment(id="pay_ngo_1001", donor_id=donor.id, amount_paise=100, currency="INR", status=PaymentStatus.PENDING))
        db.commit()

    def override_db():
        with Session() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite:///unused.db", webhook_secret=SECRET, api_auth_token="test-admin-token-only"
    )
    body = webhook_body("evt_concurrent")
    headers = signed_headers(body)

    try:
        with TestClient(app) as client:
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(
                    lambda _: client.post("/webhooks/payment", content=body, headers=headers), range(2)
                ))
        assert all(response.status_code == 200 for response in responses)
        assert sum(response.json()["duplicate"] for response in responses) == 1
        with Session() as db:
            assert db.scalar(select(func.count()).select_from(WebhookEvent)) == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()