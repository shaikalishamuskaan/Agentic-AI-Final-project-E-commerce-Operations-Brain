import asyncio
from datetime import UTC, date, datetime
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError
from qdrant_client import QdrantClient
from qdrant_client.models import ScoredPoint

from app.agents.contracts import InvestigationRequest
from app.database.models import User
from app.database.models.memory import Incident, IncidentLearningDocument, IncidentOutcome
from app.memory import api as memory_api
from app.memory import embeddings, retrieval, service
from app.memory.qdrant import (
    deterministic_point_id,
    ensure_collection,
    search_points,
    upsert_learning_document,
)


class _FakeModel:
    def get_embedding_dimension(self) -> int:
        return 384

    def encode(self, _text: str, **_kwargs):
        return [0.25] * 384


def test_embeddings_check_model_dimension(monkeypatch: pytest.MonkeyPatch, auth_context) -> None:
    monkeypatch.setattr(embeddings, "_load_model", lambda _model_name: _FakeModel())
    vector = embeddings.embed_text("A previous delivery incident", auth_context.app.state.settings)
    assert len(vector) == 384
    assert vector[0] == 0.25


def test_incident_is_persisted_even_when_qdrant_indexing_fails(
    auth_context, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(*_args, **_kwargs):
        raise TimeoutError("test outage")

    monkeypatch.setattr(service, "index_learning_document", unavailable)
    payload = service.IncidentLearningInput(
        requested_by=auth_context.admin_id,
        title="Late delivery review pattern",
        summary="Several reviews were low after late delivery.",
        domains=["SUPPORT"],
        root_cause_classification="UNKNOWN",
        record_origins=["HISTORICAL"],
        period_start=date(2024, 1, 1),
        period_end=date(2024, 2, 1),
    )
    incident_id, document_id, indexing_status = service.record_incident_learning(
        auth_context.app.state.session_factory,
        auth_context.app.state.settings,
        payload,
    )
    assert indexing_status == "FAILED"
    with auth_context.app.state.session_factory() as session:
        incident = session.get(Incident, incident_id)
        outcome = session.query(IncidentOutcome).filter_by(incident_id=incident_id).one()
        document = session.get(IncidentLearningDocument, document_id)
        assert incident is not None
        assert outcome.status == "NOT_MEASURED"
        assert outcome.measured_outcome is None
        assert "No intervention success is claimed" in document.document_text
        assert document.indexing_status == "FAILED"

    measured_document_id, measured_index_status = service.record_measured_outcome(
        auth_context.app.state.session_factory,
        auth_context.app.state.settings,
        incident_id,
        service.MeasuredOutcomeInput(
            measured_outcome={"low_review_share_delta_pct": "-8.0"},
            evidence_refs=[{"evidence_id": "review-trend-after-change"}],
            measured_at=datetime(2024, 3, 1, tzinfo=UTC),
        ),
    )
    assert measured_index_status == "FAILED"
    with auth_context.app.state.session_factory() as session:
        outcome_rows = (
            session.query(IncidentOutcome)
            .filter_by(incident_id=incident_id)
            .order_by(IncidentOutcome.created_at)
            .all()
        )
        measured_document = session.get(IncidentLearningDocument, measured_document_id)
        assert {item.status for item in outcome_rows} == {"NOT_MEASURED", "MEASURED"}
        assert measured_document.learning_version == 2
        assert "Measured outcome" in measured_document.document_text


def test_incident_learning_api_is_operator_only_and_persists_on_index_failure(
    auth_context, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(*_args, **_kwargs):
        raise TimeoutError("test outage")

    monkeypatch.setattr(service, "index_learning_document", unavailable)

    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.test", "password": "Admin test password"},
            )
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            response = await client.post(
                "/api/v1/incidents/learn",
                headers=headers,
                json={
                    "title": "Late delivery complaints",
                    "summary": "Several reviews were low after delayed deliveries.",
                    "domains": ["SUPPORT"],
                    "record_origins": ["HISTORICAL"],
                    "root_cause_classification": "UNKNOWN",
                },
            )
            assert response.status_code == 201
            assert response.json()["indexing_status"] == "FAILED"
            assert response.json()["outcome_status"] == "NOT_MEASURED"
            anonymous_history = await client.get("/api/v1/incidents")
            assert anonymous_history.status_code == 401
            history = await client.get("/api/v1/incidents", headers=headers)
            assert history.status_code == 200
            assert history.json()[0]["id"] == response.json()["incident_id"]
            assert history.json()[0]["outcomes"][0]["status"] == "NOT_MEASURED"
            assert history.json()[0]["indexing_status"] == "FAILED"
            assert (
                history.json()[0]["learning_document_id"] == response.json()["learning_document_id"]
            )

            def reindex_document(session_factory, _settings, document_id) -> None:
                with session_factory.begin() as session:
                    document = session.get(IncidentLearningDocument, document_id)
                    assert document is not None
                    document.indexing_status = "INDEXED"
                    document.last_error = None

            monkeypatch.setattr(memory_api, "index_learning_document", reindex_document)
            retry = await client.post(
                f"/api/v1/incidents/learning-documents/{response.json()['learning_document_id']}/index",
                headers=headers,
            )
            assert retry.status_code == 204
            reindexed_history = await client.get("/api/v1/incidents", headers=headers)
            assert reindexed_history.json()[0]["indexing_status"] == "INDEXED"

            analyst_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "analyst@example.test", "password": "Analyst test password"},
            )
            analyst_headers = {"Authorization": f"Bearer {analyst_login.json()['access_token']}"}
            denied = await client.post(
                "/api/v1/incidents/learn",
                headers=analyst_headers,
                json={
                    "title": "Unauthorized incident",
                    "summary": "Should not be stored.",
                    "domains": ["SUPPORT"],
                    "record_origins": ["HISTORICAL"],
                },
            )
            assert denied.status_code == 403

    asyncio.run(scenario())


def test_measured_outcomes_require_evidence_and_measurement_time(auth_context) -> None:
    with pytest.raises(ValidationError):
        service.IncidentLearningInput(
            requested_by=auth_context.admin_id,
            title="Measured incident",
            summary="A test incident.",
            domains=["SALES"],
            record_origins=["HISTORICAL"],
            outcome_status="MEASURED",
            measured_outcome={"change": "improved"},
        )


def test_qdrant_collection_dimension_and_historical_scope(auth_context) -> None:
    settings = auth_context.app.state.settings.model_copy(
        update={"embedding_dimension": 384, "qdrant_collection": "memory_test"}
    )
    client = QdrantClient(":memory:")
    ensure_collection(client, settings)
    incident = Incident(
        id=uuid4(),
        requested_by=auth_context.admin_id,
        title="Historical late delivery",
        summary="Observed late delivery and review scores.",
        severity="MEDIUM",
        status="RESOLVED",
        domains=["SUPPORT"],
        root_cause_classification="UNKNOWN",
        record_origins=["HISTORICAL"],
        period_start=date(2024, 1, 1),
        period_end=date(2024, 2, 1),
    )
    document = IncidentLearningDocument(
        id=uuid4(),
        incident_id=incident.id,
        learning_version=1,
        document_text="Historical delivery incident",
        embedding_model=settings.embedding_model,
        embedding_version="6.3.0",
        embedding_dimension=384,
        point_id=deterministic_point_id(incident.id, 1),
        indexing_status="PENDING",
    )
    upsert_learning_document(
        client,
        settings,
        document,
        incident,
        [1.0] + [0.0] * 383,
        has_measured_outcome=False,
    )
    historical_points = search_points(
        client,
        settings,
        [1.0] + [0.0] * 383,
        allowed_origins=["HISTORICAL"],
        simulation_run_id=None,
        requester_id=auth_context.admin_id,
    )
    assert len(historical_points) == 1
    assert historical_points[0].payload["incident_id"] == str(incident.id)
    assert historical_points[0].payload["has_measured_outcome"] is False
    client.close()


def test_memory_retrieval_hydrates_postgres_and_enforces_owner_scope(
    auth_context, monkeypatch: pytest.MonkeyPatch
) -> None:
    with auth_context.app.state.session_factory.begin() as session:
        incident = Incident(
            requested_by=auth_context.admin_id,
            title="Late delivery reduced ratings",
            summary="A measured, similar delivery incident.",
            severity="MEDIUM",
            status="RESOLVED",
            domains=["SUPPORT"],
            root_cause_classification="SUPPORTED",
            root_cause_summary="Carrier delays increased low review share.",
            record_origins=["HISTORICAL"],
            period_start=date(2024, 1, 1),
            period_end=date(2024, 2, 1),
        )
        session.add(incident)
        session.flush()
        session.add(
            IncidentOutcome(
                incident_id=incident.id,
                status="MEASURED",
                measured_outcome={"low_review_share_delta_pct": "-8.0"},
                evidence_refs=[{"evidence_id": "review-delivery-test"}],
                measured_at=datetime(2024, 2, 2, tzinfo=UTC),
            )
        )
        incident_id = incident.id

    monkeypatch.setattr(retrieval, "embed_text", lambda *_args: [0.0] * 384)
    monkeypatch.setattr(retrieval, "create_client", lambda _settings: object())
    monkeypatch.setattr(retrieval, "ensure_collection", lambda *_args: None)
    point = ScoredPoint(
        id=str(uuid4()),
        version=1,
        score=0.82,
        payload={"incident_id": str(incident_id)},
    )
    monkeypatch.setattr(retrieval, "search_points", lambda *_args, **_kwargs: [point])
    request = InvestigationRequest(
        question="What happened in a similar delivery incident?",
        start_date="2024-01-01",
        end_date_exclusive="2024-02-01",
    )
    with auth_context.app.state.session_factory() as session:
        actor = session.get(User, auth_context.admin_id)
        analyst = session.get(User, auth_context.analyst_id)
        assert actor is not None and analyst is not None
        findings = retrieval.retrieve_similar_incidents(
            session, actor, request, auth_context.app.state.settings
        )
        assert len(findings) == 1
        assert "Measured outcome" in findings[0].statement
        assert findings[0].evidence[0].record_ids == [str(incident_id)]
        inaccessible = retrieval.retrieve_similar_incidents(
            session, analyst, request, auth_context.app.state.settings
        )
        assert inaccessible[0].classification.value == "UNKNOWN"
