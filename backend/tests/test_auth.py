from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.session import SessionLocal
from app.models import FinancialAccount, Transaction, User

FRONTEND_ORIGIN = "http://localhost:5173"


def registration_payload(
    email: str = "Aditi.Kumar@example.com",
    password: str = "correct-horse-battery-staple",
) -> dict[str, str]:
    return {
        "full_name": "  Aditi   Kumar  ",
        "email": email,
        "password": password,
    }


def test_registration_sets_http_only_cookie_and_me_returns_public_user(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/auth/register",
        json=registration_payload(),
        headers={"Origin": FRONTEND_ORIGIN},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "aditi.kumar@example.com"
    assert body["full_name"] == "Aditi Kumar"
    assert "hashed_password" not in body
    assert "password" not in body

    cookie = response.headers["set-cookie"]
    assert "wealthiq_access=" in cookie
    assert "httponly" in cookie.lower()
    assert "samesite=lax" in cookie.lower()
    assert "secure" not in cookie.lower()

    me_response = client.get("/api/auth/me")
    assert me_response.status_code == 200
    assert me_response.json() == body

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == body["email"]))
        assert user is not None
        assert user.hashed_password != registration_payload()["password"]
        assert user.hashed_password.startswith("$argon2id$")


def test_registration_rejects_duplicate_email_case_insensitively(
    client: TestClient,
) -> None:
    first = client.post(
        "/api/auth/register",
        json=registration_payload(),
        headers={"Origin": FRONTEND_ORIGIN},
    )
    duplicate = client.post(
        "/api/auth/register",
        json=registration_payload(email="ADITI.KUMAR@EXAMPLE.COM"),
        headers={"Origin": FRONTEND_ORIGIN},
    )

    assert first.status_code == 201
    assert duplicate.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {"full_name": "Aditi", "email": "not-an-email", "password": "long-enough-password"},
        {"full_name": "Aditi", "email": "aditi@example.com", "password": "short"},
        {"full_name": "   ", "email": "aditi@example.com", "password": "long-enough-password"},
    ],
)
def test_registration_validates_input(
    client: TestClient, payload: dict[str, str]
) -> None:
    response = client.post(
        "/api/auth/register",
        json=payload,
        headers={"Origin": FRONTEND_ORIGIN},
    )

    assert response.status_code == 422


def test_login_uses_generic_error_for_unknown_email_and_bad_password(
    client: TestClient,
) -> None:
    client.post(
        "/api/auth/register",
        json=registration_payload(),
        headers={"Origin": FRONTEND_ORIGIN},
    )
    client.cookies.clear()

    wrong_password = client.post(
        "/api/auth/login",
        json={"email": "aditi.kumar@example.com", "password": "incorrect-password"},
        headers={"Origin": FRONTEND_ORIGIN},
    )
    unknown_email = client.post(
        "/api/auth/login",
        json={"email": "unknown@example.com", "password": "incorrect-password"},
        headers={"Origin": FRONTEND_ORIGIN},
    )

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_login_authenticates_and_logout_revokes_existing_token(
    client: TestClient,
) -> None:
    client.post(
        "/api/auth/register",
        json=registration_payload(),
        headers={"Origin": FRONTEND_ORIGIN},
    )
    client.cookies.clear()
    login_response = client.post(
        "/api/auth/login",
        json={
            "email": "ADITI.KUMAR@EXAMPLE.COM",
            "password": registration_payload()["password"],
        },
        headers={"Origin": FRONTEND_ORIGIN},
    )

    assert login_response.status_code == 200
    old_token = client.cookies.get("wealthiq_access")
    assert old_token
    assert client.get("/api/auth/me").status_code == 200

    logout_response = client.post(
        "/api/auth/logout",
        headers={"Origin": FRONTEND_ORIGIN},
    )
    assert logout_response.status_code == 204
    assert client.cookies.get("wealthiq_access") is None

    client.cookies.set("wealthiq_access", old_token)
    assert client.get("/api/auth/me").status_code == 401


def test_current_user_endpoint_requires_authentication(client: TestClient) -> None:
    response = client.get("/api/auth/me")

    assert response.status_code == 401


def test_mutating_auth_route_rejects_untrusted_browser_origin(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/auth/register",
        json=registration_payload(),
        headers={"Origin": "https://attacker.example"},
    )

    assert response.status_code == 403


def test_database_rejects_cross_user_account_references(
    client: TestClient,
) -> None:
    with SessionLocal() as db:
        owner = User(
            email="owner@example.com",
            full_name="Owner",
            hashed_password="not-used-in-this-test",
        )
        other_user = User(
            email="other@example.com",
            full_name="Other User",
            hashed_password="not-used-in-this-test",
        )
        db.add_all([owner, other_user])
        db.commit()
        db.refresh(owner)
        db.refresh(other_user)

        account = FinancialAccount(
            user_id=owner.id,
            display_name="Owner checking",
            institution_name="Demo Bank",
            account_type="savings",
            currency="INR",
            opening_balance=1000,
        )
        db.add(account)
        db.commit()
        db.refresh(account)

        db.add(
            Transaction(
                user_id=other_user.id,
                financial_account_id=account.id,
                amount=100,
                currency="INR",
                direction="expense",
                description="Cross-user reference",
                occurred_at=datetime.now(timezone.utc),
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
