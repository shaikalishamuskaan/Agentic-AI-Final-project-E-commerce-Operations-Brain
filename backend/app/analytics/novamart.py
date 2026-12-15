"""Deterministic NovaMart v1 business metrics from normalized source tables."""

from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.time import business_date_utc_bounds
from app.database.models import (
    NovaMartCampaign,
    NovaMartCampaignMetric,
    NovaMartCategory,
    NovaMartExperiment,
    NovaMartExperimentVariant,
    NovaMartInventory,
    NovaMartInventoryMovement,
    NovaMartOrder,
    NovaMartOrderItem,
    NovaMartPayment,
    NovaMartProduct,
    NovaMartPromotion,
    NovaMartPurchaseOrder,
    NovaMartRefund,
    NovaMartReview,
    NovaMartStore,
    NovaMartSupplier,
    NovaMartSupportTicket,
    NovaMartWarehouse,
)

BUSINESS_TIMEZONE = ZoneInfo("Asia/Kolkata")
PERIOD_START = date(2026, 9, 2)
PERIOD_END_EXCLUSIVE = date(2026, 12, 1)
MONEY_QUANTUM = Decimal("0.01")


def _period(
    start_date: date | None, end_date_exclusive: date | None
) -> tuple[date, date, datetime, datetime]:
    if (start_date is None) != (end_date_exclusive is None):
        raise ValueError("Both start_date and end_date_exclusive must be supplied together.")
    start = start_date or PERIOD_START
    end = end_date_exclusive or PERIOD_END_EXCLUSIVE
    if end <= start:
        raise ValueError("end_date_exclusive must be after start_date.")
    start_at, end_at = business_date_utc_bounds(start, end)
    return start, end, start_at, end_at


def _money(value: Decimal | int | None) -> str:
    return str((Decimal(value or 0)).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP))


def _aware_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _business_date(value: datetime) -> date:
    return _aware_utc(value).astimezone(BUSINESS_TIMEZONE).date()


def _daily_amounts(rows: list[tuple[datetime, Decimal]]) -> list[dict[str, str]]:
    totals: dict[date, Decimal] = defaultdict(Decimal)
    for timestamp, amount in rows:
        totals[_business_date(timestamp)] += Decimal(amount)
    return [{"date": day.isoformat(), "amount": _money(totals[day])} for day in sorted(totals)]


def get_novamart_analytics(
    session: Session,
    start_date: date | None = None,
    end_date_exclusive: date | None = None,
) -> dict[str, Any]:
    """Return historical KPIs with explicit definitions and known coverage limits."""
    start, end, start_at, end_at = _period(start_date, end_date_exclusive)
    store = session.scalar(select(NovaMartStore).order_by(NovaMartStore.id).limit(1))
    if store is None:
        return {
            "dataset": "novamart-v1",
            "business_name": "EPAM Store",
            "currency": "INR",
            "business_timezone": "Asia/Kolkata",
            "period_start": start.isoformat(),
            "period_end_exclusive": end.isoformat(),
            "coverage": "NO_DATA",
            "record_count": 0,
            "limitations": ["NovaMart historical records have not been imported."],
        }

    order_filter = (NovaMartOrder.ordered_at >= start_at, NovaMartOrder.ordered_at < end_at)
    payment_filter = (
        NovaMartPayment.status == "successful",
        NovaMartPayment.paid_at.is_not(None),
        NovaMartPayment.paid_at >= start_at,
        NovaMartPayment.paid_at < end_at,
    )
    refund_filter = (
        NovaMartRefund.status == "successful",
        NovaMartRefund.processed_at >= start_at,
        NovaMartRefund.processed_at < end_at,
    )
    total_orders = session.scalar(select(func.count(NovaMartOrder.id)).where(*order_filter)) or 0
    order_status = dict(
        session.execute(
            select(NovaMartOrder.status, func.count(NovaMartOrder.id))
            .where(*order_filter)
            .group_by(NovaMartOrder.status)
        ).all()
    )

    successful_payments = list(
        session.execute(
            select(NovaMartPayment.order_id, NovaMartPayment.amount, NovaMartPayment.paid_at)
            .where(*payment_filter)
            .order_by(NovaMartPayment.paid_at, NovaMartPayment.id)
        ).all()
    )
    paid_order_ids = {row.order_id for row in successful_payments}
    gross_revenue = sum((Decimal(row.amount) for row in successful_payments), Decimal(0))
    successful_refunds = list(
        session.execute(
            select(NovaMartRefund.amount, NovaMartRefund.processed_at).where(*refund_filter)
        ).all()
    )
    refund_total = sum((Decimal(row.amount) for row in successful_refunds), Decimal(0))
    net_revenue = gross_revenue - refund_total
    average_order_value = gross_revenue / len(paid_order_ids) if paid_order_ids else None

    paid_order_totals = {
        row.id: Decimal(row.total_amount)
        for row in session.scalars(
            select(NovaMartOrder).where(*order_filter, NovaMartOrder.id.in_(paid_order_ids))
        )
    }
    order_sales_rows = (
        list(
            session.execute(
                select(
                    NovaMartOrderItem.order_id,
                    NovaMartOrderItem.line_total,
                    NovaMartProduct.name,
                    NovaMartCategory.name,
                )
                .join(NovaMartOrder, NovaMartOrder.id == NovaMartOrderItem.order_id)
                .join(NovaMartProduct, NovaMartProduct.id == NovaMartOrderItem.product_id)
                .join(NovaMartCategory, NovaMartCategory.id == NovaMartProduct.category_id)
                .where(
                    *order_filter,
                    NovaMartOrder.id.in_(paid_order_ids),
                )
            ).all()
        )
        if paid_order_ids
        else []
    )
    line_totals: dict[str, Decimal] = defaultdict(Decimal)
    for row in order_sales_rows:
        line_totals[row.order_id] += Decimal(row.line_total)
    product_sales: dict[str, Decimal] = defaultdict(Decimal)
    category_sales: dict[str, Decimal] = defaultdict(Decimal)
    for row in order_sales_rows:
        total = line_totals[row.order_id]
        allocated = (
            (Decimal(row.line_total) * paid_order_totals[row.order_id] / total).quantize(
                MONEY_QUANTUM, rounding=ROUND_HALF_UP
            )
            if total
            else Decimal(0)
        )
        product_sales[row.name] += allocated
        category_sales[row[3]] += allocated

    order_daily = list(
        session.execute(
            select(NovaMartOrder.ordered_at, NovaMartOrder.id).where(*order_filter)
        ).all()
    )
    daily_orders: Counter[date] = Counter(_business_date(row.ordered_at) for row in order_daily)
    daily_revenue = _daily_amounts(
        [(row.paid_at, Decimal(row.amount)) for row in successful_payments]
    )
    paid_revenue_by_category = [
        {"category": name, "revenue": _money(value)}
        for name, value in sorted(category_sales.items(), key=lambda item: (-item[1], item[0]))
    ]
    paid_revenue_by_product = [
        {"product": name, "revenue": _money(value)}
        for name, value in sorted(product_sales.items(), key=lambda item: (-item[1], item[0]))
    ]

    # Separate delivered-item reporting from payment-based sales. These rows are
    # grouped from normalized order -> item -> product -> category relationships.
    delivered_rows = list(
        session.execute(
            select(
                NovaMartOrder.id,
                NovaMartOrder.ordered_at,
                NovaMartOrder.total_amount,
                NovaMartOrderItem.product_id,
                NovaMartProduct.name,
                NovaMartCategory.name,
                NovaMartOrderItem.quantity,
                NovaMartOrderItem.line_total,
            )
            .join(NovaMartOrderItem, NovaMartOrderItem.order_id == NovaMartOrder.id)
            .join(NovaMartProduct, NovaMartProduct.id == NovaMartOrderItem.product_id)
            .join(NovaMartCategory, NovaMartCategory.id == NovaMartProduct.category_id)
            .where(*order_filter, NovaMartOrder.status == "delivered")
            .order_by(NovaMartOrder.id, NovaMartOrderItem.id)
        ).all()
    )
    delivered_order_count = int(order_status.get("delivered", 0))
    delivered_category_sales: dict[str, Decimal] = defaultdict(Decimal)
    delivered_category_orders: dict[str, set[str]] = defaultdict(set)
    delivered_product_sales: dict[str, Decimal] = defaultdict(Decimal)
    delivered_product_orders: dict[str, set[str]] = defaultdict(set)
    delivered_product_qty: Counter[str] = Counter()
    delivered_months: dict[str, dict[str, Any]] = {}
    delivered_years: dict[str, dict[str, Any]] = {}
    delivered_total = Decimal(0)
    delivered_by_order: dict[str, list[tuple[Any, ...]]] = defaultdict(list)
    for row in delivered_rows:
        delivered_by_order[row.id].append(row)
    for order_rows in delivered_by_order.values():
        line_sum = sum((Decimal(row.line_total) for row in order_rows), Decimal(0))
        order_total = Decimal(order_rows[0].total_amount)
        allocated: list[Decimal] = []
        for row in order_rows[:-1]:
            share = (
                (Decimal(row.line_total) * order_total / line_sum).quantize(
                    MONEY_QUANTUM, rounding=ROUND_HALF_UP
                )
                if line_sum
                else Decimal(0)
            )
            allocated.append(share)
        allocated.append(order_total - sum(allocated, Decimal(0)))
        for row, amount in zip(order_rows, allocated, strict=True):
            order_id = row.id
            ordered_at = row.ordered_at
            product_id = row.product_id
            category = row[5]
            quantity = row.quantity
            delivered_total += amount
            delivered_category_sales[category] += amount
            delivered_category_orders[category].add(order_id)
            delivered_product_sales[product_id] += amount
            delivered_product_orders[product_id].add(order_id)
            delivered_product_qty[product_id] += int(quantity)
            month = _business_date(ordered_at).strftime("%Y-%m")
            bucket = delivered_months.setdefault(month, {"revenue": Decimal(0), "orders": set()})
            bucket["revenue"] += amount
            bucket["orders"].add(order_id)
            year = str(_business_date(ordered_at).year)
            annual = delivered_years.setdefault(year, {"revenue": Decimal(0), "orders": set()})
            annual["revenue"] += amount
            annual["orders"].add(order_id)

    product_labels = dict(session.execute(select(NovaMartProduct.id, NovaMartProduct.name)).all())
    category_rows = [
        {
            "category": category,
            "revenue": _money(value),
            "orders": len(delivered_category_orders[category]),
            "share_pct": str((value / delivered_total * 100).quantize(Decimal("0.01")))
            if delivered_total
            else "0.00",
        }
        for category, value in sorted(
            delivered_category_sales.items(), key=lambda pair: (-pair[1], pair[0])
        )
    ]
    product_categories = dict(
        session.execute(
            select(NovaMartProduct.id, NovaMartCategory.name).join(
                NovaMartCategory, NovaMartCategory.id == NovaMartProduct.category_id
            )
        ).all()
    )
    product_rows = [
        {
            "product_id": product_id,
            "product": product_labels[product_id],
            "category": product_categories[product_id],
            "quantity": delivered_product_qty[product_id],
            "revenue": _money(value),
            "orders": len(delivered_product_orders[product_id]),
            "share_pct": str((value / delivered_total * 100).quantize(Decimal("0.01")))
            if delivered_total
            else "0.00",
        }
        for product_id, value in sorted(
            delivered_product_sales.items(), key=lambda pair: (-pair[1], pair[0])
        )
    ]
    delivered_monthly = [
        {"month": month, "revenue": _money(values["revenue"]), "orders": len(values["orders"])}
        for month, values in sorted(delivered_months.items())
    ]
    delivered_yearly = [
        {"year": year, "revenue": _money(values["revenue"]), "orders": len(values["orders"])}
        for year, values in sorted(delivered_years.items())
    ]
    single_item_orders = (
        select(NovaMartOrderItem.order_id)
        .group_by(NovaMartOrderItem.order_id)
        .having(func.count(NovaMartOrderItem.id) == 1)
    )
    refund_product_rows = list(
        session.execute(
            select(
                NovaMartOrderItem.product_id,
                func.sum(NovaMartRefund.amount),
                func.count(NovaMartRefund.id),
            )
            .join(NovaMartRefund, NovaMartRefund.order_id == NovaMartOrderItem.order_id)
            .join(NovaMartOrder, NovaMartOrder.id == NovaMartRefund.order_id)
            .where(
                *refund_filter,
                NovaMartOrder.ordered_at >= start_at,
                NovaMartOrder.ordered_at < end_at,
                NovaMartRefund.status == "successful",
                NovaMartOrderItem.order_id.in_(single_item_orders),
            )
            .group_by(NovaMartOrderItem.product_id)
        ).all()
    )
    refunds_by_product = [
        {
            "product_id": row[0],
            "product": product_labels[row[0]],
            "category": product_categories[row[0]],
            "refund_amount": _money(row[1]),
            "refund_count": int(row[2]),
        }
        for row in sorted(
            refund_product_rows, key=lambda value: (-Decimal(value[1] or 0), value[0])
        )
    ]

    latest_stock_at = session.scalar(select(func.max(NovaMartInventory.updated_at)))
    latest_inventory = (
        list(
            session.execute(
                select(
                    NovaMartProduct.name,
                    NovaMartWarehouse.name,
                    NovaMartInventory.quantity_on_hand,
                    NovaMartInventory.reorder_level,
                    NovaMartInventory.updated_at,
                )
                .join(NovaMartProduct, NovaMartProduct.id == NovaMartInventory.product_id)
                .join(NovaMartWarehouse, NovaMartWarehouse.id == NovaMartInventory.warehouse_id)
                .where(NovaMartInventory.updated_at == latest_stock_at)
                .order_by(NovaMartProduct.name, NovaMartWarehouse.name)
            ).all()
        )
        if latest_stock_at is not None
        else []
    )
    low_stock = [row for row in latest_inventory if row.quantity_on_hand <= row.reorder_level]
    stock_by_warehouse: dict[str, int] = defaultdict(int)
    for row in latest_inventory:
        stock_by_warehouse[row[1]] += row.quantity_on_hand
    movement_rows = session.execute(
        select(
            NovaMartInventoryMovement.movement_type,
            func.count(NovaMartInventoryMovement.id),
            func.sum(NovaMartInventoryMovement.quantity),
        )
        .where(
            NovaMartInventoryMovement.created_at >= start_at,
            NovaMartInventoryMovement.created_at < end_at,
        )
        .group_by(NovaMartInventoryMovement.movement_type)
    ).all()
    purchase_orders = list(
        session.scalars(
            select(NovaMartPurchaseOrder).where(
                NovaMartPurchaseOrder.created_at >= start_at,
                NovaMartPurchaseOrder.created_at < end_at,
            )
        )
    )
    supplier_names = dict(session.execute(select(NovaMartSupplier.id, NovaMartSupplier.name)).all())
    delay_days: dict[str, list[int]] = defaultdict(list)
    late_purchase_orders = 0
    for purchase_order in purchase_orders:
        delay = (
            _aware_utc(purchase_order.received_at) - _aware_utc(purchase_order.expected_delivery)
        ).days
        if delay > 0:
            late_purchase_orders += 1
            delay_days[supplier_names[purchase_order.supplier_id]].append(delay)

    campaign_rows = list(
        session.execute(
            select(
                NovaMartCampaign.name,
                NovaMartCampaign.channel,
                func.sum(NovaMartCampaignMetric.spend),
                func.sum(NovaMartCampaignMetric.impressions),
                func.sum(NovaMartCampaignMetric.clicks),
                func.sum(NovaMartCampaignMetric.conversions),
                func.sum(NovaMartCampaignMetric.attributed_revenue),
            )
            .join(NovaMartCampaignMetric, NovaMartCampaignMetric.campaign_id == NovaMartCampaign.id)
            .where(
                NovaMartCampaignMetric.metric_date >= start,
                NovaMartCampaignMetric.metric_date < end,
            )
            .group_by(NovaMartCampaign.name, NovaMartCampaign.channel)
            .order_by(NovaMartCampaign.name)
        ).all()
    )
    campaign_metrics = []
    for row in campaign_rows:
        spend = Decimal(row[2] or 0)
        attributed = Decimal(row[6] or 0)
        campaign_metrics.append(
            {
                "campaign": row[0],
                "channel": row[1],
                "spend": _money(spend),
                "impressions": int(row[3] or 0),
                "clicks": int(row[4] or 0),
                "conversions": int(row[5] or 0),
                "attributed_revenue": _money(attributed),
                "roas": str((attributed / spend).quantize(Decimal("0.0001"))) if spend else None,
            }
        )
    total_spend = sum((Decimal(row[2] or 0) for row in campaign_rows), Decimal(0))
    total_attributed = sum((Decimal(row[6] or 0) for row in campaign_rows), Decimal(0))
    total_impressions = sum(int(row[3] or 0) for row in campaign_rows)
    total_clicks = sum(int(row[4] or 0) for row in campaign_rows)
    total_conversions = sum(int(row[5] or 0) for row in campaign_rows)

    payment_rows = list(
        session.execute(
            select(
                NovaMartPayment.status,
                NovaMartPayment.payment_method,
                NovaMartPayment.failure_reason,
                NovaMartPayment.order_id,
            ).where(
                NovaMartPayment.attempted_at >= start_at,
                NovaMartPayment.attempted_at < end_at,
            )
        ).all()
    )
    failed_payments = [row for row in payment_rows if row.status != "successful"]
    order_attempts = Counter(row.order_id for row in payment_rows)
    retry_orders = sum(1 for count in order_attempts.values() if count > 1)
    payment_methods = Counter(row.payment_method for row in payment_rows)
    failure_reasons = Counter(row.failure_reason for row in failed_payments if row.failure_reason)

    ticket_rows = list(
        session.scalars(
            select(NovaMartSupportTicket).where(
                NovaMartSupportTicket.created_at >= start_at,
                NovaMartSupportTicket.created_at < end_at,
            )
        )
    )
    ticket_categories = Counter(ticket.category for ticket in ticket_rows)
    ticket_statuses = Counter(ticket.status for ticket in ticket_rows)
    resolution_hours = [
        (_aware_utc(ticket.resolved_at) - _aware_utc(ticket.created_at)).total_seconds() / 3600
        for ticket in ticket_rows
        if ticket.resolved_at is not None
    ]
    review_rows = list(
        session.execute(
            select(NovaMartReview.rating, NovaMartProduct.name)
            .join(NovaMartProduct, NovaMartProduct.id == NovaMartReview.product_id)
            .where(NovaMartReview.created_at >= start_at, NovaMartReview.created_at < end_at)
        ).all()
    )
    review_counts_by_product = [
        {
            "product_id": row.id,
            "product": row.name,
            "review_count": int(row.review_count),
            "average_rating": (
                round(float(row.average_rating), 2) if row.average_rating is not None else None
            ),
        }
        for row in session.execute(
            select(
                NovaMartProduct.id,
                NovaMartProduct.name,
                func.count(NovaMartReview.id).label("review_count"),
                func.avg(NovaMartReview.rating).label("average_rating"),
            )
            .select_from(NovaMartProduct)
            .outerjoin(
                NovaMartReview,
                and_(
                    NovaMartReview.product_id == NovaMartProduct.id,
                    NovaMartReview.created_at >= start_at,
                    NovaMartReview.created_at < end_at,
                ),
            )
            .group_by(NovaMartProduct.id, NovaMartProduct.name)
            .order_by(func.count(NovaMartReview.id), NovaMartProduct.name)
        ).all()
    ]
    rating_counts = Counter(int(row.rating) for row in review_rows)
    rating_by_product: dict[str, list[int]] = defaultdict(list)
    for row in review_rows:
        rating_by_product[row.name].append(int(row.rating))
    defective_refunds = list(
        session.execute(
            select(NovaMartRefund.amount).where(
                NovaMartRefund.reason == "defective_product",
                NovaMartRefund.status == "successful",
                NovaMartRefund.processed_at >= start_at,
                NovaMartRefund.processed_at < end_at,
            )
        ).scalars()
    )
    product_names = dict(session.execute(select(NovaMartProduct.id, NovaMartProduct.name)).all())
    tickets_by_product = Counter(
        product_names[ticket.product_id]
        for ticket in ticket_rows
        if ticket.product_id in product_names
    )

    promo_rows = (
        list(
            session.execute(
                select(
                    NovaMartPromotion.code,
                    func.count(func.distinct(NovaMartOrder.id)),
                    func.sum(NovaMartOrder.total_amount),
                )
                .join(NovaMartOrder, NovaMartOrder.promotion_id == NovaMartPromotion.id)
                .where(
                    *order_filter,
                    NovaMartOrder.id.in_(paid_order_ids) if paid_order_ids else False,
                )
                .group_by(NovaMartPromotion.code)
                .order_by(NovaMartPromotion.code)
            ).all()
        )
        if paid_order_ids
        else []
    )
    experiments = list(
        session.execute(
            select(
                NovaMartExperiment.name,
                NovaMartExperiment.status,
                NovaMartExperimentVariant.name,
                NovaMartExperimentVariant.traffic_percentage,
            )
            .join(
                NovaMartExperimentVariant,
                NovaMartExperimentVariant.experiment_id == NovaMartExperiment.id,
                isouter=True,
            )
            .order_by(NovaMartExperiment.name, NovaMartExperimentVariant.name)
        ).all()
    )
    experiment_summary: dict[str, dict[str, Any]] = {}
    for row in experiments:
        experiment = experiment_summary.setdefault(row[0], {"status": row[1], "variants": []})
        if row[2] is not None:
            experiment["variants"].append({"name": row[2], "traffic_percentage": str(row[3])})

    order_count_daily = [
        {"date": day.isoformat(), "orders": count} for day, count in sorted(daily_orders.items())
    ]
    average_resolution = sum(resolution_hours) / len(resolution_hours) if resolution_hours else None
    average_rating = (
        sum(int(row.rating) for row in review_rows) / len(review_rows) if review_rows else None
    )
    currency = store.currency
    return {
        "dataset": "novamart-v1",
        "business_name": store.name,
        "currency": currency,
        "business_timezone": store.timezone,
        "period_start": start.isoformat(),
        "period_end_exclusive": end.isoformat(),
        "coverage": "AVAILABLE",
        "record_count": total_orders,
        "sales": {
            "total_orders": int(total_orders),
            "paid_orders": len(paid_order_ids),
            "delivered_orders": delivered_order_count,
            "gross_revenue": _money(gross_revenue),
            "successful_refunds": _money(refund_total),
            "net_revenue": _money(net_revenue),
            "average_paid_order_value": (
                _money(average_order_value) if average_order_value is not None else None
            ),
            "orders_by_status": order_status,
            "orders_by_business_date": order_count_daily,
            "paid_revenue_by_business_date": daily_revenue,
            "paid_revenue_by_category": paid_revenue_by_category,
            "paid_revenue_by_product": paid_revenue_by_product,
            "delivered_item_sales": _money(delivered_total),
            "delivered_revenue_by_category": category_rows,
            "delivered_revenue_by_product": product_rows,
            "delivered_revenue_by_month": delivered_monthly,
            "delivered_revenue_by_year": delivered_yearly,
            "refunds_by_product": refunds_by_product,
            "definitions": {
                "gross_revenue": "Paid sales before refunds; discounts are included.",
                "net_revenue": "Paid sales minus successful refunds.",
                "average_paid_order_value": "Paid revenue divided by distinct paid orders.",
                "product_category_revenue": "Paid sales split by item line value.",
                "delivered_item_sales": (
                    "Delivered order total after discounts, allocated to item lines by their "
                    "line_total proportions; it is not profit."
                ),
                "refunds_by_product": (
                    "Product attribution is limited to successful refunds on single-item "
                    "orders; mixed-item orders cannot be assigned to one product."
                ),
                "profit": "Not available because full product cost history is missing.",
            },
        },
        "inventory": {
            "snapshot_at": latest_stock_at.isoformat() if latest_stock_at else None,
            "product_warehouse_rows": len(latest_inventory),
            "units_on_hand": sum(int(row.quantity_on_hand) for row in latest_inventory),
            "low_stock_rows": len(low_stock),
            "out_of_stock_rows": sum(1 for row in latest_inventory if row.quantity_on_hand == 0),
            "low_stock_products": [
                {
                    "product": row[0],
                    "warehouse": row[1],
                    "quantity_on_hand": int(row[2]),
                    "reorder_level": int(row[3]),
                }
                for row in low_stock
            ],
            "units_by_warehouse": dict(stock_by_warehouse),
            "movements_by_type": [
                {"type": row[0], "movement_count": int(row[1]), "quantity_total": int(row[2] or 0)}
                for row in movement_rows
            ],
            "purchase_orders": len(purchase_orders),
            "late_purchase_orders": late_purchase_orders,
            "average_supplier_delay_days": {
                name: round(sum(days) / len(days), 2) for name, days in delay_days.items()
            },
            "limitations": [
                "Inventory is a single latest snapshot, not daily historical balances.",
                "Stock movement records do not estimate lost sales.",
            ],
        },
        "marketing": {
            "spend": _money(total_spend),
            "impressions": total_impressions,
            "clicks": total_clicks,
            "conversions": total_conversions,
            "attributed_revenue": _money(total_attributed),
            "roas": str((total_attributed / total_spend).quantize(Decimal("0.0001")))
            if total_spend
            else None,
            "campaigns": campaign_metrics,
            "limitation": "Campaign attribution does not prove ads caused sales.",
        },
        "payments": {
            "attempts": len(payment_rows),
            "successful_attempts": sum(row.status == "successful" for row in payment_rows),
            "failed_attempts": len(failed_payments),
            "failure_rate": str(
                (Decimal(len(failed_payments)) / len(payment_rows) * 100).quantize(Decimal("0.01"))
            )
            if payment_rows
            else None,
            "orders_with_multiple_attempts": retry_orders,
            "attempts_by_method": dict(payment_methods),
            "failures_by_reason": dict(failure_reasons),
        },
        "customer_experience": {
            "tickets": len(ticket_rows),
            "tickets_by_status": dict(ticket_statuses),
            "tickets_by_category": dict(ticket_categories),
            "resolved_tickets_with_duration": len(resolution_hours),
            "average_resolution_hours": round(average_resolution, 2)
            if average_resolution is not None
            else None,
            "reviews": len(review_rows),
            "average_rating": round(average_rating, 2) if average_rating is not None else None,
            "negative_reviews_rating_1_or_2": sum(rating_counts[score] for score in (1, 2)),
            "reviews_by_rating": dict(rating_counts),
            "ratings_by_product": {
                name: round(sum(values) / len(values), 2)
                for name, values in rating_by_product.items()
            },
            "review_counts_by_product": review_counts_by_product,
            "defective_product_refunds": len(defective_refunds),
            "defective_product_refund_amount": _money(sum(defective_refunds, Decimal(0))),
            "product_linked_ticket_count": sum(tickets_by_product.values()),
            "tickets_by_product": dict(tickets_by_product),
            "limitation": "Refunds lack product IDs, so mixed orders are not assigned to products.",
        },
        "promotions": {
            "paid_redemptions": sum(int(row[1]) for row in promo_rows),
            "paid_revenue": _money(sum((Decimal(row[2] or 0) for row in promo_rows), Decimal(0))),
            "by_code": [
                {"code": row[0], "paid_orders": int(row[1]), "paid_revenue": _money(row[2])}
                for row in promo_rows
            ],
            "limitation": "Promotion-linked sales do not prove the promotion caused extra sales.",
        },
        "experiments": {
            "experiments": [
                {"name": name, **details} for name, details in sorted(experiment_summary.items())
            ],
            "outcome_metrics_available": False,
            "limitation": "The dataset has no experiment results for comparing variants.",
        },
        "limitations": [
            "NovaMart is generated sample data, not real EPAM Store transactions.",
            "This one-store dataset covers 2026-09-02 through 2026-11-30 only.",
            "Profit is omitted because full product cost history is unavailable.",
        ],
    }
