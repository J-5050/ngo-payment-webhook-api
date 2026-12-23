import hashlib
import hmac
import string
from datetime import datetime, timezone

from app.core.config import Settings
from app.core.errors import DomainError


def verify_webhook_signature(raw_body: bytes, signature: str | None, secret: str) -> bool:
    if not secret or not signature:
        return False
    supplied = signature.strip().lower()
    if supplied.startswith("sha256="):
        supplied = supplied[7:]
    if len(supplied) != 64 or any(character not in string.hexdigits for character in supplied):
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, supplied)


def verify_event_freshness(event_time: datetime, settings: Settings) -> None:
    if event_time.tzinfo is None or event_time.utcoffset() is None:
        raise DomainError(422, "invalid_timestamp", "Event timestamp must include a timezone")
    now = datetime.now(timezone.utc)
    age = abs((now - event_time.astimezone(timezone.utc)).total_seconds())
    if age > settings.webhook_timestamp_tolerance_seconds:
        raise DomainError(401, "stale_webhook", "Webhook timestamp is outside the allowed tolerance")