import asyncio
from pathlib import Path

import httpx
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from alembic import command
from app.config import Settings, get_settings
from app.database.models import Conversation, Investigation, Message, User
from app.database.session import create_database_engine, create_session_factory
from app.main import create_app


def test_migration_and_core_repository_round_trip(tmp_path: Path, monkeypatch) -> None:
    database_url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))

    command.upgrade(config, "head")

    engine = create_database_engine(database_url)
    session_factory = create_session_factory(engine)
    with session_factory.begin() as session:
        user = User(
            email="operator@example.test",
            password_hash="test-hash-placeholder",
            display_name="Test Operator",
            role="ADMIN",
        )
        session.add(user)
        session.flush()
        conversation = Conversation(owner_id=user.id, title="Database test")
        session.add(conversation)
        session.flush()
        session.add(
            Message(
                conversation_id=conversation.id,
                role="USER",
                content="Test message",
                message_metadata={"test": True},
            )
        )
        session.add(
            Investigation(
                conversation_id=conversation.id,
                requested_by=user.id,
                query="Test investigation",
                data_mode="SIMULATED",
            )
        )

    with session_factory() as session:
        saved_user = session.scalar(select(User).where(User.email == "operator@example.test"))
        assert saved_user is not None
        assert saved_user.role == "ADMIN"
        assert len(saved_user.conversations[0].messages) == 1
        investigation = session.scalar(select(Investigation))
        assert investigation is not None
        assert investigation.status == "QUEUED"

    engine.dispose()
    get_settings.cache_clear()


def test_health_endpoints_include_request_id_and_database_readiness(
    tmp_path: Path, monkeypatch
) -> None:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'health.db').as_posix()}",
    )
    app = create_app(settings)

    async def get(path: str) -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get(path)

    liveness = asyncio.run(get("/health"))
    readiness = asyncio.run(get("/health/ready"))

    def fail_connection():
        raise SQLAlchemyError("sensitive connection details")

    monkeypatch.setattr(app.state.engine, "connect", fail_connection)
    unavailable = asyncio.run(get("/health/ready"))
    app.state.engine.dispose()

    assert liveness.status_code == 200
    assert liveness.json() == {"status": "ok"}
    assert liveness.headers["x-request-id"]
    assert readiness.status_code == 200
    assert readiness.json() == {"status": "ready", "database": "ok"}
    assert unavailable.status_code == 503
    assert unavailable.json()["error"]["code"] == "DATABASE_UNAVAILABLE"
    assert unavailable.json()["error"]["request_id"] == unavailable.headers["x-request-id"]
    assert "sensitive connection details" not in unavailable.text
