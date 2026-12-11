"""Typed environment configuration for the API and database layer."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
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
    groq_api_key: SecretStr | None = None
    groq_model: str | None = None
    langsmith_tracing: bool = False
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "ai-ecommerce-operations-brain"
    langsmith_endpoint: str | None = None
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection: str = "incident_memory_v1"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimension: int = 384
    temporal_address: str = "localhost:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "ecommerce-investigations"

    @field_validator("qdrant_api_key", mode="before")
    @classmethod
    def blank_optional_qdrant_key(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("groq_api_key", "groq_model", "langsmith_endpoint", mode="before")
    @classmethod
    def blank_optional_groq_settings(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("jwt_private_key", "jwt_public_key", "langsmith_api_key", mode="before")
    @classmethod
    def blank_optional_jwt_keys(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @property
    def secure_auth_cookies(self) -> bool:
        if self.auth_cookie_secure is not None:
            return self.auth_cookie_secure
        return self.app_env not in {"local", "test"}


@lru_cache
def get_settings() -> Settings:
    """Return process settings, cached to keep configuration stable per process."""
    return Settings()
