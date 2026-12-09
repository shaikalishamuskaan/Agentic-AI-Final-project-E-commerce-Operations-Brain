"""Deterministic commerce KPIs with explicit status, currency and origin rules."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import case, extract, func, literal, select
from sqlalchemy.orm import Session

from app.analytics.provenance import DataMode, provenance_clause
from app.database.models.commerce import DatasetSource, Order, OrderItem, Product

ELIGIBLE_GMV_ORDER_STATUSES = ("delivered",)
CANCELLED_ORDER_STATUS = "canceled"


@dataclass(frozen=True)
class SalesSummary:
    source_id: str
    currency: str
    source_timezone: str
    period_start: datetime
    period_end_exclusive: datetime
    total_orders: int
    eligible_orders: int
    cancelled_orders: int
    delivered_item_gmv: Decimal
    average_order_value: Decimal | None
    cancellation_rate: Decimal | None
    data_mode: DataMode
    metric_version: str = "commerce-kpis-v1"


@dataclass(frozen=True)
class SalesTrendBucket:
    source_id: str
    currency: str
    source_timezone: str
    month: date
    delivered_orders: int
    delivered_item_gmv: Decimal


@dataclass(frozen=True)
class ProductCategorySummary:
    source_id: str
    currency: str
    source_timezone: str
    category: str
    delivered_orders: int
    delivered_item_gmv: Decimal


def get_sales_summary(
    session: Session,
    period_start: datetime,
    period_end_exclusive: datetime,
    *,
    data_mode: DataMode = DataMode.HISTORICAL,
    simulation_run_id: UUID | None = None,
    currency: str | None = None,
) -> list[SalesSummary]:
    """Return independent currency/timezone aggregates; never combine currencies.

    Period datetimes are naive source-local bounds. For Olist, the source schema
    has no timezone information, so this function preserves that limitation.
    GMV includes delivered order-item prices only and excludes freight. Order
    count includes every status; cancellation rate is canceled / all orders.
    """
    if period_start.tzinfo is not None or period_end_exclusive.tzinfo is not None:
        raise ValueError("Period bounds must be naive source-local timestamps.")
    if period_end_exclusive <= period_start:
        raise ValueError("period_end_exclusive must be after period_start")

    source_fields = (
        DatasetSource.source_id,
        DatasetSource.currency,
        DatasetSource.source_timezone,
    )
    order_filters = (
        Order.purchase_at >= period_start,
        Order.purchase_at < period_end_exclusive,
        provenance_clause(Order, data_mode, simulation_run_id),
    )
    if currency is not None:
        order_filters += (DatasetSource.currency == currency,)
    order_counts = session.execute(
        select(
            *source_fields,
            func.count(Order.id),
            func.sum(case((Order.status.in_(ELIGIBLE_GMV_ORDER_STATUSES), 1), else_=0)),
            func.sum(case((Order.status == CANCELLED_ORDER_STATUS, 1), else_=0)),
        )
        .join(DatasetSource, DatasetSource.source_id == Order.dataset_source_id)
        .where(*order_filters)
        .group_by(*source_fields)
    ).all()

    item_filters = (
        Order.purchase_at >= period_start,
        Order.purchase_at < period_end_exclusive,
        Order.status.in_(ELIGIBLE_GMV_ORDER_STATUSES),
        OrderItem.dataset_source_id == Order.dataset_source_id,
        OrderItem.dataset_source_id == DatasetSource.source_id,
        OrderItem.currency == DatasetSource.currency,
        provenance_clause(Order, data_mode, simulation_run_id),
        provenance_clause(OrderItem, data_mode, simulation_run_id),
    )
    if currency is not None:
        item_filters += (DatasetSource.currency == currency,)
    gmv_rows = session.execute(
        select(*source_fields, func.coalesce(func.sum(OrderItem.price), 0))
        .select_from(OrderItem)
        .join(Order, Order.id == OrderItem.order_id)
        .join(DatasetSource, DatasetSource.source_id == OrderItem.dataset_source_id)
        .where(*item_filters)
        .group_by(*source_fields)
    ).all()
    gmv_by_source = {(row[0], row[1], row[2]): Decimal(row[3]) for row in gmv_rows}

    summaries = []
    for row in order_counts:
        source_id, row_currency, timezone_name, total, eligible, cancelled = row
        if row_currency is None:
            raise ValueError("A currency is required for every commerce source.")
        total_orders = int(total)
        eligible_orders = int(eligible or 0)
        cancelled_orders = int(cancelled or 0)
        gmv = gmv_by_source.get((source_id, row_currency, timezone_name), Decimal("0"))
        summaries.append(
            SalesSummary(
                currency=row_currency,
                source_id=source_id,
                source_timezone=timezone_name,
                period_start=period_start,
                period_end_exclusive=period_end_exclusive,
                total_orders=total_orders,
                eligible_orders=eligible_orders,
                cancelled_orders=cancelled_orders,
                delivered_item_gmv=gmv,
                average_order_value=(gmv / eligible_orders if eligible_orders else None),
                cancellation_rate=(
                    Decimal(cancelled_orders) / Decimal(total_orders) if total_orders else None
                ),
                data_mode=data_mode,
            )
        )
    return sorted(
        summaries,
        key=lambda summary: (summary.source_id, summary.currency, summary.source_timezone),
    )


def get_sales_trend(
    session: Session,
    period_start: datetime,
    period_end_exclusive: datetime,
    *,
    data_mode: DataMode = DataMode.HISTORICAL,
    simulation_run_id: UUID | None = None,
    currency: str | None = None,
) -> list[SalesTrendBucket]:
    """Aggregate delivered order-item GMV and delivered orders by source-local month."""
    if period_start.tzinfo is not None or period_end_exclusive.tzinfo is not None:
        raise ValueError("Period bounds must be naive source-local timestamps.")
    if period_end_exclusive <= period_start:
        raise ValueError("period_end_exclusive must be after period_start")

    year = extract("year", Order.purchase_at)
    month = extract("month", Order.purchase_at)
    filters = (
        Order.purchase_at >= period_start,
        Order.purchase_at < period_end_exclusive,
        Order.status.in_(ELIGIBLE_GMV_ORDER_STATUSES),
        OrderItem.dataset_source_id == Order.dataset_source_id,
        OrderItem.dataset_source_id == DatasetSource.source_id,
        OrderItem.currency == DatasetSource.currency,
        provenance_clause(Order, data_mode, simulation_run_id),
        provenance_clause(OrderItem, data_mode, simulation_run_id),
    )
    if currency is not None:
        filters += (DatasetSource.currency == currency,)
    rows = session.execute(
        select(
            DatasetSource.source_id,
            DatasetSource.currency,
            DatasetSource.source_timezone,
            year,
            month,
            func.count(func.distinct(Order.id)),
            func.coalesce(func.sum(OrderItem.price), 0),
        )
        .select_from(OrderItem)
        .join(Order, Order.id == OrderItem.order_id)
        .join(DatasetSource, DatasetSource.source_id == Order.dataset_source_id)
        .where(*filters)
        .group_by(
            DatasetSource.source_id,
            DatasetSource.currency,
            DatasetSource.source_timezone,
            year,
            month,
        )
        .order_by(
            DatasetSource.source_id,
            DatasetSource.currency,
            year,
            month,
        )
    ).all()
    return [
        SalesTrendBucket(
            source_id=row[0],
            currency=row[1],
            source_timezone=row[2],
            month=date(int(row[3]), int(row[4]), 1),
            delivered_orders=int(row[5]),
            delivered_item_gmv=Decimal(row[6]),
        )
        for row in rows
    ]


def get_product_category_summary(
    session: Session,
    period_start: datetime,
    period_end_exclusive: datetime,
    *,
    data_mode: DataMode = DataMode.HISTORICAL,
    simulation_run_id: UUID | None = None,
    currency: str | None = None,
) -> list[ProductCategorySummary]:
    """Rank delivered item revenue by translated category, source, and currency."""
    if period_start.tzinfo is not None or period_end_exclusive.tzinfo is not None:
        raise ValueError("Period bounds must be naive source-local timestamps.")
    if period_end_exclusive <= period_start:
        raise ValueError("period_end_exclusive must be after period_start")

    category = func.coalesce(
        Product.category_name_english,
        Product.category_name_source,
        literal("Unmapped category"),
    )
    filters = (
        Order.purchase_at >= period_start,
        Order.purchase_at < period_end_exclusive,
        Order.status.in_(ELIGIBLE_GMV_ORDER_STATUSES),
        OrderItem.dataset_source_id == Order.dataset_source_id,
        OrderItem.currency == DatasetSource.currency,
        Product.dataset_source_id == OrderItem.dataset_source_id,
        provenance_clause(Order, data_mode, simulation_run_id),
        provenance_clause(OrderItem, data_mode, simulation_run_id),
        provenance_clause(Product, data_mode, simulation_run_id),
    )
    if currency is not None:
        filters += (DatasetSource.currency == currency,)
    rows = session.execute(
        select(
            DatasetSource.source_id,
            DatasetSource.currency,
            DatasetSource.source_timezone,
            category,
            func.count(func.distinct(Order.id)),
            func.coalesce(func.sum(OrderItem.price), 0),
        )
        .select_from(OrderItem)
        .join(Order, Order.id == OrderItem.order_id)
        .join(Product, Product.id == OrderItem.product_id)
        .join(DatasetSource, DatasetSource.source_id == Order.dataset_source_id)
        .where(*filters)
        .group_by(
            DatasetSource.source_id,
            DatasetSource.currency,
            DatasetSource.source_timezone,
            category,
        )
        .order_by(
            DatasetSource.source_id,
            DatasetSource.currency,
            func.sum(OrderItem.price).desc(),
            category,
        )
    ).all()
    return [
        ProductCategorySummary(
            source_id=row[0],
            currency=row[1],
            source_timezone=row[2],
            category=row[3],
            delivered_orders=int(row[4]),
            delivered_item_gmv=Decimal(row[5]),
        )
        for row in rows
    ]
