"""Historical and run-scoped dashboard KPIs with explicit data labels."""

from datetime import date, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.commerce import get_sales_summary
from app.analytics.novamart import get_novamart_analytics
from app.analytics.provenance import DataMode, provenance_clause
from app.auth.dependencies import get_current_user
from app.core.exceptions import ApiError
from app.core.time import BUSINESS_TIMEZONE_NAME, source_local_date_bounds
from app.dashboard.schemas import (
    DashboardOverviewResponse,
    DashboardPeriod,
    DashboardSourceMetrics,
)
from app.database.models import User
from app.database.models.commerce import Order
from app.database.models.simulation import SimulationRun
from app.database.session import get_session

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/novamart")
def novamart_dashboard(
    start_date: date | None = None,
    end_date_exclusive: date | None = None,
    _: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    """Return verified historical NovaMart metrics with explicit data limits."""
    try:
        return get_novamart_analytics(session, start_date, end_date_exclusive)
    except ValueError as error:
        raise ApiError(422, "INVALID_PERIOD", str(error)) from error


@router.get("/overview", response_model=DashboardOverviewResponse)
def dashboard_overview(
    start_date: date | None = None,
    end_date_exclusive: date | None = None,
    data_mode: DataMode = Query(default=DataMode.HISTORICAL),
    simulation_run_id: UUID | None = None,
    actor: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> DashboardOverviewResponse:
    if data_mode in {DataMode.SIMULATED, DataMode.COMBINED} and simulation_run_id is None:
        raise ApiError(
            422, "SIMULATION_RUN_REQUIRED", "Select a simulation run for this data mode."
        )
    if data_mode is DataMode.HISTORICAL and simulation_run_id is not None:
        raise ApiError(422, "INVALID_DATA_MODE", "Historical mode cannot include a simulation run.")
    if simulation_run_id is not None:
        run = session.get(SimulationRun, simulation_run_id)
        if run is None or (actor.role != "ADMIN" and run.created_by != actor.id):
            raise ApiError(404, "RESOURCE_NOT_FOUND", "The requested simulation run was not found.")

    if (start_date is None) != (end_date_exclusive is None):
        raise ApiError(
            422,
            "INVALID_PERIOD",
            "Both start_date and end_date_exclusive are required when setting a period.",
        )

    if start_date is None:
        period = session.execute(
            select(func.min(Order.purchase_at), func.max(Order.purchase_at)).where(
                provenance_clause(Order, data_mode, simulation_run_id)
            )
        ).one()
        first_purchase, last_purchase = period
        if first_purchase is None or last_purchase is None:
            return DashboardOverviewResponse(
                data_mode=data_mode.value,
                simulation_run_id=simulation_run_id,
                business_timezone=BUSINESS_TIMEZONE_NAME,
                period=DashboardPeriod(
                    start_date=None,
                    end_date_exclusive=None,
                    basis="source_local_date",
                ),
                coverage="NO_DATA",
                sources=[],
            )
        start_date = first_purchase.date()
        end_date_exclusive = last_purchase.date() + timedelta(days=1)

    if end_date_exclusive <= start_date:
        raise ApiError(422, "INVALID_PERIOD", "end_date_exclusive must follow start_date.")

    start_at, end_at = source_local_date_bounds(start_date, end_date_exclusive)
    summaries = get_sales_summary(
        session,
        start_at,
        end_at,
        data_mode=data_mode,
        simulation_run_id=simulation_run_id,
    )
    return DashboardOverviewResponse(
        data_mode=data_mode.value,
        simulation_run_id=simulation_run_id,
        business_timezone=BUSINESS_TIMEZONE_NAME,
        period=DashboardPeriod(
            start_date=start_date,
            end_date_exclusive=end_date_exclusive,
            basis="source_local_date",
        ),
        coverage="AVAILABLE" if summaries else "NO_DATA",
        sources=[
            DashboardSourceMetrics(
                source_id=item.source_id,
                currency=item.currency,
                source_timezone=item.source_timezone,
                total_orders=item.total_orders,
                delivered_orders=item.eligible_orders,
                cancelled_orders=item.cancelled_orders,
                delivered_item_gmv=str(item.delivered_item_gmv),
                average_order_value=(
                    str(item.average_order_value) if item.average_order_value is not None else None
                ),
                cancellation_rate=(
                    str(item.cancellation_rate) if item.cancellation_rate is not None else None
                ),
                metric_version=item.metric_version,
            )
            for item in summaries
        ],
    )
