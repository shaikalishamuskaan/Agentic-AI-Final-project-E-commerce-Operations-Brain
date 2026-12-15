"""Role-gated scenario and isolated simulation run endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_roles
from app.core.permissions import UserRole
from app.database.models import User
from app.database.models.simulation import SimulationScenario
from app.database.session import get_session
from app.simulation.schemas import RunCreateRequest, ScenarioCreateRequest
from app.simulation.service import (
    create_run,
    create_scenario,
    enrich_run_support_event,
    get_run,
    list_novamart_simulation_catalog,
    list_run_events,
    list_runs,
    list_scenarios,
)

router = APIRouter(prefix="/simulations", tags=["simulations"])
simulation_operators = require_roles(UserRole.ADMIN, UserRole.OPS_MANAGER)


def _scenario_response(scenario: SimulationScenario) -> dict[str, object]:
    return {
        "id": str(scenario.id),
        "scenario_key": scenario.scenario_key,
        "name": scenario.name,
        "description": scenario.description,
        "scenario_version": scenario.scenario_version,
        "configuration": scenario.configuration,
        "created_at": scenario.created_at.isoformat() if scenario.created_at else None,
    }


@router.post("/scenarios", status_code=status.HTTP_201_CREATED)
def post_scenario(
    payload: ScenarioCreateRequest,
    actor: User = Depends(simulation_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return _scenario_response(create_scenario(session, actor, payload))


@router.get("/scenarios")
def get_scenarios(
    _: User = Depends(simulation_operators),
    session: Session = Depends(get_session),
) -> list[dict[str, object]]:
    return [_scenario_response(item) for item in list_scenarios(session)]


@router.get("/catalog")
def get_simulation_catalog(
    _: User = Depends(simulation_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return list_novamart_simulation_catalog(session)


@router.post("/runs", status_code=status.HTTP_201_CREATED)
def post_run(
    payload: RunCreateRequest,
    baseline_source_id: str | None = None,
    actor: User = Depends(simulation_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    run = create_run(session, actor, payload, baseline_source_id=baseline_source_id)
    return get_run(session, run.id, actor)


@router.get("/runs")
def get_runs(
    actor: User = Depends(simulation_operators),
    session: Session = Depends(get_session),
) -> list[dict[str, object]]:
    return list_runs(session, actor)


@router.get("/runs/{run_id}")
def get_run_detail(
    run_id: UUID,
    actor: User = Depends(simulation_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return get_run(session, run_id, actor)


@router.get("/runs/{run_id}/events")
def get_run_event_page(
    run_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    event_type: str | None = None,
    actor: User = Depends(simulation_operators),
    session: Session = Depends(get_session),
) -> list[dict[str, object]]:
    return list_run_events(
        session,
        actor,
        run_id,
        limit=limit,
        offset=offset,
        event_type=event_type,
    )


@router.post("/runs/{run_id}/events/{event_id}/enrich-narrative")
def post_support_narrative_enrichment(
    run_id: UUID,
    event_id: UUID,
    request: Request,
    actor: User = Depends(simulation_operators),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    return enrich_run_support_event(
        session,
        actor,
        run_id,
        event_id,
        request.app.state.settings,
    )
