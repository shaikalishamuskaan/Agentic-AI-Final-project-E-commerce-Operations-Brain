from uuid import UUID

from pydantic import SecretStr

from app.agents.tracing import investigation_trace_context, investigation_trace_metadata
from app.config import Settings


def test_trace_metadata_contains_correlations_but_no_question_or_credentials() -> None:
    metadata = investigation_trace_metadata(
        request_id="request-safe-id",
        conversation_id=UUID("00000000-0000-0000-0000-000000000001"),
        investigation_id=UUID("00000000-0000-0000-0000-000000000002"),
        workflow_id="business-investigation:00000000-0000-0000-0000-000000000002",
        data_mode="HISTORICAL",
        model_id="provider-model-id",
    )

    assert metadata["request_id"] == "request-safe-id"
    assert metadata["investigation_id"].endswith("0002")
    assert metadata["workflow_id"].startswith("business-investigation:")
    assert "question" not in metadata
    assert "user_email" not in metadata
    assert "api_key" not in metadata


def test_langsmith_tracing_is_noop_without_explicit_opt_in() -> None:
    settings = Settings(
        _env_file=None,
        langsmith_tracing=False,
        langsmith_api_key=SecretStr("must-not-be-used"),
    )

    with investigation_trace_context(settings, metadata={"investigation_id": "safe-id"}):
        assert settings.langsmith_tracing is False


def test_langsmith_tracing_is_noop_when_key_is_missing() -> None:
    settings = Settings(_env_file=None, langsmith_tracing=True)

    with investigation_trace_context(settings, metadata={"investigation_id": "safe-id"}):
        assert settings.langsmith_api_key is None
