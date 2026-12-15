"""Validated inputs and evidence-bearing outputs for investigations."""

from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.analytics.provenance import DataMode


class InvestigationIntent(StrEnum):
    SALES_SUMMARY = "SALES_SUMMARY"
    TOTAL_SALES = "TOTAL_SALES"
    PRODUCT_RANKING = "PRODUCT_RANKING"
    CATEGORY_ANALYSIS = "CATEGORY_ANALYSIS"
    SALES_TREND = "SALES_TREND"
    REFUND_ANALYSIS = "REFUND_ANALYSIS"
    CROSS_DOMAIN_ROOT_CAUSE = "CROSS_DOMAIN_ROOT_CAUSE"
    SALES_PERFORMANCE = "SALES_PERFORMANCE"
    INVENTORY_RISK = "INVENTORY_RISK"
    MARKETING_PERFORMANCE = "MARKETING_PERFORMANCE"
    PAYMENT_STABILITY = "PAYMENT_STABILITY"
    CUSTOMER_SIGNALS = "CUSTOMER_SIGNALS"
    CROSS_DOMAIN = "CROSS_DOMAIN"
    GENERAL = "GENERAL"
    UNSUPPORTED = "UNSUPPORTED"


class InvestigationDomain(StrEnum):
    GENERAL = "GENERAL"
    SALES = "SALES"
    INVENTORY = "INVENTORY"
    MARKETING = "MARKETING"
    PAYMENTS = "PAYMENTS"
    SUPPORT = "SUPPORT"
    MEMORY = "MEMORY"


class SourceProvenance(BaseModel):
    dataset_version_id: str | None = None
    ingestion_batch_id: str | None = None


class FindingClassification(StrEnum):
    OBSERVED_FACT = "OBSERVED_FACT"
    POSSIBLE_CONTRIBUTOR = "POSSIBLE_CONTRIBUTOR"
    SUPPORTED_ROOT_CAUSE = "SUPPORTED_ROOT_CAUSE"
    UNKNOWN = "UNKNOWN"


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3, max_length=4000)
    data_mode: DataMode = DataMode.HISTORICAL
    simulation_run_id: UUID | None = None
    start_date: date | None = None
    end_date_exclusive: date | None = None
    max_additional_cycles: int = Field(default=2, ge=0, le=2)

    @model_validator(mode="after")
    def validate_scope(self) -> "InvestigationRequest":
        if (self.start_date is None) != (self.end_date_exclusive is None):
            raise ValueError("Both start_date and end_date_exclusive must be provided together.")
        if (
            self.start_date is not None
            and self.end_date_exclusive is not None
            and self.end_date_exclusive <= self.start_date
        ):
            raise ValueError("end_date_exclusive must be after start_date.")
        if (
            self.start_date is not None
            and self.end_date_exclusive is not None
            and (self.end_date_exclusive - self.start_date).days > 366
        ):
            raise ValueError("Investigation periods cannot exceed 366 days.")
        if self.data_mode is DataMode.HISTORICAL and self.simulation_run_id is not None:
            raise ValueError("HISTORICAL mode cannot include simulation_run_id.")
        if self.data_mode in {DataMode.SIMULATED, DataMode.COMBINED} and (
            self.simulation_run_id is None
        ):
            raise ValueError("SIMULATED and COMBINED modes require simulation_run_id.")
        return self


class EvidenceReference(BaseModel):
    evidence_id: str = Field(min_length=1, max_length=160)
    domain: InvestigationDomain
    record_type: str = Field(min_length=1, max_length=80)
    record_ids: list[str] = Field(default_factory=list, max_length=200)
    source_provenance: list[SourceProvenance] = Field(default_factory=list)
    aggregate_query: str | None = Field(default=None, max_length=200)
    record_origin: list[str] = Field(default_factory=list)
    source_dataset: str | None = None
    source_version: str | None = None
    ingestion_batch_id: str | None = None
    simulation_run_id: UUID | None = None
    period_start: datetime | None = None
    period_end_exclusive: datetime | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    unit: str | None = Field(default=None, max_length=40)
    metric_version: str | None = Field(default=None, max_length=80)
    limitations: list[str] = Field(default_factory=list)


class MetricObservation(BaseModel):
    metric_name: str
    value: str
    unit: str
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    period_start: date | None = None
    period_end_exclusive: date | None = None
    dimensions: dict[str, str] = Field(default_factory=dict)
    metric_version: str = "commerce-kpis-v1"


class Finding(BaseModel):
    finding_id: str = Field(min_length=1, max_length=160)
    domain: InvestigationDomain
    statement: str = Field(min_length=1, max_length=2000)
    classification: FindingClassification
    evidence: list[EvidenceReference] = Field(default_factory=list)
    metrics: list[MetricObservation] = Field(default_factory=list)
    record_origins: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    confidence_explanation: str = Field(min_length=1, max_length=500)
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_evidence_for_fact(self) -> "Finding":
        if self.classification is not FindingClassification.UNKNOWN and not self.evidence:
            raise ValueError("A non-unknown finding must cite at least one evidence reference.")
        return self


class InvestigationPlan(BaseModel):
    intent: InvestigationIntent
    question: str
    data_mode: DataMode
    start_date: date
    end_date_exclusive: date
    selected_domains: list[InvestigationDomain]
    investigation_questions: list[str] = Field(default_factory=list)
    stopping_criteria: list[str] = Field(default_factory=list)
    planner: str


class ReflectionResult(BaseModel):
    sufficient_evidence: bool
    contradictions: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    additional_agents: list[InvestigationDomain] = Field(default_factory=list)
    reason: str
    cycle_number: int = Field(ge=0, le=2)


class ReflectionDraft(BaseModel):
    """Advisory output from reflection; graph policy filters repeat routing."""

    sufficient_evidence: bool
    contradictions: list[str] = Field(default_factory=list, max_length=8)
    unsupported_claims: list[str] = Field(default_factory=list, max_length=8)
    missing_evidence: list[str] = Field(default_factory=list, max_length=12)
    additional_agents: list[InvestigationDomain] = Field(default_factory=list, max_length=5)
    reason: str = Field(min_length=1, max_length=1000)


class CandidateCause(BaseModel):
    cause: str
    classification: str = Field(pattern=r"^(SUPPORTED|POSSIBLE|UNKNOWN)$")
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradictory_evidence_ids: list[str] = Field(default_factory=list)
    confidence_explanation: str
    limitations: list[str] = Field(default_factory=list)


class RootCauseAssessment(BaseModel):
    candidate_causes: list[CandidateCause] = Field(default_factory=list)


class Recommendation(BaseModel):
    recommendation_id: str
    guidance: str
    rationale: str
    linked_finding_ids: list[str] = Field(default_factory=list)
    linked_evidence_ids: list[str] = Field(default_factory=list)
    expected_impact: str
    risks: list[str] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)


class AgentActivity(BaseModel):
    """Compact, persisted execution record for one graph stage or specialist."""

    agent_name: str = Field(min_length=1, max_length=80)
    status: str = Field(pattern=r"^(COMPLETED|SKIPPED)$")
    iteration: int = Field(ge=0, le=2)
    input_summary: dict[str, object] = Field(default_factory=dict)
    output_summary: dict[str, object] = Field(default_factory=dict)


class InvestigationReport(BaseModel):
    schema_version: str = "investigation-report-v1"
    investigation_id: UUID
    question: str
    intent: InvestigationIntent
    data_mode: DataMode
    simulation_run_id: UUID | None = None
    business_timezone: str
    period_start: date
    period_end_exclusive: date
    source_coverage: list[str]
    executive_summary: str
    agents_consulted: list[InvestigationDomain] = Field(default_factory=list)
    agent_activity: list[AgentActivity] = Field(default_factory=list)
    findings: list[Finding]
    root_cause_assessment: RootCauseAssessment
    cross_domain_relationships: list[str] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    proposed_action_references: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    additional_investigation_cycles: int = Field(ge=0, le=2)
    generated_at: datetime


class SupervisorPlanDraft(BaseModel):
    """Narrow model output; it selects only from the supported intent/domain set."""

    intent: InvestigationIntent
    selected_domains: list[InvestigationDomain]
    investigation_questions: list[str] = Field(default_factory=list, max_length=8)
