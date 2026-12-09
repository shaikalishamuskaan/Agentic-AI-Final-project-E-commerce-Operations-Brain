"""Dashboard response contracts."""

from datetime import date
from uuid import UUID

from pydantic import BaseModel


class DashboardPeriod(BaseModel):
    start_date: date | None
    end_date_exclusive: date | None
    basis: str


class DashboardSourceMetrics(BaseModel):
    source_id: str
    currency: str
    source_timezone: str
    total_orders: int
    delivered_orders: int
    cancelled_orders: int
    delivered_item_gmv: str
    average_order_value: str | None
    cancellation_rate: str | None
    metric_version: str


class DashboardOverviewResponse(BaseModel):
    data_mode: str
    simulation_run_id: UUID | None
    business_timezone: str
    period: DashboardPeriod
    coverage: str
    sources: list[DashboardSourceMetrics]
