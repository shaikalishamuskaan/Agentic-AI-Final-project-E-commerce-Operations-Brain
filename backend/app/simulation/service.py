"""Transactional scenario management and isolated deterministic simulation runs."""

from datetime import UTC, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.config import Settings
from app.core.exceptions import ApiError
from app.core.time import BUSINESS_TIMEZONE_NAME
from app.database.models.commerce import DatasetSource
from app.database.models.core import User
from app.database.models.novamart import (
    NovaMartCampaign,
    NovaMartCategory,
    NovaMartInventory,
    NovaMartProduct,
    NovaMartStore,
    NovaMartWarehouse,
)
from app.database.models.simulation import (
    SimulationEvent,
    SimulationRun,
    SimulationScenario,
)
from app.simulation.generators import GENERATOR_VERSION, generate_events
from app.simulation.narrative import (
    NarrativeProviderError,
    enrich_support_narrative,
)
from app.simulation.schemas import RunCreateRequest, ScenarioCreateRequest, SimulationConfig


def create_scenario(
    session: Session, actor: User, payload: ScenarioCreateRequest
) -> SimulationScenario:
    with session.begin():
        configuration = payload.configuration
        linked_products = [
            product for product in configuration.products if product.source_product_id is not None
        ]
        linked_campaigns = [
            campaign
            for campaign in configuration.campaigns
            if campaign.source_campaign_id is not None
        ]
        product_ids = {product.source_product_id for product in linked_products}
        campaign_ids = {campaign.source_campaign_id for campaign in linked_campaigns}
        if product_ids:
            found_products = set(
                session.scalars(
                    select(NovaMartProduct.id).where(NovaMartProduct.id.in_(product_ids))
                )
            )
            if found_products != product_ids:
                raise ApiError(
                    422, "UNKNOWN_NOVAMART_PRODUCT", "A linked NovaMart product was not found."
                )
        if campaign_ids:
            found_campaigns = set(
                session.scalars(
                    select(NovaMartCampaign.id).where(NovaMartCampaign.id.in_(campaign_ids))
                )
            )
            if found_campaigns != campaign_ids:
                raise ApiError(
                    422,
                    "UNKNOWN_NOVAMART_CAMPAIGN",
                    "A linked NovaMart campaign was not found.",
                )
        for product in linked_products:
            if product.source_warehouse_id is not None:
                exists = session.scalar(
                    select(NovaMartInventory.id)
                    .where(
                        NovaMartInventory.product_id == product.source_product_id,
                        NovaMartInventory.warehouse_id == product.source_warehouse_id,
                    )
                    .limit(1)
                )
                if exists is None:
                    raise ApiError(
                        422,
                        "UNKNOWN_NOVAMART_STOCK_LOCATION",
                        "The linked product is not stocked at that NovaMart warehouse.",
                    )
        existing = session.scalar(
            select(SimulationScenario.id).where(
                SimulationScenario.scenario_key == payload.scenario_key,
                SimulationScenario.scenario_version == payload.scenario_version,
            )
        )
        if existing is not None:
            raise ApiError(409, "SCENARIO_VERSION_EXISTS", "That scenario version already exists.")
        scenario = SimulationScenario(
            scenario_key=payload.scenario_key,
            name=payload.name,
            description=payload.description,
            scenario_version=payload.scenario_version,
            configuration=payload.configuration.model_dump(mode="json"),
            created_by=actor.id,
        )
        session.add(scenario)
        session.flush()
        record_audit_event(
            session,
            actor_id=actor.id,
            action="simulation.scenario.created",
            resource_type="simulation_scenario",
            resource_id=str(scenario.id),
            after_data={
                "scenario_key": scenario.scenario_key,
                "scenario_version": scenario.scenario_version,
            },
        )
        return scenario


def list_scenarios(session: Session) -> list[SimulationScenario]:
    return list(
        session.scalars(
            select(SimulationScenario).order_by(
                SimulationScenario.scenario_key, SimulationScenario.created_at.desc()
            )
        )
    )


def list_novamart_simulation_catalog(session: Session) -> dict[str, object]:
    store = session.scalar(select(NovaMartStore).order_by(NovaMartStore.id).limit(1))
    if store is None:
        return {"available": False, "currency": None, "products": [], "campaigns": []}
    product_rows = session.execute(
        select(
            NovaMartProduct.id,
            NovaMartProduct.name,
            NovaMartProduct.price,
            NovaMartCategory.name,
            NovaMartInventory.warehouse_id,
            NovaMartWarehouse.name,
            NovaMartInventory.quantity_on_hand,
            NovaMartInventory.reorder_level,
        )
        .join(NovaMartCategory, NovaMartCategory.id == NovaMartProduct.category_id)
        .outerjoin(NovaMartInventory, NovaMartInventory.product_id == NovaMartProduct.id)
        .outerjoin(NovaMartWarehouse, NovaMartWarehouse.id == NovaMartInventory.warehouse_id)
        .where(NovaMartProduct.is_active.is_(True))
        .order_by(NovaMartProduct.name, NovaMartWarehouse.name)
    ).all()
    products: dict[str, dict[str, object]] = {}
    for row in product_rows:
        product = products.setdefault(
            row[0],
            {
                "id": row[0],
                "name": row[1],
                "price": str(row[2]),
                "category": row[3],
                "stock_locations": [],
            },
        )
        if row[4] is not None:
            product["stock_locations"].append(
                {
                    "warehouse_id": row[4],
                    "warehouse": row[5],
                    "quantity_on_hand": int(row[6]),
                    "reorder_level": int(row[7]),
                }
            )
    campaigns = [
        {"id": campaign.id, "name": campaign.name, "channel": campaign.channel}
        for campaign in session.scalars(
            select(NovaMartCampaign)
            .where(NovaMartCampaign.store_id == store.id)
            .order_by(NovaMartCampaign.name)
        )
    ]
    return {
        "available": True,
        "store": store.name,
        "currency": store.currency,
        "timezone": store.timezone,
        "products": list(products.values()),
        "campaigns": campaigns,
    }


def create_run(
    session: Session,
    actor: User,
    payload: RunCreateRequest,
    *,
    baseline_source_id: str | None = None,
) -> SimulationRun:
    with session.begin():
        scenario = session.get(SimulationScenario, payload.scenario_id)
        if scenario is None:
            raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested scenario was not found.")
        if baseline_source_id is not None:
            baseline = session.get(DatasetSource, baseline_source_id)
            if baseline is None:
                raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested baseline was not found.")
            if baseline.currency is None:
                raise ApiError(422, "BASELINE_CURRENCY_REQUIRED", "The baseline has no currency.")

        configuration = SimulationConfig.model_validate(scenario.configuration)
        if baseline_source_id is not None:
            if configuration.currency != baseline.currency:
                raise ApiError(
                    422,
                    "BASELINE_CURRENCY_MISMATCH",
                    "Scenario currency must match the selected historical baseline.",
                )

        started_at = datetime.now(UTC)
        run = SimulationRun(
            scenario_id=scenario.id,
            scenario_version=scenario.scenario_version,
            seed=payload.seed,
            generator_version=GENERATOR_VERSION,
            baseline_source_id=baseline_source_id,
            baseline_origin="HISTORICAL" if baseline_source_id else None,
            status="RUNNING",
            created_by=actor.id,
            started_at=started_at,
        )
        session.add(run)
        session.flush()

        try:
            generated = generate_events(configuration, payload.seed)
        except ValueError as error:
            raise ApiError(422, "SCENARIO_TOO_LARGE", str(error)) from error
        session.add_all(
            [
                SimulationEvent(
                    simulation_run_id=run.id,
                    scenario_id=scenario.id,
                    scenario_version=scenario.scenario_version,
                    seed=payload.seed,
                    generator_version=GENERATOR_VERSION,
                    record_origin="SIMULATED",
                    event_key=event.event_key,
                    event_type=event.event_type,
                    entity_key=event.entity_key,
                    occurred_at=event.occurred_at,
                    payload=event.payload,
                )
                for event in generated
            ]
        )
        run.status = "COMPLETED"
        run.completed_at = datetime.now(UTC)
        record_audit_event(
            session,
            actor_id=actor.id,
            action="simulation.run.completed",
            resource_type="simulation_run",
            resource_id=str(run.id),
            after_data={
                "scenario_id": str(scenario.id),
                "scenario_version": scenario.scenario_version,
                "seed": payload.seed,
                "generator_version": GENERATOR_VERSION,
                "event_count": len(generated),
            },
        )
        session.flush()
        return run


def get_run(
    session: Session,
    run_id: UUID,
    actor: User | None = None,
) -> dict[str, object]:
    run = session.get(SimulationRun, run_id)
    if run is None or (actor is not None and not _can_read_run(session, actor, run)):
        raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested simulation run was not found.")
    event_count = session.scalar(
        select(func.count(SimulationEvent.id)).where(SimulationEvent.simulation_run_id == run.id)
    )
    counts = session.execute(
        select(SimulationEvent.event_type, func.count(SimulationEvent.id))
        .where(SimulationEvent.simulation_run_id == run.id)
        .group_by(SimulationEvent.event_type)
        .order_by(SimulationEvent.event_type)
    ).all()
    first_event, last_event = session.execute(
        select(func.min(SimulationEvent.occurred_at), func.max(SimulationEvent.occurred_at)).where(
            SimulationEvent.simulation_run_id == run.id
        )
    ).one()
    business_timezone = ZoneInfo(BUSINESS_TIMEZONE_NAME)
    return {
        "id": str(run.id),
        "scenario_id": str(run.scenario_id),
        "scenario_version": run.scenario_version,
        "seed": run.seed,
        "generator_version": run.generator_version,
        "baseline_source_id": run.baseline_source_id,
        "baseline_origin": run.baseline_origin,
        "status": run.status,
        "event_count": int(event_count or 0),
        "events_by_type": {event_type: count for event_type, count in counts},
        "coverage_start_date": (
            first_event.astimezone(business_timezone).date().isoformat() if first_event else None
        ),
        "coverage_end_date": (
            last_event.astimezone(business_timezone).date().isoformat() if last_event else None
        ),
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
    }


def list_runs(session: Session, actor: User) -> list[dict[str, object]]:
    runs = list(
        session.scalars(
            select(SimulationRun)
            .join(SimulationScenario, SimulationScenario.id == SimulationRun.scenario_id)
            .where(
                or_(
                    SimulationRun.created_by == actor.id,
                    (SimulationScenario.scenario_key == "novamart-imported-operations-v1")
                    & (actor.role == "OPS_MANAGER"),
                )
            )
            .order_by(SimulationRun.created_at.desc())
        )
    )
    return [get_run(session, run.id, actor) for run in runs]


def _can_read_run(session: Session, actor: User, run: SimulationRun) -> bool:
    if actor.role == "ADMIN" or actor.id == run.created_by:
        return True
    if actor.role != "OPS_MANAGER":
        return False
    scenario = session.get(SimulationScenario, run.scenario_id)
    return scenario is not None and scenario.scenario_key == "novamart-imported-operations-v1"


def list_run_events(
    session: Session,
    actor: User,
    run_id: UUID,
    *,
    limit: int,
    offset: int,
    event_type: str | None = None,
) -> list[dict[str, object]]:
    run = session.get(SimulationRun, run_id)
    if run is None or not _can_read_run(session, actor, run):
        raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested simulation run was not found.")
    query = select(SimulationEvent).where(SimulationEvent.simulation_run_id == run_id)
    if event_type is not None:
        if event_type not in {
            "inventory.snapshot",
            "inventory.movement",
            "campaign.metric",
            "campaign.status",
            "support.ticket",
            "support.event",
        }:
            raise ApiError(422, "INVALID_EVENT_TYPE", "The event type is not supported.")
        query = query.where(SimulationEvent.event_type == event_type)
    events = session.scalars(
        query.order_by(SimulationEvent.occurred_at, SimulationEvent.event_key)
        .limit(limit)
        .offset(offset)
    )
    return [
        {
            "id": str(event.id),
            "event_key": event.event_key,
            "event_type": event.event_type,
            "entity_key": event.entity_key,
            "occurred_at": event.occurred_at.isoformat(),
            "record_origin": event.record_origin,
            "scenario_id": str(event.scenario_id),
            "scenario_version": event.scenario_version,
            "seed": event.seed,
            "generator_version": event.generator_version,
            "payload": event.payload,
        }
        for event in events
    ]


def enrich_run_support_event(
    session: Session,
    actor: User,
    run_id: UUID,
    event_id: UUID,
    settings: Settings,
) -> dict[str, object]:
    run = session.get(SimulationRun, run_id)
    event = session.get(SimulationEvent, event_id)
    if run is None or event is None or event.simulation_run_id != run_id:
        raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested support event was not found.")
    if actor.role != "ADMIN" and run.created_by != actor.id:
        raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested support event was not found.")
    if event.event_type != "support.ticket":
        raise ApiError(422, "INVALID_EVENT_TYPE", "Only simulated support tickets can be enriched.")
    if event.payload.get("narrative_enriched_at"):
        return dict(event.payload)

    category = str(event.payload["category"])
    priority = str(event.payload["priority"])
    session.commit()
    try:
        narrative = enrich_support_narrative(settings, category, priority)
    except NarrativeProviderError as error:
        raise ApiError(
            503,
            "NARRATIVE_PROVIDER_UNAVAILABLE",
            "Synthetic narrative enrichment is temporarily unavailable.",
        ) from error

    with session.begin():
        locked_event = session.scalar(
            select(SimulationEvent)
            .where(
                SimulationEvent.id == event_id,
                SimulationEvent.simulation_run_id == run_id,
            )
            .with_for_update()
        )
        if locked_event is None:
            raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested support event was not found.")
        if locked_event.payload.get("narrative_enriched_at"):
            return dict(locked_event.payload)
        updated_payload = {
            **locked_event.payload,
            "description": narrative.text,
            "narrative_provider": narrative.provider,
            "narrative_model": narrative.model,
            "narrative_prompt_version": narrative.prompt_version,
            "narrative_enriched_at": datetime.now(UTC).isoformat(),
        }
        locked_event.payload = updated_payload
        record_audit_event(
            session,
            actor_id=actor.id,
            action="simulation.support_narrative.enriched",
            resource_type="simulation_event",
            resource_id=str(event_id),
            after_data={
                "simulation_run_id": str(run_id),
                "provider": narrative.provider,
                "model": narrative.model,
                "prompt_version": narrative.prompt_version,
            },
        )
        session.flush()
        return updated_payload
