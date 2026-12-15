"""Seeded generators for inventory, campaign, and support events."""

import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.core.time import business_date_utc_bounds
from app.simulation.schemas import SimulationConfig

GENERATOR_VERSION = "operations-generators-v1"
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
        len(configuration.products) * 2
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
            base_payload: dict[str, Any] = {
                "product_key": product.product_key,
                "source_product_id": product.source_product_id,
                "source_warehouse_id": product.source_warehouse_id,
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
