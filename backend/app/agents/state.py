"""LangGraph state and non-persisted request context."""

import operator
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Literal, TypedDict
from uuid import UUID

from langgraph.runtime import Runtime
from sqlalchemy.orm import Session

from app.agents.contracts import (
    Finding,
    InvestigationDomain,
    InvestigationPlan,
    InvestigationReport,
    InvestigationRequest,
    Recommendation,
    ReflectionResult,
    RootCauseAssessment,
)
from app.config import Settings
from app.database.models import User


@dataclass(frozen=True)
class InvestigationContext:
    session_factory: Callable[[], Session]
    actor: User
    settings: Settings


class InvestigationState(TypedDict, total=False):
    investigation_id: UUID
    request: InvestigationRequest
    plan: InvestigationPlan
    findings: Annotated[list[Finding], operator.add]
    completed_domains: Annotated[list[InvestigationDomain], operator.add]
    reflection: ReflectionResult
    reflection_cycles: int
    root_cause_assessment: RootCauseAssessment
    recommendations: list[Recommendation]
    report: InvestigationReport
    status: Literal["RUNNING", "COMPLETED"]


GraphRuntime = Runtime[InvestigationContext]
ToolOperation = Callable[[Session, InvestigationRequest], list[Finding]]
