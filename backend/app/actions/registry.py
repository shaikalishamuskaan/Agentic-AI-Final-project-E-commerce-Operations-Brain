"""Authoritative set of supported simulated action types and payloads."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

ActionKey = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{1,79}$")]


class ActionType(StrEnum):
    RESTOCK_PRODUCT = "RESTOCK_PRODUCT"
    PAUSE_CAMPAIGN = "PAUSE_CAMPAIGN"
    UPDATE_REORDER_LEVEL = "UPDATE_REORDER_LEVEL"
    CREATE_SUPPORT_TICKET = "CREATE_SUPPORT_TICKET"
    APPLY_SIMULATED_DISCOUNT = "APPLY_SIMULATED_DISCOUNT"


class ActionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    simulation_run_id: UUID
    reason: str = Field(min_length=3, max_length=500)


class RestockProduct(ActionPayload):
    product_key: ActionKey
    quantity: int = Field(gt=0, le=1_000_000)


class PauseCampaign(ActionPayload):
    campaign_key: ActionKey


class UpdateReorderLevel(ActionPayload):
    product_key: ActionKey
    new_reorder_level: int = Field(ge=0, le=1_000_000)


class CreateSupportTicket(ActionPayload):
    customer_ref: str | None = Field(default=None, max_length=128)
    category: str = Field(pattern=r"^(delivery|quality|refund|payment|product|other)$")
    description: str = Field(min_length=8, max_length=1000)
    priority: str = Field(pattern=r"^(LOW|NORMAL|HIGH)$")


class ApplySimulatedDiscount(ActionPayload):
    product_keys: list[ActionKey] = Field(min_length=1, max_length=50)
    discount_type: str = Field(pattern=r"^(PERCENTAGE|FIXED)$")
    value: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    valid_from: date
    valid_until_exclusive: date

    @field_validator("product_keys")
    @classmethod
    def unique_product_keys(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("product_keys must be unique")
        return values

    @field_validator("valid_until_exclusive")
    @classmethod
    def ordered_validity(cls, value: date, info) -> date:
        start = info.data.get("valid_from")
        if start is not None and value <= start:
            raise ValueError("valid_until_exclusive must be after valid_from")
        return value

    @field_validator("value")
    @classmethod
    def bounded_percentage(cls, value: Decimal, info) -> Decimal:
        if info.data.get("discount_type") == "PERCENTAGE" and value > 100:
            raise ValueError("percentage discounts cannot exceed 100")
        return value


PAYLOAD_MODELS: dict[ActionType, type[ActionPayload]] = {
    ActionType.RESTOCK_PRODUCT: RestockProduct,
    ActionType.PAUSE_CAMPAIGN: PauseCampaign,
    ActionType.UPDATE_REORDER_LEVEL: UpdateReorderLevel,
    ActionType.CREATE_SUPPORT_TICKET: CreateSupportTicket,
    ActionType.APPLY_SIMULATED_DISCOUNT: ApplySimulatedDiscount,
}


def validate_payload(action_type: ActionType | str, payload: dict[str, object]) -> ActionPayload:
    return PAYLOAD_MODELS[ActionType(action_type)].model_validate(payload)
