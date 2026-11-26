import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_rejects_placeholder_jwt_secret_from_env_example() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            database_url="sqlite://",
            jwt_secret_key="CHANGE_ME_WITH_A_RANDOM_SECRET_OF_AT_LEAST_32_CHARACTERS",
        )


def test_settings_rejects_wildcard_cors_origin_with_cookie_auth() -> None:
    with pytest.raises(ValidationError, match="Invalid CORS origin"):
        Settings(
            database_url="sqlite://",
            jwt_secret_key="test-only-secret-key-that-is-at-least-32-characters",
            cors_origins=["http://*"],
        )
