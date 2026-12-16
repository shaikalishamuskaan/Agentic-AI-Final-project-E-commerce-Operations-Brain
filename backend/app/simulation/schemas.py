"""Validated scenario and simulation event contracts."""

from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Key = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{1,79}$")]


class SimulatedProductConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_key: Key
    source_product_id: str | None = Field(default=None, min_length=1, max_length=36)
    source_warehouse_id: str | None = Field(default=None, min_length=1, max_length=36)
    unit_price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    opening_stock: int = Field(ge=0, le=1_000_000)
    reorder_level: int = Field(ge=0, le=1_000_000)
    max_daily_demand: int = Field(ge=0, le=100_000)


class SimulatedCampaignConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_key: Key
    source_campaign_id: str | None = Field(default=None, min_length=1, max_length=36)
    channel: str = Field(min_length=1, max_length=40)
    daily_impressions: int = Field(ge=0, le=10_000_000)
    click_rate_bps: int = Field(ge=0, le=10_000)
    conversion_rate_bps: int = Field(ge=0, le=10_000)
    spend_per_day: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    pause_on_day: int | None = Field(default=None, ge=0, le=89)


class SimulationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date
    duration_days: int = Field(ge=1, le=90)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    products: list[SimulatedProductConfig] = Field(min_length=1, max_length=50)
    campaigns: list[SimulatedCampaignConfig] = Field(default_factory=list, max_length=50)
    tickets_per_day: int = Field(default=0, ge=0, le=100)
    support_categories: list[str] = Field(
        default_factory=lambda: ["delivery", "quality", "refund"], min_length=1, max_length=20
    )

    @field_validator("products")
    @classmethod
    def unique_product_keys(
        cls, products: list[SimulatedProductConfig]
    ) -> list[SimulatedProductConfig]:
        keys = [item.product_key for item in products]
        if len(keys) != len(set(keys)):
            raise ValueError("product_key values must be unique")
        return products

    @field_validator("campaigns")
    @classmethod
    def unique_campaign_keys(
        cls, campaigns: list[SimulatedCampaignConfig]
    ) -> list[SimulatedCampaignConfig]:
        keys = [item.campaign_key for item in campaigns]
        if len(keys) != len(set(keys)):
            raise ValueError("campaign_key values must be unique")
        return campaigns

    @field_validator("support_categories")
    @classmethod
    def valid_support_categories(cls, categories: list[str]) -> list[str]:
        allowed = {"delivery", "quality", "refund", "payment", "product", "other"}
        normalized = [value.strip().lower() for value in categories]
        if any(value not in allowed for value in normalized):
            raise ValueError("support categories must use the supported controlled labels")
        if len(normalized) != len(set(normalized)):
            raise ValueError("support categories must be unique")
        return normalized


class ScenarioCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_key: Key
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(max_length=2000)
    scenario_version: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
    configuration: SimulationConfig


class RunCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: UUID
    seed: int = Field(ge=0, le=2**63 - 1)


class SimulationEventResponse(BaseModel):
    event_type: str
    count: int


class SimulationRunResponse(BaseModel):
    id: str
    scenario_id: str
    scenario_version: str
    seed: int
    generator_version: str
    baseline_source_id: str | None
    baseline_origin: str | None
    status: str
    event_count: int
    events_by_type: dict[str, int] = Field(default_factory=dict)
    coverage_start_date: date | None = None
    coverage_end_date: date | None = None
    created_at: str | None = None
