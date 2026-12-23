import argparse
import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv


def main() -> int:
    parser = argparse.ArgumentParser(description="Send a locally signed payment gateway webhook")
    parser.add_argument("--payment-id", required=True)
    parser.add_argument("--status", required=True, choices=["PENDING", "SUCCESS", "FAILED", "REFUNDED"])
    parser.add_argument("--url", default="http://127.0.0.1:8000/webhooks/payment")
    args = parser.parse_args()
    load_dotenv()
    secret = os.getenv("WEBHOOK_SECRET", "")
    if not secret:
        parser.error("WEBHOOK_SECRET is missing; configure it in .env")
    payload = {
        "event_id": f"evt_{uuid.uuid4().hex}",
        "event_type": "payment.status_changed",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {"payment_id": args.payment_id, "status": args.status},
    }
    raw_body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    request = urllib.request.Request(args.url, data=raw_body, headers={
        "Content-Type": "application/json",
        "X-Webhook-Signature": f"sha256={digest}",
    }, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            print(f"HTTP {response.status}\n{response.read().decode('utf-8')}")
            return 0
    except urllib.error.HTTPError as error:
        print(f"HTTP {error.code}\n{error.read().decode('utf-8')}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())