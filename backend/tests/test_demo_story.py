from datetime import datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import FinancialAccount, Transaction
from app.services.demo_story import DEMO_INVOICE, SOURCE
from app.services.twin.report import percent_text
from tests.test_categorization import categorize, user_id_for
from tests.test_planning import register
from tests.test_twin import HEADERS


def _afford(client: TestClient, amount: Decimal | str) -> dict:
    response = client.post("/api/twin/afford", json={"item_name": "Laptop", "amount": str(amount)}, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def test_freelancer_story_plays_out_end_to_end(client: TestClient) -> None:
    register(client, "freelancer@example.com")
    loaded = client.post("/api/demo-data?scenario=freelancer", headers=HEADERS)
    assert loaded.status_code == 201, loaded.text
    body = loaded.json()
    assert body["account_count"] == 1 and body["goal_count"] == 2 and body["bill_count"] == 4

    user_id = user_id_for("freelancer@example.com")
    with SessionLocal() as db:
        sources = set(db.scalars(select(Transaction.source).where(Transaction.user_id == user_id)))
        institution = db.scalar(select(FinancialAccount.institution_name).where(FinancialAccount.user_id == user_id))
    assert sources == {SOURCE}  # every row is labelled as generated demo data
    assert "generated" in institution

    # 1. Unclear payments wait in the Review queue.
    assert client.get("/api/categorization/review").json()["total"] >= 5
    # 2. Insights find the food-delivery leak and the Netflix price rise.
    kinds = {item["insight_type"] for item in client.get("/api/insights").json()}
    assert {"money_leak", "subscription_price_increase"} <= kinds
    # 3. The looming insurance premium raises a shortfall alert ...
    titles = [item["title"] for item in client.get("/api/notifications").json()["items"]]
    assert any(title.startswith("Possible INR shortfall") for title in titles)
    # ... the laptop has to wait, and no surplus is suggested while the risk lasts.
    assert _afford(client, "65000")["verdict"] != "yes"
    held = client.post("/api/surplus/suggestions", headers=HEADERS).json()
    assert held["status"] == "none" and held["explanation"].startswith("Hold off")

    # 4. The presenter adds the client payment that just arrived.
    account_id = client.get("/api/accounts").json()[0]["id"]
    added = client.post(
        "/api/transactions",
        json={
            "account_id": account_id,
            "amount": str(DEMO_INVOICE["amount"]),
            "direction": "income",
            "description": DEMO_INVOICE["description"],
            "occurred_at": datetime.now(timezone.utc).isoformat(),
        },
        headers=HEADERS,
    )
    assert added.status_code == 201, added.text
    assert added.json()["category_name"] == "Freelance Income"

    surplus = client.post("/api/surplus/suggestions", headers=HEADERS).json()
    assert surplus["status"] == "suggested"
    amount = Decimal(surplus["surplus_amount"])
    assert amount > 0
    assert {item["goal_name"] for item in surplus["items"]} == {"Emergency fund", "New laptop"}
    # The surplus never exceeds what "Can I afford this?" would allow today.
    assert _afford(client, amount)["verdict"] == "yes"


def test_freelancer_story_loads_only_once(client: TestClient) -> None:
    register(client, "freelancer-twice@example.com")
    assert client.post("/api/demo-data?scenario=freelancer", headers=HEADERS).status_code == 201
    assert client.post("/api/demo-data?scenario=freelancer", headers=HEADERS).status_code == 409
    assert client.post("/api/demo-data", headers=HEADERS).status_code == 409
    assert client.post("/api/demo-data?scenario=unknown", headers=HEADERS).status_code == 422


def test_own_account_transfers_and_invoice_numbers_are_recognised() -> None:
    transfer = categorize("IMPS/SELF TRANSFER/to own savings a/c XX4821")
    assert (transfer.name, transfer.source) == ("Transfers", "keyword")
    assert categorize("NEFT CR OWN A/C SWEEP", direction="income").name == "Transfers"
    invoice = categorize("NEFT CR BRIGHTPATH MEDIA INV-2091", direction="income")
    assert (invoice.name, invoice.source) == ("Freelance Income", "keyword")
    # 'inv' is an income keyword only; it does not touch expenses.
    assert categorize("POS 1234 INV TRADERS", direction="expense").source != "keyword"


def test_percentages_next_to_a_limit_are_not_rounded_into_it() -> None:
    assert percent_text(0.052) == "5.2%"
    assert percent_text(0.05) == "5%"
    assert percent_text(0.104) == "10.4%"
    assert percent_text(0.23) == "23%"
