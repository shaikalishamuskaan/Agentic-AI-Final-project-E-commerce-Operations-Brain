"""Conversation request and response contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.analytics.provenance import DataMode


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="New conversation", min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Conversation title cannot be blank")
        return value


class ConversationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Conversation title cannot be blank")
        return value


class MessageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=10_000)
    data_mode: DataMode = DataMode.HISTORICAL
    simulation_run_id: UUID | None = None

    @field_validator("content")
    @classmethod
    def trim_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message content cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_run_selection(self) -> "MessageCreateRequest":
        if (
            self.data_mode in {DataMode.SIMULATED, DataMode.COMBINED}
            and self.simulation_run_id is None
        ):
            raise ValueError("SIMULATED and COMBINED modes require simulation_run_id")
        if self.data_mode is DataMode.HISTORICAL and self.simulation_run_id is not None:
            raise ValueError("HISTORICAL mode cannot include simulation_run_id")
        return self


class ConversationResponse(BaseModel):
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    limit: int
    offset: int
    next_offset: int | None


class MessageResponse(BaseModel):
    id: UUID
    role: str
    content: str
    metadata: dict[str, object]
    created_at: datetime


class MessageListResponse(BaseModel):
    items: list[MessageResponse]
    limit: int
    offset: int
    next_offset: int | None
    investigation_workflow: str
