import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import MerchantLLMCache, User
from app.services.categorization import pipeline
from app.services.categorization.cleaner import clean_narration, clean_transaction
from app.services.categorization.knowledge import default_knowledge
from app.services.categorization.llm_fallback import LLMCategoryLookup, sanitize_merchant_name
from app.services.categorization.model import base_model
from app.services.categorization.pipeline import Categorizer, categorize_cleaned
from tests.test_planning import FRONTEND_ORIGIN, create_account, create_transaction, register

HEADERS = {"Origin": FRONTEND_ORIGIN}


def categorize(narration: str, direction: str = "expense", merchant: str | None = None):
    knowledge = default_knowledge()
    cleaned = clean_transaction(merchant, narration, protected_tokens=knowledge.protected_tokens)
    return categorize_cleaned(
        cleaned, direction, knowledge=knowledge, model=base_model(), threshold=Decimal("0.55")
    )


def categories_by_name(client: TestClient, category_type: str = "expense") -> dict[str, dict]:
    return {
        item["name"]: item
        for item in client.get(f"/api/categories?category_type={category_type}").json()
    }


def user_id_for(email: str):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.email == email))


# ---------------------------------------------------------------- cleaner


@pytest.mark.parametrize(
    ("narration", "name", "channel"),
    [
        ("UPI/330112345678/SWIGGY/swiggy@icici/Payment from Ph", "swiggy", "upi"),
        ("UPI-SWIGGY-swiggy@icici-ICIC0001234-330112345678-Dinner", "swiggy", "upi"),
        ("POS 4XXXXXXX1234 DMART AVENUE SUPERMARKETS PUNE", "dmart avenue supermarkets", "pos"),
        ("NEFT-HDFC0000123-ACME TECHNOLOGIES PVT LTD-SALARY NOV", "acme technologies pvt ltd", "neft"),
        ("MMT/IMPS/990324225998/for groceries/Arjun/SBIN", "arjun", "imps"),
    ],
)
def test_cleaner_extracts_payee_from_common_bank_formats(narration, name, channel) -> None:
    cleaned = clean_narration(narration)
    assert cleaned.name == name
    assert cleaned.channel == channel
    assert not any(character.isdigit() for character in cleaned.name)


def test_cleaner_keeps_multi_word_remarks_out_of_the_payee_name() -> None:
    cleaned = clean_narration("UPI/330112345678/house rent/rahul.s@okaxis/AXIS")
    assert cleaned.remark == "house rent"
    assert cleaned.counterparty_key == "rahul"


# ---------------------------------------------------------------- knowledge layers


@pytest.mark.parametrize(
    ("narration", "category"),
    [
        ("UPI/330112345678/SWIGGY/swiggy@icici", "Food & Dining"),
        ("POS 4XXXXXXX1234 BIGBASKE BANGALORE", "Groceries"),  # truncated alias
        ("UPI-NETFLIXCOM-netflix@hdfcbank-HDFC0000001-1234", "Subscriptions"),  # compact
        ("ACH D- TP ACH ZERODHA BROKING-87654321", "Investments"),
    ],
)
def test_dictionary_matches_exact_truncated_and_compact_names(narration, category) -> None:
    prediction = categorize(narration)
    assert prediction.name == category
    assert prediction.source == "dictionary"
    assert prediction.needs_review is False


def test_generic_words_do_not_match_brands() -> None:
    water_park = categorize("POS 4XXXXXXX1234 GANGA WATER PARK NASHIK")
    assert water_park.name != "Transportation"
    bounced = categorize("CHQ BOUNCE CHGS 12345", direction="expense")
    assert bounced.name == "Other"
    assert bounced.source == "keyword"


def test_local_shop_words_categorize_unknown_shops() -> None:
    kirana = categorize("POS 4XXXXXXX1234 SHREE GANESH KIRANA PUNE")
    assert (kirana.name, kirana.source) == ("Groceries", "local_shop")
    assert "kirana" in kirana.reason
    truncated = categorize("UPI/330112345678/SAGAR VEGETABL/sagarveg@ybl")
    assert truncated.name == "Groceries"


def test_salary_keyword_in_remark_beats_company_name() -> None:
    prediction = categorize(
        "NEFT CR-HDFC0000001-SUNRISE CONSULTING PVT LTD-SALARY NOV", direction="income"
    )
    assert (prediction.name, prediction.source) == ("Salary", "keyword")


def test_person_rule_sends_people_to_friends_and_family_and_rent_to_housing() -> None:
    friend = categorize("UPI/330112345678/RAHUL SHARMA/rahul.sharma@okaxis/dinner")
    assert friend.name == "Friends & Family"
    assert friend.is_person is True
    rent = categorize("UPI/330112345678/house rent/rahul.s@okaxis/AXIS")
    assert rent.name == "Housing"
    assert "rent" in rent.reason


def test_unknown_text_is_sent_to_review_with_a_reason() -> None:
    prediction = categorize("zxqv qwkj")
    assert prediction.needs_review is True
    assert prediction.confidence < Decimal("0.55")
    assert prediction.reason.startswith("Needs review")


# ---------------------------------------------------------------- API: explanations and review


def test_transactions_record_why_they_were_categorized(client: TestClient) -> None:
    register(client, "explain@example.com")
    account = create_account(client)
    transaction = create_transaction(
        client,
        account["id"],
        description="UPI/330112345678/SWIGGY/swiggy@icici/Payment",
        merchant=None,
        amount="320.00",
    )
    assert transaction["category_name"] == "Food & Dining"
    assert "Swiggy" in transaction["categorization_reason"]
    assert transaction["needs_review"] is False
    assert transaction["counterparty_key"] == "swiggy"

    fetched = client.get(f"/api/transactions/{transaction['id']}").json()
    assert fetched["categorization_reason"] == transaction["categorization_reason"]

    suggestion = client.post(
        "/api/categorization/predict",
        json={"description": "POS 4XXXXXXX1234 SHREE GANESH KIRANA PUNE", "merchant": None, "direction": "expense"},
        headers=HEADERS,
    ).json()
    assert suggestion["category_name"] == "Groceries"
    assert suggestion["source"] == "local_shop"
    assert "kirana" in suggestion["reason"]


def test_review_queue_filter_and_resolve_with_remember(client: TestClient) -> None:
    register(client, "review@example.com")
    account = create_account(client)
    first = create_transaction(
        client, account["id"], description="ZXQV QWKJ 4471", merchant=None, amount="99.00"
    )
    second = create_transaction(
        client,
        account["id"],
        description="ZXQV QWKJ 9902",
        merchant=None,
        amount="149.00",
        occurred_at=datetime.now(timezone.utc) + timedelta(seconds=1),
    )
    confident = create_transaction(
        client, account["id"], description="UPI/1/SWIGGY/swiggy@icici", merchant=None, amount="200.00"
    )
    assert first["needs_review"] is True and second["needs_review"] is True
    assert confident["needs_review"] is False

    queue = client.get("/api/categorization/review").json()
    assert queue["total"] == 2
    assert queue["group_total"] == 1  # same payee: one decision covers both
    assert Decimal(queue["threshold"]) == Decimal("0.55")
    assert queue["items"][0]["group_size"] == 2
    assert queue["items"][0]["transaction"]["id"] in {first["id"], second["id"]}

    filtered = client.get("/api/transactions?needs_review=true").json()
    assert {item["id"] for item in filtered["items"]} == {first["id"], second["id"]}

    shopping = categories_by_name(client)["Shopping"]
    resolved = client.post(
        f"/api/categorization/review/{first['id']}/resolve",
        json={"category_id": shopping["id"], "remember": True},
        headers=HEADERS,
    )
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["transaction"]["categorization_source"] == "manual"
    assert body["transaction"]["needs_review"] is False
    assert body["also_updated"] == 1

    remembered = client.get(f"/api/transactions/{second['id']}").json()
    assert remembered["category_name"] == "Shopping"
    assert remembered["categorization_source"] == "correction"
    assert remembered["needs_review"] is False
    assert client.get("/api/categorization/review").json()["total"] == 0

    # A new transaction with a different reference number is learned too.
    later = create_transaction(
        client,
        account["id"],
        description="ZXQV QWKJ 5555",
        merchant=None,
        amount="75.00",
        occurred_at=datetime.now(timezone.utc) + timedelta(seconds=2),
    )
    assert later["category_name"] == "Shopping"
    assert later["categorization_source"] == "correction"


def test_review_resolution_rejects_wrong_direction_and_other_users(client: TestClient) -> None:
    register(client, "review-owner@example.com")
    account = create_account(client)
    pending = create_transaction(
        client, account["id"], description="ZXQV QWKJ", merchant=None, amount="10.00"
    )
    salary = categories_by_name(client, "income")["Salary"]
    wrong = client.post(
        f"/api/categorization/review/{pending['id']}/resolve",
        json={"category_id": salary["id"]},
        headers=HEADERS,
    )
    assert wrong.status_code == 422

    client.post("/api/auth/logout", headers=HEADERS)
    register(client, "review-intruder@example.com")
    assert client.get("/api/categorization/review").json()["total"] == 0
    own_category = categories_by_name(client)["Shopping"]
    stolen = client.post(
        f"/api/categorization/review/{pending['id']}/resolve",
        json={"category_id": own_category["id"]},
        headers=HEADERS,
    )
    assert stolen.status_code == 404


# ---------------------------------------------------------------- people


def test_person_tag_recategorizes_and_is_remembered_per_user(client: TestClient) -> None:
    register(client, "people@example.com")
    account = create_account(client)
    narration = "UPI/330112345678/SUNITA DEVI/sunita.devi@okaxis/payment"
    first = create_transaction(client, account["id"], description=narration, merchant=None, amount="3000.00")
    assert first["category_name"] == "Friends & Family"

    create_transaction(client, account["id"], description="ZXQV QWKJ", merchant=None, amount="5.00")
    people = client.get("/api/people").json()
    assert [item["counterparty_key"] for item in people["suggestions"]] == ["sunita devi"]

    tagged = client.post(
        "/api/people/tags",
        json={"counterparty_key": "Sunita Devi", "relationship": "maid"},
        headers=HEADERS,
    )
    assert tagged.status_code == 200, tagged.text
    assert tagged.json()["updated_count"] == 1
    assert tagged.json()["tag"]["relationship"] == "maid"

    recategorized = client.get(f"/api/transactions/{first['id']}").json()
    assert recategorized["category_name"] == "Housing"
    assert recategorized["categorization_source"] == "person_tag"
    assert "Sunita Devi" in recategorized["categorization_reason"]

    later = create_transaction(
        client,
        account["id"],
        description="UPI/998877665544/SUNITA DEVI/sunita.devi@okaxis/June",
        merchant=None,
        amount="3000.00",
        occurred_at=datetime.now(timezone.utc) + timedelta(seconds=1),
    )
    assert (later["category_name"], later["categorization_source"]) == ("Housing", "person_tag")
    people = client.get("/api/people").json()
    assert people["suggestions"] == []
    assert people["tagged"][0]["display_name"] == "Sunita Devi"

    client.post("/api/auth/logout", headers=HEADERS)
    register(client, "people-other@example.com")
    other_account = create_account(client)
    other = create_transaction(client, other_account["id"], description=narration, merchant=None, amount="50.00")
    assert other["category_name"] == "Friends & Family"
    assert client.get("/api/people").json()["tagged"] == []
    tag_id = people["tagged"][0]["id"]
    assert client.delete(f"/api/people/tags/{tag_id}", headers=HEADERS).status_code == 404


# ---------------------------------------------------------------- LLM fallback


class FakeMessages:
    def __init__(self, category: str):
        self.category = category
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text=json.dumps({"category": self.category}))],
        )


def fake_client(category: str):
    messages = FakeMessages(category)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def test_llm_is_off_by_default(client: TestClient) -> None:
    register(client, "llm-off@example.com")
    fake, messages = fake_client("Shopping")
    with SessionLocal() as db:
        categorizer = Categorizer(db, user_id=user_id_for("llm-off@example.com"), llm_client=fake)
        prediction = categorizer.predict(None, "ZXQV QWKJ", "expense")
    assert get_settings().llm_categorization_enabled is False
    assert prediction.source != "llm"
    assert messages.calls == []


def test_llm_fallback_is_cached_and_never_sends_numbers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    register(client, "llm-on@example.com")
    enabled = get_settings().model_copy(update={"llm_categorization_enabled": True})
    monkeypatch.setattr(pipeline, "get_settings", lambda: enabled)
    fake, messages = fake_client("Shopping")
    user_id = user_id_for("llm-on@example.com")
    narration = "POS 4XXXXXXX1234 ZXQVORIUM 5521 MUMBAI"
    with SessionLocal() as db:
        categorizer = Categorizer(db, user_id=user_id, llm_client=fake)
        first = categorizer.predict(None, narration, "expense")
        second = Categorizer(db, user_id=user_id, llm_client=fake).predict(None, narration, "expense")
        cached = db.scalars(select(MerchantLLMCache).where(MerchantLLMCache.user_id == user_id)).all()
    assert (first.name, first.source) == ("Shopping", "llm")
    assert second.source == "llm"
    assert len(messages.calls) == 1
    assert len(cached) == 1
    payload = json.dumps(messages.calls[0]["messages"])
    assert not any(character.isdigit() for character in payload.split("Merchant name:")[1])
    assert "4XXX" not in payload and "1234" not in payload
    assert messages.calls[0]["fallbacks"] == "default"


def test_llm_is_not_asked_about_people() -> None:
    fake, messages = fake_client("Shopping")
    lookup = LLMCategoryLookup(model="test", api_key=None, max_calls=5, client=fake)
    knowledge = default_knowledge()
    cleaned = clean_narration("UPI/330112345678/QWERTY ASDF/qwerty.asdf@okaxis")
    prediction = categorize_cleaned(
        cleaned,
        "expense",
        knowledge=knowledge,
        model=base_model(),
        threshold=Decimal("0.99"),
        llm=lambda payee, direction: lookup.lookup(payee, direction, ["Shopping"]),
    )
    assert prediction.source != "llm"
    assert messages.calls == []


def test_sanitize_merchant_name_strips_identifiers() -> None:
    assert sanitize_merchant_name("ZXQVORIUM 5521 A/C 0012345678") == "ZXQVORIUM A C"


# ---------------------------------------------------------------- Phase 2: faster review and accuracy


def test_review_queue_groups_by_payee_and_offers_alternatives(client: TestClient) -> None:
    register(client, "grouped@example.com")
    account = create_account(client)
    for index in range(3):
        create_transaction(
            client,
            account["id"],
            description=f"ZXQV QWKJ {1000 + index}",
            merchant=None,
            amount="10.00",
            occurred_at=datetime.now(timezone.utc) + timedelta(seconds=index),
        )
    create_transaction(client, account["id"], description="QWPL MNBV", merchant=None, amount="20.00")

    grouped = client.get("/api/categorization/review").json()
    assert grouped["total"] == 4
    assert grouped["group_total"] == 2
    sizes = sorted(item["group_size"] for item in grouped["items"])
    assert sizes == [1, 3]
    for item in grouped["items"]:
        names = [choice["category_name"] for choice in item["alternatives"]]
        assert item["transaction"]["category_name"] not in names
        assert all(choice["category_id"] for choice in item["alternatives"])

    flat = client.get("/api/categorization/review?grouped=false").json()
    assert flat["group_total"] == 4 and len(flat["items"]) == 4


def test_accept_guesses_confirms_and_records_agreement(client: TestClient) -> None:
    register(client, "accept@example.com")
    account = create_account(client)
    first = create_transaction(client, account["id"], description="ZXQV QWKJ 1", merchant=None, amount="10.00")
    create_transaction(
        client,
        account["id"],
        description="ZXQV QWKJ 2",
        merchant=None,
        amount="11.00",
        occurred_at=datetime.now(timezone.utc) + timedelta(seconds=1),
    )
    accepted = client.post(
        "/api/categorization/review/accept",
        json={"transaction_ids": [first["id"]]},
        headers=HEADERS,
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json() == {"accepted": 1, "skipped": 0, "also_updated": 1}
    confirmed = client.get(f"/api/transactions/{first['id']}").json()
    assert confirmed["categorization_source"] == "manual"
    assert confirmed["categorization_reason"] == "You confirmed this category."
    assert confirmed["category_name"] == first["category_name"]
    assert client.get("/api/categorization/review").json()["total"] == 0

    accuracy = client.get("/api/categorization/accuracy").json()
    assert accuracy["review"]["checked"] == 1  # the remembered one was not checked
    assert accuracy["review"]["agreed"] == 1
    assert accuracy["review"]["low_sample"] is True


def test_accuracy_counts_reviews_edits_and_spot_checks_per_user(client: TestClient) -> None:
    register(client, "accuracy@example.com")
    account = create_account(client)
    categories = categories_by_name(client)
    swiggy = create_transaction(client, account["id"], description="UPI/1/SWIGGY/swiggy@icici", merchant=None, amount="200.00")
    kirana = create_transaction(
        client, account["id"], description="POS 4XXXXXXX1234 SHREE GANESH KIRANA PUNE", merchant=None, amount="90.00"
    )
    unknown = create_transaction(client, account["id"], description="ZXQV QWKJ", merchant=None, amount="5.00")

    # A spot check that agrees, and an edit that disagrees.
    sample = client.get("/api/categorization/spot-check?size=10").json()
    assert {item["transaction"]["id"] for item in sample["items"]} == {swiggy["id"], kirana["id"]}
    agree = client.post(
        "/api/categorization/review/accept",
        json={"transaction_ids": [swiggy["id"]], "context": "spot_check"},
        headers=HEADERS,
    )
    assert agree.status_code == 200
    edited = client.patch(
        f"/api/transactions/{kirana['id']}",
        json={"category_id": categories["Shopping"]["id"]},
        headers=HEADERS,
    )
    assert edited.status_code == 200
    client.post(
        f"/api/categorization/review/{unknown['id']}/resolve",
        json={"category_id": categories["Healthcare"]["id"]},
        headers=HEADERS,
    )

    report = client.get("/api/categorization/accuracy").json()
    assert report["spot_check"] == {
        "checked": 1, "agreed": 1, "rate": 1.0,
        "interval_low": report["spot_check"]["interval_low"],
        "interval_high": 1.0, "low_sample": True,
    }
    assert 0 < report["spot_check"]["interval_low"] < 0.5  # one check proves little
    assert (report["edits"]["checked"], report["edits"]["agreed"]) == (1, 0)
    assert report["review"]["checked"] == 1
    assert {"predicted": "Groceries", "chosen": "Shopping", "count": 1} in report["confusions"]
    assert report["coverage"]["total_transactions"] == 3
    assert report["coverage"]["manual"] == 3
    assert report["coverage"]["needs_review"] == 0
    sources = {row["source"]: row["checked"] for row in report["by_source"]}
    assert sources["dictionary"] == 1 and sources["local_shop"] == 1
    assert "benchmarks" in report

    # Checked transactions are not offered again.
    assert client.get("/api/categorization/spot-check").json()["items"] == []

    client.post("/api/auth/logout", headers=HEADERS)
    register(client, "accuracy-other@example.com")
    other = client.get("/api/categorization/accuracy").json()
    assert other["coverage"]["total_transactions"] == 0
    assert other["spot_check"]["checked"] == 0 and other["spot_check"]["rate"] is None
    stolen = client.post(
        "/api/categorization/review/accept",
        json={"transaction_ids": [swiggy["id"]]},
        headers=HEADERS,
    )
    assert stolen.json() == {"accepted": 0, "skipped": 1, "also_updated": 0}


def test_wilson_interval_is_honest_for_small_samples() -> None:
    from app.services.categorization.feedback import wilson_interval

    assert wilson_interval(0, 0) is None
    low, high = wilson_interval(10, 10)
    assert high == 1.0 and 0.69 < low < 0.73
    low, high = wilson_interval(190, 200)
    assert 0.90 < low < 0.95 < high < 0.98
