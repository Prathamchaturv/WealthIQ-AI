"""Setu AA sandbox adapter, tested against a mocked HTTP transport.

The mocked responses follow the shapes in Setu's public docs. No request leaves the machine.
"""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.routers.providers import setu_provider
from app.core.config import Settings
from app.db.session import SessionLocal
from app.main import app
from app.models import FinancialAccount, Transaction
from app.services.providers.setu import SetuClient, SetuConfigError, SetuSandboxProvider, map_fi_data, missing_settings
from tests.test_planning import register
from tests.test_twin import HEADERS

NOW = datetime.now(timezone.utc).replace(microsecond=0)


def _settings(**overrides) -> Settings:
    values = {
        "jwt_secret_key": "test-only-secret-key-that-is-at-least-32-characters",
        "setu_aa_enabled": True,
        "setu_aa_client_id": "client-id",
        "setu_aa_client_secret": "client-secret",
        "setu_aa_product_instance_id": "product-instance",
    }
    values.update(overrides)
    return Settings(**values)


def _txn(txn_id: str, kind: str, amount: str, days_ago: int, narration: str) -> dict:
    stamp = (NOW - timedelta(days=days_ago)).isoformat().replace("+00:00", "+05:30")
    return {
        "txnId": txn_id,
        "type": kind,
        "mode": "UPI",
        "amount": amount,
        "currentBalance": "0",
        "transactionTimestamp": stamp,
        "valueDate": stamp[:10],
        "narration": narration,
        "reference": "REF" + txn_id,
    }


def fi_session(transactions: list[dict]) -> dict:
    return {
        "id": "session-1",
        "status": "COMPLETED",
        "format": "json",
        "consentId": "consent-1",
        "fips": [
            {
                "fipID": "setu-fip-2",
                "accounts": [
                    {
                        "linkRefNumber": "link-1",
                        "maskedAccNumber": "XXXXXX3468",
                        "FIstatus": "READY",
                        "data": {
                            "account": {
                                "type": "deposit",
                                "maskedAccNumber": "XXXXXX3468",
                                "summary": {"currentBalance": "101666.33", "currency": "INR", "type": "SAVINGS"},
                                "transactions": {"transaction": transactions},
                            }
                        },
                    },
                    {"linkRefNumber": "link-2", "maskedAccNumber": "XXXX9999", "status": "DENIED", "data": None},
                ],
            }
        ],
    }


class FakeSetu:
    """Records requests and answers like Setu's sandbox would."""

    def __init__(self, transactions: list[dict]):
        self.transactions = transactions
        self.consent_status = "PENDING"
        self.session_polls = 0
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.method == "POST" and path == "/consents":
            body = json.loads(request.content)
            assert body["consentDuration"] == {"unit": "MONTH", "value": "6"}
            assert set(body["dataRange"]) == {"from", "to"} and body["vua"]
            return httpx.Response(201, json={"id": "consent-1", "url": "https://fiu-sandbox.setu.co/consents/webview/consent-1", "status": "PENDING"})
        if request.method == "GET" and path == "/consents/consent-1":
            return httpx.Response(200, json={"id": "consent-1", "status": self.consent_status})
        if request.method == "POST" and path == "/consents/consent-1/revoke":
            return httpx.Response(200, json={"status": "REVOKED"})
        if request.method == "POST" and path == "/sessions":
            assert json.loads(request.content)["format"] == "json"
            return httpx.Response(201, json={"id": "session-1", "status": "PENDING", "fips": None})
        if request.method == "GET" and path == "/sessions/session-1":
            self.session_polls += 1
            if self.session_polls == 1:
                return httpx.Response(200, json={"id": "session-1", "status": "PENDING"})
            return httpx.Response(200, json=fi_session(self.transactions))
        return httpx.Response(404, json={"errorCode": "NotFound", "errorMsg": "Unknown path"})


@pytest.fixture
def fake_setu():
    fake = FakeSetu(
        [
            _txn("T1", "CREDIT", "50000.00", 20, "NEFT/SALARY/ACME TECHNOLOGIES"),
            _txn("T2", "DEBIT", "349.00", 10, "UPI/SWIGGY/ORDER 1234"),
            _txn("T3", "DEBIT", "1800.00", 5, "BILLDESK/CITY POWER"),
            {"txnId": "BAD", "type": "DEBIT", "amount": "abc", "transactionTimestamp": NOW.isoformat()},
        ]
    )
    settings = _settings()
    provider = SetuSandboxProvider(
        client_factory=lambda: SetuClient(settings, transport=httpx.MockTransport(fake.handler)),
        poll_attempts=3,
        sleep=lambda _: None,
    )
    app.dependency_overrides[setu_provider] = lambda: provider
    yield fake
    app.dependency_overrides.pop(setu_provider, None)


def test_missing_credentials_are_listed_without_values() -> None:
    assert missing_settings(_settings(setu_aa_enabled=False, setu_aa_client_secret=None)) == [
        "SETU_AA_ENABLED=true",
        "SETU_AA_CLIENT_SECRET",
    ]
    assert missing_settings(_settings(setu_aa_auth_mode="bearer")) == ["SETU_AA_TOKEN_URL"]
    with pytest.raises(SetuConfigError):
        SetuClient(_settings(setu_aa_product_instance_id=None))


def test_mapping_handles_both_documented_shapes() -> None:
    mapped = map_fi_data(fi_session([_txn("A", "DEBIT", "10.50", 1, "UPI/CAFE")]))
    assert mapped.skipped_accounts == 1  # the DENIED account
    [account] = mapped.accounts
    assert account.account.currency == "INR" and account.current_balance == Decimal("101666.33")
    assert account.account.account_type == "savings" and account.masked_number == "XXXXXX3468"
    [row] = account.transactions
    assert row.external_id == "setu:A" and row.direction == "expense" and row.amount == Decimal("10.50")
    assert row.occurred_at.tzinfo is not None and "Sandbox mock data" in row.notes

    webhook = {"fips": [{"fipID": "setu-fip", "accounts": [{"linkRefNumber": "x", "status": "DELIVERED", "data": {"decryptedFI": {"account": {"type": "deposit", "summary": {"currentBalance": "5"}, "transactions": {"transaction": [_txn("B", "CREDIT", "5", 0, "X")]}}}}}]}]}
    assert len(map_fi_data(webhook).accounts[0].transactions) == 1


def test_consent_fetch_import_and_duplicates(client: TestClient, fake_setu: FakeSetu) -> None:
    register(client, "setu@example.com")
    catalog = {p["provider_id"]: p for p in client.get("/api/providers").json()["providers"]}
    assert catalog["setu_aa"]["data_label"] == "Sandbox mock data"

    created = client.post("/api/providers/setu/consents", json={"vua": "9999999999@onemoney"}, headers=HEADERS)
    assert created.status_code == 201, created.text
    connection = created.json()
    assert connection["status"] == "pending" and connection["external_status"] == "PENDING"
    assert connection["consent_url"].startswith("https://fiu-sandbox.setu.co/consents/webview/")
    assert connection["data_label"] == "Sandbox mock data"
    # Credentials travel in headers, never in the body.
    first = fake_setu.requests[0]
    assert first.headers["x-client-id"] == "client-id" and first.headers["x-product-instance-id"] == "product-instance"
    assert b"client-secret" not in first.content

    again = client.post("/api/providers/setu/consents", json={"vua": "9999999999"}, headers=HEADERS)
    assert again.status_code == 409
    assert client.post("/api/providers/setu/consents", json={"vua": "12ab"}, headers=HEADERS).status_code == 422

    refresh = f"/api/providers/connections/{connection['id']}/refresh"
    waiting = client.post(refresh, headers=HEADERS).json()
    assert waiting["imported_count"] == 0 and waiting["connection"]["status"] == "pending"

    fake_setu.consent_status = "ACTIVE"
    synced = client.post(refresh, headers=HEADERS)
    assert synced.status_code == 200, synced.text
    body = synced.json()
    assert body["imported_count"] == 3 and body["duplicate_count"] == 0
    assert body["connection"]["status"] == "active" and body["connection"]["account_count"] == 1
    assert body["connection"]["consent_url"] is None

    with SessionLocal() as db:
        account = db.scalar(select(FinancialAccount).where(FinancialAccount.provider_connection_id.is_not(None)))
        rows = list(db.scalars(select(Transaction).order_by(Transaction.occurred_at)))
    assert account.last_four == "3468" and "Sandbox mock data" in account.institution_name
    assert {row.source for row in rows} == {"setu_sandbox"}
    assert [row.provider_transaction_id for row in rows] == ["setu:T1", "setu:T2", "setu:T3"]
    assert all(row.category_id is not None for row in rows)
    # The app balance matches the sandbox balance.
    accounts = client.get("/api/accounts").json()
    assert Decimal(accounts[0]["current_balance"]) == Decimal("101666.33")

    fake_setu.session_polls = 0
    repeat = client.post(refresh, headers=HEADERS).json()
    assert repeat["imported_count"] == 0 and repeat["duplicate_count"] == 3

    # Generated-data labels follow the data into the Twin and the dashboard.
    assert client.get("/api/twin/safe-to-spend").json()["data"]["is_mostly_demo_data"] is True

    closed = client.post(f"/api/providers/connections/{connection['id']}/disconnect", headers=HEADERS).json()
    assert closed["status"] == "disconnected" and closed["external_status"] == "REVOKED"
    assert client.post(refresh, headers=HEADERS).status_code == 409

    register(client, "setu-other@example.com")
    assert client.post(refresh, headers=HEADERS).status_code == 404


def test_rejected_consent_closes_and_setu_errors_are_reported(client: TestClient, fake_setu: FakeSetu) -> None:
    register(client, "setu-rejected@example.com")
    connection = client.post("/api/providers/setu/consents", json={"vua": "9999999999"}, headers=HEADERS).json()
    fake_setu.consent_status = "REJECTED"
    body = client.post(f"/api/providers/connections/{connection['id']}/refresh", headers=HEADERS).json()
    assert body["connection"]["status"] == "disconnected" and body["imported_count"] == 0

    fake_setu.handler = lambda request: httpx.Response(400, json={"errorCode": "InvalidRequest", "errorMsg": "Consent has expired"})
    failed = client.post("/api/providers/setu/consents", json={"vua": "9999999999"}, headers=HEADERS)
    assert failed.status_code == 502
    assert "InvalidRequest" in failed.json()["detail"] and "client-secret" not in failed.text


def test_unconfigured_setu_is_refused_clearly(client: TestClient) -> None:
    register(client, "setu-off@example.com")
    catalog = {p["provider_id"]: p for p in client.get("/api/providers").json()["providers"]}
    assert catalog["setu_aa"]["available"] is False
    assert "SETU_AA_CLIENT_ID" in catalog["setu_aa"]["missing_settings"]
    response = client.post("/api/providers/setu/consents", json={"vua": "9999999999"}, headers=HEADERS)
    assert response.status_code == 409 and "not configured" in response.json()["detail"]
