import json
import os
from datetime import datetime, timezone
from hashlib import sha256
import hmac

# Keep module-level app/health engine initialization independent of a developer's .env or shell DB URL.
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.database import Base, get_db
from app.main import app
from app.models import Donor, Payment, PaymentStatus

SECRET = "test-webhook-secret-only"
ADMIN_TOKEN = "test-admin-token-only"


@pytest.fixture
def test_engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def client(test_engine):
    TestingSession = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite://", webhook_secret=SECRET, api_auth_token=ADMIN_TOKEN,
        webhook_timestamp_tolerance_seconds=300,
    )
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def seeded_payment(client, test_engine):
    TestingSession = sessionmaker(bind=test_engine, expire_on_commit=False)
    with TestingSession() as db:
        donor = Donor(name="Asha Donor", email="asha@example.org")
        db.add(donor)
        db.flush()
        payment = Payment(id="pay_ngo_1001", donor_id=donor.id, amount_paise=125000, currency="INR", status=PaymentStatus.PENDING)
        db.add(payment)
        db.commit()
    return payment.id


def webhook_body(event_id="evt_001", status="SUCCESS", payment_id="pay_ngo_1001", timestamp=None):
    body = {
        "event_id": event_id,
        "event_type": "payment.status_changed",
        "timestamp": timestamp or datetime.now(timezone.utc).isoformat(),
        "data": {"payment_id": payment_id, "status": status},
    }
    return json.dumps(body, separators=(",", ":")).encode()


def signed_headers(body: bytes):
    digest = hmac.new(SECRET.encode(), body, sha256).hexdigest()
    return {"X-Webhook-Signature": f"sha256={digest}"}


def admin_headers():
    return {"Authorization": f"Bearer {ADMIN_TOKEN}"}