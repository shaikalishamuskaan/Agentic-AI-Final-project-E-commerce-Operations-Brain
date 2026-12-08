from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import pytest
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy.orm import Session

from alembic import command
from app.auth.security import hash_password
from app.config import Settings, get_settings
from app.database.models import User
from app.main import create_app


@dataclass(frozen=True)
class AuthTestContext:
    app: object
    admin_id: UUID
    analyst_id: UUID
    inactive_id: UUID


@pytest.fixture
def auth_context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[AuthTestContext]:
    database_url = f"sqlite:///{(tmp_path / 'auth.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    alembic = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(alembic, "head")

    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=database_url,
        jwt_signing_key=SecretStr("phase-three-test-signing-key-0123456789abcdef"),
        auth_cookie_secure=False,
    )
    app = create_app(settings)
    factory = app.state.session_factory
    with factory.begin() as session:
        admin = User(
            email="admin@example.test",
            password_hash=hash_password("Admin test password"),
            display_name="Test Admin",
            role="ADMIN",
        )
        analyst = User(
            email="analyst@example.test",
            password_hash=hash_password("Analyst test password"),
            display_name="Test Analyst",
            role="ANALYST",
        )
        inactive = User(
            email="inactive@example.test",
            password_hash=hash_password("Inactive test password"),
            display_name="Inactive User",
            role="OPS_MANAGER",
            is_active=False,
        )
        session.add_all([admin, analyst, inactive])
        session.flush()
        context = AuthTestContext(app, admin.id, analyst.id, inactive.id)

    try:
        yield context
    finally:
        app.state.engine.dispose()
        get_settings.cache_clear()


def session_for(context: AuthTestContext) -> Session:
    return context.app.state.session_factory()
