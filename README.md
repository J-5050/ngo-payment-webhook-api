# Secure NGO Payment Webhook & Transaction Management System

A production-style FastAPI service for recording donation payments and securely consuming payment-gateway callbacks. It verifies HMAC-SHA256 against the exact raw body, rejects stale events, uses a unique idempotency ledger to suppress duplicate deliveries, applies guarded state transitions, and records append-only audit entries for every payment status change.

## Features

- FastAPI with interactive Swagger UI at `/docs` and OpenAPI JSON at `/openapi.json`.
- SQLAlchemy 2 models and Alembic migrations; SQLite is the local default, and PostgreSQL URLs are supported.
- HMAC-SHA256 webhook authentication and configurable timestamp freshness window.
- Transactional event ledger, unique event IDs, duplicate-safe retries, and row locking where supported by the database.
- Out-of-order event protection: old events are recorded but cannot roll back newer payment state.
- Validated `PENDING`, `SUCCESS`, `FAILED`, and `REFUNDED` transitions.
- UTC timestamps, pagination, protected admin reads, consistent JSON error bodies, and append-only application audit logs.
- Integer paise storage with a decimal INR amount in payment responses.

## Technology

Python 3.12+, FastAPI, SQLAlchemy, SQLite/PostgreSQL, Alembic, Pydantic Settings, HMAC-SHA256, and Pytest.

## Windows and VS Code setup

1. Open this project folder in VS Code. In **Terminal → New Terminal**, check that the terminal is at the project root.
2. Create and activate a virtual environment if VS Code has not already selected one:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, use the interpreter directly as shown below or select `.venv\Scripts\python.exe` through **Python: Select Interpreter**. Python 3.14 also works with the pinned dependency ranges, but Python 3.12 or newer is the supported target.

3. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env`. Replace both sample values with unique, random secrets. One way to generate a secret in PowerShell is:

   ```powershell
   py -c "import secrets; print(secrets.token_hex(32))"
   ```

   In PowerShell, create the initial file with `Copy-Item .env.example .env`.

   Generate a separate value for `WEBHOOK_SECRET` and `API_AUTH_TOKEN`. Never commit `.env` or use the sample values in a deployed environment. Without configured secrets, webhook and admin endpoints fail closed.

5. Apply the database migration and optionally create one local example payment:

   ```powershell
   alembic upgrade head
   python -m examples.seed_demo
   ```

6. Start the API:

   ```powershell
   uvicorn app.main:app --reload
   ```

7. Open `http://127.0.0.1:8000/docs`. For protected read endpoints, click **Authorize** and enter the `API_AUTH_TOKEN` value as a Bearer token. Webhook requests instead require the `X-Webhook-Signature` header.

To run tests, use `pytest -q`. Tests use an isolated in-memory SQLite database and fixed test-only secrets; they do not depend on `.env` or modify the local application database.

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy database URL | `sqlite:///./ngo_payments.db` |
| `WEBHOOK_SECRET` | HMAC-SHA256 signing key from payment gateway | unset; webhooks fail closed |
| `API_AUTH_TOKEN` | Bearer token for admin query endpoints | unset; admin queries fail closed |
| `WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS` | Maximum absolute event age, including future skew | `300` seconds |
| `APP_ENV` | Environment label | `development` |

For PostgreSQL, install the included psycopg driver and set, for example, `DATABASE_URL=postgresql+psycopg://user:password@host:5432/database`. For production, use a managed secret store, TLS, restricted database credentials, backups, and monitoring. The app does not create tables at startup; migrations are required.

## Database migrations

```powershell
alembic upgrade head
alembic current
```

The initial migration creates `donors`, `payments`, `webhook_events`, `idempotency_ledger`, and `audit_logs`, including foreign keys, unique constraints, and query indexes. To roll back the initial schema in a disposable local database, run `alembic downgrade base`.

## API reference and expected results

All list routes use `page` (1-based, default `1`) and `page_size` (default `20`, maximum `100`). Protected routes require `Authorization: Bearer <API_AUTH_TOKEN>`. Error responses use `{ "error": { "code": "...", "message": "..." } }` with optional validation `details`.

### `GET /health` — public

Checks API reachability and database connectivity. Expected response: `200` with `{"status":"ok","database":"ok"}`; if the database is unavailable it returns `{"status":"degraded","database":"unavailable"}`.

### `POST /webhooks/payment` — gateway HMAC required

Sign the exact UTF-8 request bytes with HMAC-SHA256 using `WEBHOOK_SECRET`. Supply the lowercase hex digest as `X-Webhook-Signature: sha256=<digest>`. The body timestamp must include a UTC offset and be within the configured tolerance.

Example body:

```json
{
  "event_id": "evt_01JABC123",
  "event_type": "payment.status_changed",
  "timestamp": "2026-12-18T10:30:00Z",
  "data": {"payment_id": "pay_ngo_1001", "status": "SUCCESS"}
}
```

First successful delivery returns `200`, `status: "processed"`, and the current payment state. A duplicate `event_id` returns `200` with `duplicate: true` and does not apply the transition again. A stale event or bad signature returns `401`; an unknown payment returns `404`; an invalid current-state transition returns `409` and is recorded as rejected. Old event timestamps are acknowledged but cannot change a newer payment state.

Allowed changes are `PENDING → SUCCESS`, `PENDING → FAILED`, `FAILED → SUCCESS`, and `SUCCESS → REFUNDED`. Repeated same-state notifications are accepted without a new audit entry. A transition that would regress or otherwise violate the state machine is rejected.

### `GET /payments` — Bearer auth required

Returns a page of transactions. Optional `status` filter accepts `PENDING`, `SUCCESS`, `FAILED`, or `REFUNDED`. Each item includes integer `amount_paise` and decimal `amount_inr` (for example `125000` paise is ₹1,250.00), current state, and UTC timestamps. The response includes pagination totals.

### `GET /payments/{payment_id}` — Bearer auth required

Returns one payment with donor reference, amount in INR/paise, status, and timestamps. Unknown IDs return `404`.

### `GET /webhook-events` — Bearer auth required

Returns processed/rejected event IDs, payment references, received and occurred timestamps, processing outcome, and SHA-256 payload fingerprint. Includes pagination.

### `GET /audit-logs` — Bearer auth required

Returns each payment status change with entity ID, previous/new state, actor, event reference, and UTC timestamp. There are no update/delete routes for audit records; ORM update/delete attempts are blocked. Restrict direct database write access for stronger operational immutability.

The three protected list endpoints return the same pagination envelope. For example, `/webhook-events?page=1&page_size=20` returns:

```json
{
   "items": [{"event_id":"evt_01JABC123","payment_id":"pay_ngo_1001","event_type":"payment.status_changed","processing_status":"PROCESSED","payload_sha256":"<64-character SHA-256>","received_at":"2026-12-18T10:30:01Z","occurred_at":"2026-12-18T10:30:00Z"}],
   "pagination": {"page":1,"page_size":20,"total":1,"pages":1}
}
```

`/audit-logs` items use `entity_type`, `entity_id`, `previous_value`, `new_value`, `actor`, `reference`, and `created_at`. `/payments` uses the same `pagination` object with payment items.

### Common failures

- `401` invalid/missing Bearer token or HMAC, or stale webhook timestamp.
- `409` invalid payment state transition.
- `422` malformed JSON, invalid status, missing timezone, or invalid pagination.
- `503` protected authentication/signature secret is not configured.
- `404` unknown payment ID.

## Sample API requests

The `examples/requests.http` file contains admin GET examples. To create a local demo donor and payment, run `python examples\seed_demo.py` after migrating. Then run the signed sample webhook with:

```powershell
python -m examples.send_webhook --payment-id pay_demo_1001 --status SUCCESS
```

The sender reads `WEBHOOK_SECRET` from `.env`, signs the serialized body bytes, and prints the HTTP response. To call a protected API from PowerShell after setting `$env:API_AUTH_TOKEN` to your configured token:

```powershell
Invoke-RestMethod -Headers @{ Authorization = "Bearer $env:API_AUTH_TOKEN" } http://127.0.0.1:8000/payments
```

Successful payment detail response example:

```json
{
  "id": "pay_demo_1001",
  "donor_id": "<donor UUID>",
  "amount_paise": 125000,
  "currency": "INR",
  "status": "SUCCESS",
  "description": "Rural education donation",
  "created_at": "2026-12-18T10:00:00Z",
  "updated_at": "2026-12-18T10:30:00Z",
   "amount_inr": "1250",
   "amount_inr_display": "₹1,250.00"
}
```

Webhook acknowledgement example:

```json
{"event_id":"evt_01JABC123","status":"processed","duplicate":false,"payment_status":"SUCCESS","message":"Webhook processed"}
```

User-facing dates in this guide use `DD/MM/YYYY` convention where displayed; API timestamps use ISO 8601 UTC for interoperable machine processing.

## Test suite

```powershell
pytest -q
```

The suite exercises valid and invalid signatures, duplicate delivery, timestamp replay rejection, old-event ordering, invalid transitions, audit creation, concurrent duplicate calls, authentication, payment output, pagination, and health.

## GitHub upload

1. Create an empty repository on GitHub.
2. In the VS Code terminal at this project root, run `git init`, `git add .`, and `git commit -m "Build secure NGO payment webhook API"`.
3. Add the repository URL as `origin`, then push the current branch (GitHub displays the exact `git remote add` and `git push` commands for the new repository).
4. Verify `.env` is not staged; it is excluded by `.gitignore`. Keep `.env.example` with placeholder-only values in the repository.