"""Seeded generators for sales, inventory, campaign, payment, and support events."""

import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.core.time import business_date_utc_bounds
from app.simulation.schemas import SimulationConfig

GENERATOR_VERSION = "operations-generators-v2"
MAX_EVENTS_PER_RUN = 50_000


@dataclass(frozen=True)
class GeneratedEvent:
    event_key: str
    event_type: str
    entity_key: str
    occurred_at: datetime
    payload: dict[str, Any]


def _business_midnight(day: date) -> datetime:
    return business_date_utc_bounds(day, day + timedelta(days=1))[0]


def generate_events(configuration: SimulationConfig, seed: int) -> list[GeneratedEvent]:
    """Create deterministic structured events for one scenario version and seed."""
    estimated = configuration.duration_days * (
        len(configuration.products) * 5
        + len(configuration.campaigns) * 2
        + configuration.tickets_per_day * 2
    )
    if estimated > MAX_EVENTS_PER_RUN:
        raise ValueError(f"Scenario would generate more than {MAX_EVENTS_PER_RUN} events.")

    randomizer = random.Random(seed)
    events: list[GeneratedEvent] = []
    on_hand = {product.product_key: product.opening_stock for product in configuration.products}
    paused = {campaign.campaign_key: False for campaign in configuration.campaigns}

    for day_index in range(configuration.duration_days):
        event_day = configuration.start_date + timedelta(days=day_index)
        occurred_at = _business_midnight(event_day)

        for product in configuration.products:
            prior_stock = on_hand[product.product_key]
            demand = randomizer.randint(0, product.max_daily_demand)
            fulfilled = min(prior_stock, demand)
            closing_stock = prior_stock - fulfilled
            lost_units = demand - fulfilled
            simulated_views = demand * randomizer.randint(1, 4) if demand else 0
            base_payload: dict[str, Any] = {
                "product_key": product.product_key,
                "source_product_id": product.source_product_id,
                "source_warehouse_id": product.source_warehouse_id,
                "business_date": event_day.isoformat(),
                "currency": configuration.currency,
                "unit_price": str(product.unit_price),
                "demand_units": demand,
                "fulfilled_units": fulfilled,
                "lost_units": lost_units,
                "reorder_level": product.reorder_level,
            }
            events.append(
                GeneratedEvent(
                    event_key=f"inventory-movement:{day_index}:{product.product_key}",
                    event_type="inventory.movement",
                    entity_key=product.product_key,
                    occurred_at=occurred_at,
                    payload={
                        **base_payload,
                        "movement_type": "simulated_demand",
                        "units_delta": -fulfilled,
                    },
                )
            )
            events.append(
                GeneratedEvent(
                    event_key=f"inventory-snapshot:{day_index}:{product.product_key}",
                    event_type="inventory.snapshot",
                    entity_key=product.product_key,
                    occurred_at=occurred_at,
                    payload={
                        **base_payload,
                        "opening_stock": prior_stock,
                        "on_hand": closing_stock,
                        "is_stockout": closing_stock == 0,
                    },
                )
            )
            order_count = (
                randomizer.randint(max(1, (fulfilled + 2) // 3), fulfilled) if fulfilled else 0
            )
            successful_orders = sum(
                1 for _ in range(order_count) if randomizer.randrange(10_000) < 9_500
            )
            failed_orders = order_count - successful_orders
            paid_units = round(fulfilled * successful_orders / order_count) if order_count else 0
            revenue = product.unit_price * paid_units
            events.append(
                GeneratedEvent(
                    event_key=f"sales-daily:{day_index}:{product.product_key}",
                    event_type="sales.daily",
                    entity_key=product.product_key,
                    occurred_at=occurred_at,
                    payload={
                        "product_key": product.product_key,
                        "source_product_id": product.source_product_id,
                        "business_date": event_day.isoformat(),
                        "currency": configuration.currency,
                        "total_orders": order_count,
                        "paid_orders": successful_orders,
                        "units_sold": fulfilled,
                        "paid_units": paid_units,
                        "gross_revenue": str(revenue),
                        "net_revenue": str(revenue),
                    },
                )
            )
            events.append(
                GeneratedEvent(
                    event_key=f"payment-daily:{day_index}:{product.product_key}",
                    event_type="payment.daily",
                    entity_key=product.product_key,
                    occurred_at=occurred_at,
                    payload={
                        "product_key": product.product_key,
                        "source_product_id": product.source_product_id,
                        "business_date": event_day.isoformat(),
                        "currency": configuration.currency,
                        "attempts": order_count,
                        "successful_attempts": successful_orders,
                        "failed_attempts": failed_orders,
                        "failure_reasons": (
                            {"simulated_decline": failed_orders} if failed_orders else {}
                        ),
                    },
                )
            )
            events.append(
                GeneratedEvent(
                    event_key=f"product-funnel:{day_index}:{product.product_key}",
                    event_type="product.funnel",
                    entity_key=product.product_key,
                    occurred_at=occurred_at,
                    payload={
                        "product_key": product.product_key,
                        "source_product_id": product.source_product_id,
                        "business_date": event_day.isoformat(),
                        "views": simulated_views,
                        "stock_blocked_purchase_intents": lost_units,
                        "fulfilled_purchase_intents": fulfilled,
                        "currency": configuration.currency,
                    },
                )
            )
            on_hand[product.product_key] = closing_stock

        for campaign in configuration.campaigns:
            should_pause = campaign.pause_on_day == day_index
            if should_pause:
                paused[campaign.campaign_key] = True
                events.append(
                    GeneratedEvent(
                        event_key=f"campaign-status:{day_index}:{campaign.campaign_key}",
                        event_type="campaign.status",
                        entity_key=campaign.campaign_key,
                        occurred_at=occurred_at,
                        payload={"status": "PAUSED", "channel": campaign.channel},
                    )
                )
            impressions = (
                0
                if paused[campaign.campaign_key]
                else randomizer.randint(campaign.daily_impressions // 2, campaign.daily_impressions)
            )
            clicks = impressions * campaign.click_rate_bps // 10_000
            conversions = clicks * campaign.conversion_rate_bps // 10_000
            events.append(
                GeneratedEvent(
                    event_key=f"campaign-metric:{day_index}:{campaign.campaign_key}",
                    event_type="campaign.metric",
                    entity_key=campaign.campaign_key,
                    occurred_at=occurred_at,
                    payload={
                        "campaign_key": campaign.campaign_key,
                        "source_campaign_id": campaign.source_campaign_id,
                        "channel": campaign.channel,
                        "status": "PAUSED" if paused[campaign.campaign_key] else "ACTIVE",
                        "currency": configuration.currency,
                        "spend": str(
                            Decimal("0")
                            if paused[campaign.campaign_key]
                            else campaign.spend_per_day
                        ),
                        "impressions": impressions,
                        "clicks": clicks,
                        "conversions": conversions,
                    },
                )
            )

        for ticket_index in range(configuration.tickets_per_day):
            category = randomizer.choice(configuration.support_categories)
            priority = randomizer.choice(("LOW", "NORMAL", "HIGH"))
            entity_key = f"ticket-{day_index:03d}-{ticket_index:03d}"
            events.append(
                GeneratedEvent(
                    event_key=f"support-ticket:{entity_key}",
                    event_type="support.ticket",
                    entity_key=entity_key,
                    occurred_at=occurred_at,
                    payload={
                        "category": category,
                        "priority": priority,
                        "status": "OPEN",
                        "description": f"Synthetic customer report: {category} issue.",
                        "narrative_provider": "template",
                        "narrative_version": "support-template-v1",
                    },
                )
            )
            events.append(
                GeneratedEvent(
                    event_key=f"support-event-opened:{entity_key}",
                    event_type="support.event",
                    entity_key=entity_key,
                    occurred_at=occurred_at,
                    payload={"status": "OPEN", "event_type": "TICKET_CREATED"},
                )
            )

    return events
