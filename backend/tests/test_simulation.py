import asyncio
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database.base import Base
from app.database.models.commerce import (
    Customer,
    DatasetSource,
    DatasetVersion,
    IngestionBatch,
    Order,
)
from app.database.models.core import User
from app.database.models.simulation import SimulationActionResult, SimulationEvent
from app.ingestion.novamart_importer import load_novamart_dataset
from app.simulation.generators import GENERATOR_VERSION, generate_events
from app.simulation.narrative import enrich_support_narrative
from app.simulation.schemas import (
    RunCreateRequest,
    ScenarioCreateRequest,
    SimulationConfig,
)
from app.simulation.service import create_run, create_scenario, enrich_run_support_event


def _configuration() -> SimulationConfig:
    return SimulationConfig.model_validate(
        {
            "start_date": "2018-01-01",
            "duration_days": 3,
            "currency": "INR",
            "products": [
                {
                    "product_key": "synthetic-product-1",
                    "unit_price": "15.25",
                    "opening_stock": 2,
                    "reorder_level": 3,
                    "max_daily_demand": 5,
                }
            ],
            "campaigns": [
                {
                    "campaign_key": "synthetic-campaign-1",
                    "channel": "email",
                    "daily_impressions": 100,
                    "click_rate_bps": 1000,
                    "conversion_rate_bps": 500,
                    "spend_per_day": "12.50",
                    "pause_on_day": 1,
                }
            ],
            "tickets_per_day": 2,
            "support_categories": ["delivery", "quality"],
        }
    )


def test_generators_reproduce_seeded_data_and_obey_domain_invariants() -> None:
    config = _configuration()
    first = generate_events(config, 4242)
    again = generate_events(config, 4242)
    changed = generate_events(config, 4243)

    assert first == again
    assert first != changed
    assert all(event.occurred_at.tzinfo is UTC for event in first)
    assert all(event.event_key for event in first)
    event_types = {event.event_type for event in first}
    assert {"sales.daily", "payment.daily", "product.funnel"}.issubset(event_types)
    events_by_key = {
        (event.event_type, event.entity_key, event.payload.get("business_date")): event
        for event in first
    }
    for event in first:
        if event.event_type == "campaign.metric":
            assert event.payload["clicks"] <= event.payload["impressions"]
            assert event.payload["conversions"] <= event.payload["clicks"]
        if event.event_type == "inventory.snapshot":
            assert event.payload["on_hand"] == (
                event.payload["opening_stock"] - event.payload["fulfilled_units"]
            )
            assert event.payload["lost_units"] == (
                event.payload["demand_units"] - event.payload["fulfilled_units"]
            )
        if event.event_type == "sales.daily":
            payment = events_by_key[
                ("payment.daily", event.entity_key, event.payload["business_date"])
            ]
            inventory = events_by_key[
                ("inventory.snapshot", event.entity_key, event.payload["business_date"])
            ]
            funnel = events_by_key[
                ("product.funnel", event.entity_key, event.payload["business_date"])
            ]
            assert event.payload["total_orders"] == payment.payload["attempts"]
            assert event.payload["paid_orders"] == payment.payload["successful_attempts"]
            assert event.payload["units_sold"] == inventory.payload["fulfilled_units"]
            assert funnel.payload["fulfilled_purchase_intents"] == event.payload["units_sold"]
            assert funnel.payload["views"] >= funnel.payload["stock_blocked_purchase_intents"]


def test_linked_novamart_simulation_uses_catalog_entities(auth_context) -> None:
    dataset_root = Path(__file__).resolve().parents[2] / "data" / "incoming" / "novamart-v1"
    with auth_context.app.state.session_factory.begin() as session:
        load_novamart_dataset(session, dataset_root)

    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.test", "password": "Admin test password"},
            )
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            catalog_response = await client.get("/api/v1/simulations/catalog", headers=headers)
            assert catalog_response.status_code == 200
            catalog = catalog_response.json()
            product = catalog["products"][0]
            stock = product["stock_locations"][0]
            campaign = catalog["campaigns"][0]
            created = await client.post(
                "/api/v1/simulations/scenarios",
                headers=headers,
                json={
                    "scenario_key": "novamart-linked-test",
                    "name": "Linked NovaMart what-if",
                    "description": "Tests real catalog entity linkage.",
                    "scenario_version": "v1",
                    "configuration": {
                        "start_date": "2026-12-14",
                        "duration_days": 1,
                        "currency": catalog["currency"],
                        "products": [
                            {
                                "product_key": f"novamart-{product['id']}",
                                "source_product_id": product["id"],
                                "source_warehouse_id": stock["warehouse_id"],
                                "unit_price": product["price"],
                                "opening_stock": stock["quantity_on_hand"],
                                "reorder_level": stock["reorder_level"],
                                "max_daily_demand": 1,
                            }
                        ],
                        "campaigns": [
                            {
                                "campaign_key": f"novamart-{campaign['id']}",
                                "source_campaign_id": campaign["id"],
                                "channel": campaign["channel"],
                                "daily_impressions": 10,
                                "click_rate_bps": 1000,
                                "conversion_rate_bps": 1000,
                                "spend_per_day": "1.00",
                            }
                        ],
                        "tickets_per_day": 0,
                    },
                },
            )
            assert created.status_code == 201
            run = await client.post(
                "/api/v1/simulations/runs",
                headers=headers,
                json={"scenario_id": created.json()["id"], "seed": 17},
            )
            assert run.status_code == 201
            events = await client.get(
                f"/api/v1/simulations/runs/{run.json()['id']}/events?limit=100",
                headers=headers,
            )
            assert events.status_code == 200
            product_event = next(
                item for item in events.json() if item["event_type"] == "inventory.snapshot"
            )
            campaign_event = next(
                item for item in events.json() if item["event_type"] == "campaign.metric"
            )
            assert product_event["payload"]["source_product_id"] == product["id"]
            assert product_event["payload"]["source_warehouse_id"] == stock["warehouse_id"]
            assert campaign_event["payload"]["source_campaign_id"] == campaign["id"]

    asyncio.run(scenario())


def test_simulation_runs_are_isolated_and_leave_historical_orders_unchanged() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        actor = User(
            email="simulator@example.test",
            password_hash="unused-test-hash",
            display_name="Simulation Operator",
            role="OPS_MANAGER",
        )
        source = DatasetSource(
            source_id="historical-fixture-source",
            name="Historical fixture",
            publisher="Fixture",
            source_url="https://example.test/historical-fixture",
            license_name="test",
            license_url="https://example.test/license",
            attribution_text="test fixture",
            use_restrictions="test fixture only",
            geography="Fixture geography",
            currency="INR",
            source_timezone="Asia/Kolkata",
        )
        session.add_all([actor, source])
        session.flush()
        version = DatasetVersion(
            dataset_source_id=source.source_id,
            version_label="fixture-v1",
            file_manifest=[],
            schema_fingerprint="a" * 64,
            retrieved_at=datetime.now(UTC),
        )
        session.add(version)
        session.flush()
        batch = IngestionBatch(
            batch_id="b" * 64,
            dataset_version_id=version.id,
            status="LOADED",
            rows_read=1,
            rows_accepted=1,
            rows_rejected=0,
            validation_summary={},
            mapping_version="fixture-v1",
            transform_version="fixture-v1",
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
        )
        session.add(batch)
        session.flush()
        customer = Customer(
            dataset_source_id=source.source_id,
            dataset_version_id=version.id,
            ingestion_batch_id=batch.batch_id,
            source_record_id="customer-1",
            record_origin="HISTORICAL",
        )
        session.add(customer)
        session.flush()
        historical_order = Order(
            dataset_source_id=source.source_id,
            dataset_version_id=version.id,
            ingestion_batch_id=batch.batch_id,
            source_record_id="order-1",
            record_origin="HISTORICAL",
            customer_id=customer.id,
            status="delivered",
            purchase_at=datetime(2018, 1, 1),
        )
        session.add(historical_order)
        session.commit()

        scenario = create_scenario(
            session,
            actor,
            ScenarioCreateRequest(
                scenario_key="inventory-campaign-support",
                name="Inventory, campaign, and support signals",
                description="Deterministic isolated test scenario.",
                scenario_version="v1",
                configuration=_configuration(),
            ),
        )
        run_a = create_run(session, actor, RunCreateRequest(scenario_id=scenario.id, seed=4242))
        run_b = create_run(session, actor, RunCreateRequest(scenario_id=scenario.id, seed=4242))

        events_a = list(
            session.scalars(
                select(SimulationEvent)
                .where(SimulationEvent.simulation_run_id == run_a.id)
                .order_by(SimulationEvent.event_key)
            )
        )
        events_b = list(
            session.scalars(
                select(SimulationEvent)
                .where(SimulationEvent.simulation_run_id == run_b.id)
                .order_by(SimulationEvent.event_key)
            )
        )
        assert run_a.id != run_b.id
        assert run_a.status == run_b.status == "COMPLETED"
        assert len(events_a) == len(events_b) == 31
        assert [event.event_key for event in events_a] == [event.event_key for event in events_b]
        assert [event.payload for event in events_a] == [event.payload for event in events_b]
        assert all(
            event.record_origin == "SIMULATED"
            and event.scenario_id == scenario.id
            and event.scenario_version == "v1"
            and event.seed == 4242
            and event.generator_version == GENERATOR_VERSION
            for event in events_a + events_b
        )
        run_a_event_ids = {event.id for event in events_a}
        run_b_event_ids = {event.id for event in events_b}
        assert run_a_event_ids.isdisjoint(run_b_event_ids)

        support_ticket = next(event for event in events_a if event.event_type == "support.ticket")
        enriched = enrich_run_support_event(
            session,
            actor,
            run_a.id,
            support_ticket.id,
            Settings(_env_file=None),
        )
        assert enriched["narrative_provider"] == "template"
        assert enriched["narrative_model"] == "support-template-v1"
        assert support_ticket.record_origin == "SIMULATED"
        assert enriched["narrative_enriched_at"]
        assert (
            enrich_run_support_event(
                session,
                actor,
                run_a.id,
                support_ticket.id,
                Settings(_env_file=None),
            )
            == enriched
        )

        for run in (run_a, run_b):
            session.add(
                SimulationActionResult(
                    simulation_run_id=run.id,
                    idempotency_key="same-logical-key-in-independent-run",
                    action_type="TEST_EFFECT",
                    before_state={"stock": 2},
                    after_state={"stock": 5},
                    result={"changed_by": 3},
                )
            )
        session.commit()
        assert session.scalar(select(func.count(Order.id))) == 1
        assert session.scalar(select(func.count(SimulationActionResult.id))) == 2
        assert session.get(Order, historical_order.id).status == "delivered"
    engine.dispose()


def test_narrative_enrichment_uses_offline_template_without_credentials() -> None:
    settings = Settings(_env_file=None, groq_api_key="", groq_model="")
    assert settings.groq_api_key is None
    assert settings.groq_model is None
    narrative = enrich_support_narrative(settings, "delivery", "HIGH")
    assert narrative.provider == "template"
    assert narrative.model == "support-template-v1"
    assert "Synthetic" in narrative.text
    assert narrative.prompt_version == "support-narrative-v1"


def test_simulation_api_requires_operator_role_and_creates_isolated_run(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            admin_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.test", "password": "Admin test password"},
            )
            admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
            created = await client.post(
                "/api/v1/simulations/scenarios",
                headers=admin_headers,
                json={
                    "scenario_key": "api-scenario",
                    "name": "API scenario",
                    "description": "Scenario API contract fixture.",
                    "scenario_version": "v1",
                    "configuration": _configuration().model_dump(mode="json"),
                },
            )
            assert created.status_code == 201
            response = await client.post(
                "/api/v1/simulations/runs",
                headers=admin_headers,
                json={"scenario_id": created.json()["id"], "seed": 42},
            )
            assert response.status_code == 201
            assert response.json()["status"] == "COMPLETED"
            assert response.json()["event_count"] == 31
            run_id = response.json()["id"]
            tickets = await client.get(
                f"/api/v1/simulations/runs/{run_id}/events",
                headers=admin_headers,
                params={"event_type": "support.ticket"},
            )
            assert tickets.status_code == 200
            assert len(tickets.json()) == 6
            ticket_id = tickets.json()[0]["id"]
            enrichment = await client.post(
                f"/api/v1/simulations/runs/{run_id}/events/{ticket_id}/enrich-narrative",
                headers=admin_headers,
            )
            assert enrichment.status_code == 200
            assert enrichment.json()["narrative_provider"] == "template"

            analyst_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "analyst@example.test", "password": "Analyst test password"},
            )
            analyst_headers = {"Authorization": f"Bearer {analyst_login.json()['access_token']}"}
            denied = await client.get("/api/v1/simulations/scenarios", headers=analyst_headers)
            assert denied.status_code == 403

    asyncio.run(scenario())
