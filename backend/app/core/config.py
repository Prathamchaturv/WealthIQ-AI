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

    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'wealthiq.db').as_posix()}"
    jwt_secret_key: SecretStr
    access_token_expire_minutes: int = 30
    auth_cookie_name: str = "wealthiq_access"
    auth_cookie_secure: bool = True
    auth_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    reminder_scheduler_enabled: bool = True
    reminder_scheduler_interval_seconds: int = 3600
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

    @field_validator("reminder_scheduler_interval_seconds")
    @classmethod
    def validate_reminder_interval(cls, value: int) -> int:
        if value < 60:
            raise ValueError("Reminder scheduler interval must be at least 60 seconds")
        return value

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
