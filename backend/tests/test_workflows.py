import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import httpx
import pytest

from app.agents.contracts import CandidateCause, RootCauseAssessment
from app.agents.contracts import InvestigationReport as ReportContract
from app.database.models import (
    Investigation,
    OutboxEvent,
)
from app.database.models import (
    InvestigationReport as InvestigationReportRecord,
)
from app.workflows import outbox_dispatcher


def test_investigation_api_persists_outbox_and_enforces_owner(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            admin_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.test", "password": "Admin test password"},
            )
            analyst_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "analyst@example.test", "password": "Analyst test password"},
            )
            admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
            analyst_headers = {"Authorization": f"Bearer {analyst_login.json()['access_token']}"}
            created = await client.post(
                "/api/v1/investigations",
                headers=analyst_headers,
                json={
                    "question": "Review delivered sales performance",
                    "start_date": "2024-01-01",
                    "end_date_exclusive": "2024-01-02",
                },
            )
            assert created.status_code == 202
            body = created.json()
            assert body["status"] == "QUEUED"
            assert body["polling_url"] == f"/api/v1/investigations/{body['investigation_id']}"

            investigation_id = UUID(body["investigation_id"])
            with auth_context.app.state.session_factory() as session:
                investigation = session.get(Investigation, investigation_id)
                event = session.query(OutboxEvent).filter_by(aggregate_id=investigation_id).one()
                assert investigation.status == "QUEUED"
                assert investigation.request_id == created.headers["x-request-id"]
                assert investigation.temporal_workflow_id == (
                    f"business-investigation:{investigation_id}"
                )
                assert investigation.period_start == datetime(2023, 12, 31, 18, 30)
                assert investigation.period_end == datetime(2024, 1, 1, 18, 30)
                assert event.delivery_status == "PENDING"
                assert event.dedupe_key == f"investigation-start:{investigation_id}"

            status_response = await client.get(body["polling_url"], headers=analyst_headers)
            assert status_response.status_code == 200
            assert status_response.json()["status"] == "QUEUED"
            denied = await client.get(body["polling_url"], headers=admin_headers)
            assert denied.status_code == 200
            missing_report = await client.get(
                f"{body['polling_url']}/report", headers=analyst_headers
            )
            assert missing_report.status_code == 409
            report = ReportContract(
                investigation_id=investigation_id,
                question="Review delivered sales performance",
                intent="UNSUPPORTED",
                data_mode="HISTORICAL",
                business_timezone="Asia/Kolkata",
                period_start=date(2024, 1, 1),
                period_end_exclusive=date(2024, 1, 2),
                source_coverage=[],
                executive_summary="No evidence-backed findings were available.",
                findings=[],
                root_cause_assessment=RootCauseAssessment(
                    candidate_causes=[
                        CandidateCause(
                            cause="Unknown",
                            classification="UNKNOWN",
                            confidence_explanation="No direct evidence.",
                        )
                    ]
                ),
                generated_at=datetime.now(UTC),
                additional_investigation_cycles=0,
            )
            with auth_context.app.state.session_factory.begin() as session:
                record = session.get(Investigation, investigation_id)
                record.status = "COMPLETED"
                session.add(
                    InvestigationReportRecord(
                        investigation_id=investigation_id,
                        schema_version=report.schema_version,
                        report_json=report.model_dump(mode="json"),
                        summary=report.executive_summary,
                    )
                )
            fetched_report = await client.get(
                f"{body['polling_url']}/report", headers=analyst_headers
            )
            assert fetched_report.status_code == 200
            assert fetched_report.json()["investigation_id"] == str(investigation_id)

    asyncio.run(scenario())


def test_outbox_duplicate_delivery_uses_stable_workflow_id(
    auth_context, monkeypatch: pytest.MonkeyPatch
) -> None:
    investigation_id = UUID(int=50)
    with auth_context.app.state.session_factory.begin() as session:
        session.add(
            Investigation(
                id=investigation_id,
                requested_by=auth_context.analyst_id,
                query="Test duplicate workflow start",
                data_mode="HISTORICAL",
                status="QUEUED",
                temporal_workflow_id=f"business-investigation:{investigation_id}",
            )
        )
        session.add(
            OutboxEvent(
                event_type="INVESTIGATION_START",
                aggregate_id=investigation_id,
                payload={"investigation_id": str(investigation_id)},
                dedupe_key=f"investigation-start:{investigation_id}",
            )
        )

    logical_starts: set[str] = set()

    class FakeClient:
        async def start_workflow(self, _workflow, _argument, *, id, **_kwargs) -> None:
            logical_starts.add(id)

    async def connect(*_args, **_kwargs):
        return FakeClient()

    monkeypatch.setattr(outbox_dispatcher.Client, "connect", connect)
    settings = auth_context.app.state.settings.model_copy(
        update={"temporal_address": "unused:7233"}
    )
    asyncio.run(outbox_dispatcher.dispatch_one(auth_context.app.state.session_factory, settings))
    with auth_context.app.state.session_factory.begin() as session:
        event = session.query(OutboxEvent).filter_by(aggregate_id=investigation_id).one()
        assert event.delivery_status == "PUBLISHED"
        event.delivery_status = "PENDING"  # Simulate redelivery after lost acknowledgement.
        event.published_at = None
        event.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
    asyncio.run(outbox_dispatcher.dispatch_one(auth_context.app.state.session_factory, settings))
    assert logical_starts == {f"business-investigation:{investigation_id}"}
    with auth_context.app.state.session_factory() as session:
        event = session.query(OutboxEvent).filter_by(aggregate_id=investigation_id).one()
        assert event.delivery_status == "PUBLISHED"


def test_outbox_retries_temporal_outage_then_marks_permanent_failure(
    auth_context, monkeypatch: pytest.MonkeyPatch
) -> None:
    investigation_id = UUID(int=51)
    with auth_context.app.state.session_factory.begin() as session:
        session.add(
            Investigation(
                id=investigation_id,
                requested_by=auth_context.analyst_id,
                query="Test permanent dispatcher failure",
                data_mode="HISTORICAL",
                status="QUEUED",
                temporal_workflow_id=f"business-investigation:{investigation_id}",
            )
        )
        session.add(
            OutboxEvent(
                event_type="INVESTIGATION_START",
                aggregate_id=investigation_id,
                payload={"investigation_id": str(investigation_id)},
                dedupe_key=f"investigation-start:{investigation_id}",
                attempts=9,
            )
        )

    async def unavailable(*_args, **_kwargs):
        raise ConnectionError("Temporal is unavailable")

    monkeypatch.setattr(outbox_dispatcher.Client, "connect", unavailable)
    settings = auth_context.app.state.settings
    assert asyncio.run(
        outbox_dispatcher.dispatch_one(auth_context.app.state.session_factory, settings)
    )
    with auth_context.app.state.session_factory() as session:
        event = session.query(OutboxEvent).filter_by(aggregate_id=investigation_id).one()
        investigation = session.get(Investigation, investigation_id)
        assert event.delivery_status == "PERMANENT_FAILURE"
        assert event.attempts == 10
        assert event.last_error == "ConnectionError"
        assert investigation.status == "FAILED"
        assert investigation.failure_category == "TEMPORAL_DISPATCH_FAILED"


def test_action_outbox_starts_and_signals_versioned_workflow(
    auth_context, monkeypatch: pytest.MonkeyPatch
) -> None:
    proposal_id = UUID(int=52)
    with auth_context.app.state.session_factory.begin() as session:
        session.add_all(
            [
                OutboxEvent(
                    event_type="ACTION_APPROVAL_START",
                    aggregate_id=proposal_id,
                    payload={"proposal_id": str(proposal_id), "version": 3},
                    dedupe_key=f"action-approval-start:{proposal_id}:v3",
                ),
                OutboxEvent(
                    event_type="ACTION_DECISION",
                    aggregate_id=proposal_id,
                    payload={"proposal_id": str(proposal_id), "version": 3, "decision": "APPROVE"},
                    dedupe_key=f"action-decision:{proposal_id}:v3",
                ),
            ]
        )

    started: list[tuple[str, list[object]]] = []
    signaled: list[str] = []

    class FakeHandle:
        async def signal(self, _signal, decision: str) -> None:
            signaled.append(decision)

    class FakeClient:
        async def start_workflow(self, _workflow, *, args, id, **_kwargs) -> None:
            started.append((id, args))

        def get_workflow_handle(self, workflow_id: str) -> FakeHandle:
            assert workflow_id == f"action-approval:{proposal_id}:v3"
            return FakeHandle()

    async def connect(*_args, **_kwargs):
        return FakeClient()

    monkeypatch.setattr(outbox_dispatcher.Client, "connect", connect)
    settings = auth_context.app.state.settings.model_copy(
        update={"temporal_address": "unused:7233"}
    )
    factory = auth_context.app.state.session_factory
    asyncio.run(outbox_dispatcher.dispatch_one(factory, settings))
    asyncio.run(outbox_dispatcher.dispatch_one(factory, settings))

    assert started == [(f"action-approval:{proposal_id}:v3", [str(proposal_id), 3])]
    assert signaled == ["APPROVE"]
    with factory() as session:
        events = session.query(OutboxEvent).filter_by(aggregate_id=proposal_id).all()
        assert all(event.delivery_status == "PUBLISHED" for event in events)
