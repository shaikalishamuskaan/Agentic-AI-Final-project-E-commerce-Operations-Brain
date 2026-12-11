import asyncio
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.agents.contracts import (
    InvestigationDomain,
    InvestigationRequest,
    SupervisorPlanDraft,
)
from app.agents.planner import PlannerProviderError, build_investigation_plan
from app.config import Settings
from app.database.models import User


@pytest.mark.parametrize(
    ("question", "expected_domains"),
    [
        (
            "Why did sales decline when inventory was short?",
            {InvestigationDomain.SALES, InvestigationDomain.INVENTORY},
        ),
        (
            "Did the campaign interruption affect sales performance?",
            {InvestigationDomain.SALES, InvestigationDomain.MARKETING},
        ),
        (
            "Did increased complaints relate to the sales drop?",
            {InvestigationDomain.SALES, InvestigationDomain.SUPPORT},
        ),
        (
            "Sales fell during the stock shortage and paused campaign",
            {
                InvestigationDomain.SALES,
                InvestigationDomain.INVENTORY,
                InvestigationDomain.MARKETING,
            },
        ),
        (
            "What did we do last time this delivery issue happened?",
            {InvestigationDomain.MEMORY},
        ),
    ],
)
def test_supervisor_routes_required_business_scenarios(
    auth_context,
    question: str,
    expected_domains: set[InvestigationDomain],
) -> None:
    session = auth_context.app.state.session_factory()
    try:
        actor = session.get(User, auth_context.admin_id)
        plan = build_investigation_plan(
            session,
            InvestigationRequest(question=question),
            Settings(_env_file=None, app_env="test"),
        )
        assert actor is not None
        assert set(plan.selected_domains) == expected_domains
    finally:
        session.close()


def test_explicit_review_question_ignores_unrelated_model_domain_suggestions(
    auth_context, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.agents import planner

    monkeypatch.setattr(
        planner,
        "_llm_plan",
        lambda _question, _settings: SupervisorPlanDraft(
            intent="CROSS_DOMAIN",
            selected_domains=[
                InvestigationDomain.SUPPORT,
                InvestigationDomain.INVENTORY,
                InvestigationDomain.MARKETING,
            ],
        ),
    )
    session = auth_context.app.state.session_factory()
    try:
        plan = build_investigation_plan(
            session,
            InvestigationRequest(
                question=(
                    "Which product categories have the highest customer dissatisfaction, "
                    "and is poor delivery performance associated with lower review scores?"
                )
            ),
            Settings(
                _env_file=None,
                app_env="test",
                groq_api_key=SecretStr("test-only-key"),
                groq_model="test-model",
            ),
        )
        assert plan.selected_domains == [InvestigationDomain.SUPPORT]
    finally:
        session.close()


def test_investigation_api_returns_qualified_report_without_source_data(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            anonymous = await client.post(
                "/api/v1/investigations/analyze",
                json={"question": "Why are orders changing?"},
            )
            assert anonymous.status_code == 401

            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "analyst@example.test", "password": "Analyst test password"},
            )
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            response = await client.post(
                "/api/v1/investigations/analyze",
                headers=headers,
                json={"question": "Why are orders changing?", "data_mode": "HISTORICAL"},
            )
            assert response.status_code == 200
            report = response.json()
            assert report["intent"] == "SALES_PERFORMANCE"
            assert report["source_coverage"] == ["NO_MATCHING_SOURCE_COVERAGE"]
            assert (
                report["root_cause_assessment"]["candidate_causes"][0]["classification"]
                == "UNKNOWN"
            )
            assert report["recommendations"] == []
            unsupported = await client.post(
                "/api/v1/investigations/analyze",
                headers=headers,
                json={"question": "What is happening?"},
            )
            assert unsupported.status_code == 200
            assert unsupported.json()["intent"] == "UNSUPPORTED"
            assert unsupported.json()["findings"][0]["domain"] == "GENERAL"
            assert unsupported.json()["findings"][0]["classification"] == "UNKNOWN"

    asyncio.run(scenario())


def test_investigation_scope_requires_run_for_simulated_modes() -> None:
    with pytest.raises(ValidationError):
        InvestigationRequest(question="Review inventory", data_mode="SIMULATED")
    with pytest.raises(ValidationError):
        InvestigationRequest(
            question="Review inventory",
            data_mode="HISTORICAL",
            start_date="2024-01-02",
            end_date_exclusive="2024-01-01",
        )
    with pytest.raises(ValidationError):
        InvestigationRequest(question="Review inventory", max_additional_cycles=3)
    with pytest.raises(ValidationError):
        InvestigationRequest(
            question="Review inventory",
            start_date="2024-01-01",
            end_date_exclusive="2025-01-02",
        )


def test_configured_planner_failure_does_not_fall_back_to_a_report(
    auth_context, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.agents import planner

    def fail_provider(_question: str, _settings: Settings):
        raise TimeoutError("provider timed out")

    monkeypatch.setattr(planner, "_llm_plan", fail_provider)
    session = auth_context.app.state.session_factory()
    try:
        with pytest.raises(PlannerProviderError):
            build_investigation_plan(
                session,
                InvestigationRequest(question="Review sales and campaigns"),
                Settings(
                    _env_file=None,
                    app_env="test",
                    groq_api_key=SecretStr("test-only-key"),
                    groq_model="test-model",
                ),
            )
    finally:
        session.close()


def test_reflection_provider_failure_uses_deterministic_evidence_review(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.agents import graph

    def fail_provider(_question, _findings, _settings):
        raise TimeoutError("provider failed")

    monkeypatch.setattr(graph, "_model_reflection", fail_provider)
    settings = Settings(
        _env_file=None,
        app_env="test",
        groq_api_key=SecretStr("test-only-key"),
        groq_model="test-model",
    )
    state = {
        "request": InvestigationRequest(question="Review sales", max_additional_cycles=0),
        "findings": [],
        "completed_domains": [],
        "reflection_cycles": 0,
    }

    result = graph._reflection(
        state,
        SimpleNamespace(context=SimpleNamespace(settings=settings)),
    )

    assert "deterministic evidence checks were used" in result["reflection"].reason
    assert result["reflection"].additional_agents == []


def test_simulated_specialists_keep_evidence_run_scoped_and_non_causal(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.test", "password": "Admin test password"},
            )
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            scenario_response = await client.post(
                "/api/v1/simulations/scenarios",
                headers=headers,
                json={
                    "scenario_key": "agent-phase8",
                    "name": "Agent investigation fixture",
                    "description": "Small deterministic fixture for graph routing.",
                    "scenario_version": "v1",
                    "configuration": {
                        "start_date": "2024-04-01",
                        "duration_days": 2,
                        "currency": "BRL",
                        "products": [
                            {
                                "product_key": "fixture-product",
                                "unit_price": "20.00",
                                "opening_stock": 1,
                                "reorder_level": 1,
                                "max_daily_demand": 10,
                            }
                        ],
                        "campaigns": [
                            {
                                "campaign_key": "fixture-campaign",
                                "channel": "email",
                                "daily_impressions": 1000,
                                "click_rate_bps": 1000,
                                "conversion_rate_bps": 1000,
                                "spend_per_day": "12.00",
                                "pause_on_day": 1,
                            }
                        ],
                        "tickets_per_day": 1,
                    },
                },
            )
            assert scenario_response.status_code == 201
            run_response = await client.post(
                "/api/v1/simulations/runs",
                headers=headers,
                json={"scenario_id": scenario_response.json()["id"], "seed": 77},
            )
            assert run_response.status_code == 201
            run_id = run_response.json()["id"]
            report_response = await client.post(
                "/api/v1/investigations/analyze",
                headers=headers,
                json={
                    "question": (
                        "Did the sales decline relate to inventory shortage and "
                        "campaign interruption?"
                    ),
                    "data_mode": "SIMULATED",
                    "simulation_run_id": run_id,
                },
            )
            assert report_response.status_code == 200
            report = report_response.json()
            assert report["period_start"] == "2024-04-01"
            assert report["period_end_exclusive"] == "2024-04-03"
            findings = {item["domain"]: item for item in report["findings"]}
            assert {"SALES", "INVENTORY", "MARKETING"} <= findings.keys()
            assert findings["INVENTORY"]["evidence"][0]["simulation_run_id"] == run_id
            assert findings["MARKETING"]["evidence"][0]["record_origin"] == ["SIMULATED"]
            assert (
                report["root_cause_assessment"]["candidate_causes"][0]["classification"]
                == "UNKNOWN"
            )

            analyst_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "analyst@example.test", "password": "Analyst test password"},
            )
            analyst_headers = {"Authorization": f"Bearer {analyst_login.json()['access_token']}"}
            denied = await client.post(
                "/api/v1/investigations/analyze",
                headers=analyst_headers,
                json={
                    "question": "Review inventory",
                    "data_mode": "SIMULATED",
                    "simulation_run_id": run_id,
                },
            )
            assert denied.status_code == 404

    asyncio.run(scenario())
