"""Typed environment configuration for the API and database layer."""

from functools import lru_cache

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


@lru_cache
def get_settings() -> Settings:
    """Return process settings, cached to keep configuration stable per process."""
    return Settings()
