from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://wealthiq_app@localhost:5432/wealthiq"
    database_auto_migrate: bool = True
    jwt_secret_key: SecretStr
    access_token_expire_minutes: int = 30
    auth_cookie_name: str = "wealthiq_access"
    auth_cookie_secure: bool = True
    auth_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    reminder_scheduler_enabled: bool = True
    reminder_scheduler_interval_seconds: int = 3600
    categorization_review_threshold: Decimal = Decimal("0.55")
    # Optional LLM lookup for unknown brand names. Off by default; only the cleaned
    # merchant name is sent (never amounts, account numbers or person names).
    llm_categorization_enabled: bool = False
    llm_categorization_model: str = "claude-opus-5-5"
    llm_categorization_max_calls_per_batch: int = 10
    anthropic_api_key: SecretStr | None = None
    # Browser push (Web Push with VAPID). Generate a key pair with
    # backend/scripts/generate_vapid_keys.py. Without keys, alerts stay in-app only.
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    vapid_subject: str = "mailto:alerts@wealthiq.invalid"
    # Setu Account Aggregator SANDBOX (FIU). Off unless enabled and all credentials are set.
    setu_aa_enabled: bool = False
    setu_aa_base_url: str = "https://fiu-sandbox.setu.co"
    setu_aa_client_id: str | None = None
    setu_aa_client_secret: SecretStr | None = None
    setu_aa_product_instance_id: str | None = None
    # "headers" sends x-client-id / x-client-secret; "bearer" first fetches a token from
    # SETU_AA_TOKEN_URL. Setu's docs show both styles; use the one your Bridge account lists.
    setu_aa_auth_mode: Literal["headers", "bearer"] = "headers"
    setu_aa_token_url: str | None = None
    setu_aa_redirect_url: str = "http://localhost:5173/"
    setu_aa_timeout_seconds: float = 20.0
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        normalized_secret = secret.lower().replace("_", "-")
        if (
            len(secret) < 32
            or "change-me" in normalized_secret
            or "replace" in normalized_secret
            or "placeholder" in normalized_secret
        ):
            raise ValueError(
                "JWT_SECRET_KEY must be a non-placeholder value of at least 32 characters"
            )
        return value

    @field_validator("access_token_expire_minutes")
    @classmethod
    def validate_token_lifetime(cls, value: int) -> int:
        if not 1 <= value <= 1440:
            raise ValueError("Access token lifetime must be between 1 and 1440 minutes")
        return value

    @field_validator("categorization_review_threshold")
    @classmethod
    def validate_review_threshold(cls, value: Decimal) -> Decimal:
        if not Decimal("0") < value < Decimal("1"):
            raise ValueError("Categorization review threshold must be between 0 and 1")
        return value

    @field_validator("llm_categorization_max_calls_per_batch")
    @classmethod
    def validate_llm_call_limit(cls, value: int) -> int:
        if not 0 <= value <= 100:
            raise ValueError("LLM call limit per batch must be between 0 and 100")
        return value

    @field_validator("reminder_scheduler_interval_seconds")
    @classmethod
    def validate_reminder_interval(cls, value: int) -> int:
        if value < 60:
            raise ValueError("Reminder scheduler interval must be at least 60 seconds")
        return value

    @field_validator("setu_aa_base_url")
    @classmethod
    def validate_setu_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("SETU_AA_BASE_URL must be an https URL")
        return value.rstrip("/")

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("At least one explicit CORS origin must be configured")
        for origin in value:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or parsed.path
                or parsed.query
                or parsed.fragment
                or "*" in parsed.netloc
                or parsed.username is not None
                or parsed.password is not None
            ):
                raise ValueError(f"Invalid CORS origin: {origin}")
        return value

    @model_validator(mode="after")
    def validate_cookie_settings(self) -> "Settings":
        if self.auth_cookie_samesite == "none" and not self.auth_cookie_secure:
            raise ValueError("SameSite=None cookies require AUTH_COOKIE_SECURE=true")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
