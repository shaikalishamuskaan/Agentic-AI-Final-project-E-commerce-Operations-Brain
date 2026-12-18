import asyncio
from datetime import UTC, datetime

import httpx
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.actions.registry import ActionType
from app.actions.service import (
    ActionStateError,
    create_proposal,
    decide_proposal,
    execute_approved_action,
    submit_proposal,
)
from app.auth.security import hash_password
from app.database.base import Base
from app.database.models import (
    ActionExecution,
    ActionProposal,
    SimulationEvent,
    SimulationRun,
    SimulationScenario,
    User,
)
from app.simulation.schemas import SimulationConfig
from app.simulation.service import list_run_events


def test_approved_action_is_separate_approved_simulated_and_idempotent() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        proposer = User(
            email="operator@example.test",
            password_hash="unused-test-hash",
            display_name="Operator",
            role="OPS_MANAGER",
        )
        approver = User(
            email="approver@example.test",
            password_hash="unused-test-hash",
            display_name="Approver",
            role="ADMIN",
        )
        session.add_all([proposer, approver])
        session.flush()
        scenario = SimulationScenario(
            scenario_key="test-scenario",
            name="Test",
            description="Action test",
            scenario_version="v1",
            configuration={
                "start_date": "2026-01-01",
                "duration_days": 7,
                "currency": "INR",
                "products": [
                    {
                        "product_key": "demo-product",
                        "source_product_id": "novamart-prod-1",
                        "source_warehouse_id": "novamart-warehouse-1",
                        "unit_price": "10.00",
                        "opening_stock": 2,
                        "reorder_level": 1,
                        "max_daily_demand": 5,
                    }
                ],
                "campaigns": [],
                "tickets_per_day": 0,
                "support_categories": ["delivery"],
            },
            created_by=proposer.id,
        )
        session.add(scenario)
        session.flush()
        run = SimulationRun(
            scenario_id=scenario.id,
            scenario_version="v1",
            seed=17,
            generator_version="test-v1",
            status="COMPLETED",
            created_by=proposer.id,
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
        )
        session.add(run)
        session.commit()

        proposal = create_proposal(
            session,
            proposer,
            ActionType.RESTOCK_PRODUCT,
            {
                "simulation_run_id": str(run.id),
                "product_key": "demo-product",
                "quantity": 12,
                "reason": "Restore the scenario stock buffer",
            },
        )
        proposal = submit_proposal(session, proposer, proposal.id)
        proposal_id = proposal.id
        proposal_version = proposal.version
        proposal_hash = proposal.payload_hash
        try:
            decide_proposal(
                session,
                proposer,
                proposal_id,
                decision="APPROVE",
                version=proposal_version,
                payload_hash=proposal_hash,
                comment=None,
            )
        except ActionStateError as error:
            assert "own action" in str(error)
            session.rollback()
            proposer = session.get(User, proposer.id)
            approver = session.get(User, approver.id)
            proposal = session.get(ActionProposal, proposal_id)
            session.commit()
        else:
            raise AssertionError("A proposer must not approve their own proposal")

        proposal = decide_proposal(
            session,
            approver,
            proposal_id,
            decision="APPROVE",
            version=proposal_version,
            payload_hash=proposal_hash,
            comment="Approved for this simulation run",
        )
        repeated_decision = decide_proposal(
            session,
            approver,
            proposal_id,
            decision="APPROVE",
            version=proposal_version,
            payload_hash=proposal_hash,
            comment="Approved for this simulation run",
        )
        assert repeated_decision.status == "APPROVED"
        result = execute_approved_action(session, proposal_id)
        retried_result = execute_approved_action(session, proposal_id)

        assert result == retried_result
        assert result["stock_added"] == 12
        assert result["source_product_id"] == "novamart-prod-1"
        assert result["source_warehouse_id"] == "novamart-warehouse-1"
        assert (
            session.scalar(select(ActionProposal.status).where(ActionProposal.id == proposal_id))
            == "EXECUTED"
        )
        assert session.scalar(select(func.count()).select_from(ActionExecution)) == 1
        events = session.scalars(select(SimulationEvent)).all()
        assert len(events) == 1
        assert events[0].record_origin == "SIMULATED"
        assert events[0].simulation_run_id == run.id
        assert events[0].payload["action_proposal_id"] == str(proposal_id)
        assert events[0].payload["source_product_id"] == "novamart-prod-1"
        assert events[0].payload["source_warehouse_id"] == "novamart-warehouse-1"
        run_events = list_run_events(session, proposer, run.id, limit=100, offset=0)
        restock_event = next(
            item
            for item in run_events
            if item["payload"].get("action_proposal_id") == str(proposal_id)
        )
        assert restock_event["event_type"] == "inventory.movement"
        assert restock_event["payload"]["movement_type"] == "approved_restock"
        assert restock_event["payload"]["units_delta"] == 12
    engine.dispose()


def test_action_proposal_api_requires_four_eyes_and_uses_spec_route(auth_context) -> None:
    async def scenario() -> None:
        factory = auth_context.app.state.session_factory
        with factory.begin() as session:
            operator = User(
                email="action-operator@example.test",
                password_hash=hash_password("Operator test password"),
                display_name="Action Operator",
                role="OPS_MANAGER",
            )
            session.add(operator)

        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            admin_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.test", "password": "Admin test password"},
            )
            operator_login = await client.post(
                "/api/v1/auth/login",
                json={
                    "email": "action-operator@example.test",
                    "password": "Operator test password",
                },
            )
            admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
            operator_headers = {"Authorization": f"Bearer {operator_login.json()['access_token']}"}
            configuration = {
                "start_date": "2026-01-01",
                "duration_days": 7,
                "currency": "INR",
                "products": [
                    {
                        "product_key": "demo-product",
                        "unit_price": "10.00",
                        "opening_stock": 2,
                        "reorder_level": 1,
                        "max_daily_demand": 5,
                    }
                ],
                "campaigns": [],
                "tickets_per_day": 0,
                "support_categories": ["delivery"],
            }
            created_scenario = await client.post(
                "/api/v1/simulations/scenarios",
                headers=admin_headers,
                json={
                    "scenario_key": "action-api-scenario",
                    "name": "Action API scenario",
                    "description": "Fixture for the four-eyes action API.",
                    "scenario_version": "v1",
                    "configuration": SimulationConfig.model_validate(configuration).model_dump(
                        mode="json"
                    ),
                },
            )
            run = await client.post(
                "/api/v1/simulations/runs",
                headers=admin_headers,
                json={"scenario_id": created_scenario.json()["id"], "seed": 19},
            )
            assert created_scenario.status_code == 201
            assert run.status_code == 201
            payload = {
                "simulation_run_id": run.json()["id"],
                "product_key": "demo-product",
                "quantity": 4,
                "reason": "Restore the synthetic buffer",
            }
            proposal_response = await client.post(
                "/api/v1/action-proposals",
                headers=admin_headers,
                json={"action_type": "RESTOCK_PRODUCT", "payload": payload},
            )
            assert proposal_response.status_code == 201
            proposal = proposal_response.json()
            submitted = await client.post(
                f"/api/v1/action-proposals/{proposal['id']}/submit", headers=admin_headers
            )
            assert submitted.status_code == 200
            decision_body = {
                "version": proposal["version"],
                "payload_hash": proposal["payload_hash"],
            }
            self_approval = await client.post(
                f"/api/v1/action-proposals/{proposal['id']}/approve",
                headers=admin_headers,
                json=decision_body,
            )
            assert self_approval.status_code == 409
            approved = await client.post(
                f"/api/v1/action-proposals/{proposal['id']}/approve",
                headers=operator_headers,
                json=decision_body,
            )
            assert approved.status_code == 200
            assert approved.json()["status"] == "APPROVED"
            repeated = await client.post(
                f"/api/v1/action-proposals/{proposal['id']}/approve",
                headers=operator_headers,
                json=decision_body,
            )
            assert repeated.status_code == 200
            assert repeated.json()["status"] == "APPROVED"
            queue = await client.get("/api/v1/action-proposals", headers=operator_headers)
            assert queue.status_code == 200
            assert any(item["id"] == proposal["id"] for item in queue.json())

    asyncio.run(scenario())
