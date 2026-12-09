"""Transactional scenario management and isolated deterministic simulation runs."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.config import Settings
from app.core.exceptions import ApiError
from app.database.models.commerce import DatasetSource
from app.database.models.core import User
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
    if run is None or (actor is not None and actor.role != "ADMIN" and actor.id != run.created_by):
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
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
    }


def list_runs(session: Session, actor: User) -> list[dict[str, object]]:
    runs = list(
        session.scalars(
            select(SimulationRun)
            .where(SimulationRun.created_by == actor.id)
            .order_by(SimulationRun.created_at.desc())
        )
    )
    return [get_run(session, run.id, actor) for run in runs]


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
    if run is None or (actor.role != "ADMIN" and run.created_by != actor.id):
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
