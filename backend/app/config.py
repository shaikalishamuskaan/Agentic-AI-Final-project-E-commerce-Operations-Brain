"""Typed environment configuration for the API and database layer."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    database_url: str = (
        "postgresql+psycopg://app_user:local-development-only@localhost:5432/ecommerce_ops"
    )
    jwt_private_key: SecretStr | None = None
    jwt_public_key: SecretStr | None = None
    jwt_algorithm: Literal["RS256"] = "RS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    auth_cookie_secure: bool | None = None
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: SecretStr | None = None
    bootstrap_admin_display_name: str | None = None

    @property
    def secure_auth_cookies(self) -> bool:
        if self.auth_cookie_secure is not None:
            return self.auth_cookie_secure
        return self.app_env not in {"local", "test"}


@lru_cache
def get_settings() -> Settings:
    """Return process settings, cached to keep configuration stable per process."""
    return Settings()
