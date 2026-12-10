"""Semantically retrieve candidates from Qdrant and hydrate facts from PostgreSQL."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.contracts import (
    EvidenceReference,
    Finding,
    FindingClassification,
    InvestigationDomain,
    InvestigationRequest,
    MetricObservation,
)
from app.analytics.provenance import DataMode
from app.config import Settings
from app.database.models import User
from app.database.models.memory import Incident, IncidentOutcome
from app.memory.embeddings import embed_text
from app.memory.qdrant import create_client, ensure_collection, search_points

MIN_SIMILARITY_SCORE = 0.25


def retrieve_similar_incidents(
    session: Session,
    actor: User,
    request: InvestigationRequest,
    settings: Settings,
) -> list[Finding]:
    """Use vectors only to select candidates; all returned facts come from PostgreSQL."""
    assert request.start_date is not None and request.end_date_exclusive is not None
    vector = embed_text(request.question, settings)
    client = create_client(settings)
    ensure_collection(client, settings)
    if request.data_mode is DataMode.HISTORICAL:
        origins = ["HISTORICAL"]
    elif request.data_mode is DataMode.SIMULATED:
        origins = ["SIMULATED"]
    else:
        origins = ["HISTORICAL", "SIMULATED"]

    points = search_points(
        client,
        settings,
        vector,
        allowed_origins=origins,
        simulation_run_id=request.simulation_run_id,
        requester_id=None if actor.role == "ADMIN" else actor.id,
    )
    findings: list[Finding] = []
    for point in points:
        if point.score < MIN_SIMILARITY_SCORE or not point.payload:
            continue
        try:
            incident_id = UUID(str(point.payload["incident_id"]))
        except (KeyError, ValueError):
            continue
        incident = session.get(Incident, incident_id)
        if incident is None:
            continue
        if actor.role != "ADMIN" and incident.requested_by != actor.id:
            continue
        if not set(incident.record_origins).intersection(origins):
            continue
        if (
            "SIMULATED" in incident.record_origins
            and incident.simulation_run_id != request.simulation_run_id
        ):
            continue
        outcome = session.scalar(
            select(IncidentOutcome)
            .where(IncidentOutcome.incident_id == incident.id)
            .order_by(IncidentOutcome.created_at.desc())
            .limit(1)
        )
        outcome_summary = (
            f"Measured outcome: {outcome.measured_outcome}."
            if outcome and outcome.status == "MEASURED"
            else "Outcome: NOT_MEASURED; no intervention success is recorded."
        )
        evidence = EvidenceReference(
            evidence_id=f"incident-memory:{incident.id}",
            domain=InvestigationDomain.MEMORY,
            record_type="similar_historical_incident",
            record_ids=[
                str(incident.id),
                *[
                    str(item["evidence_id"])
                    for item in (incident.root_cause_evidence_refs or [])
                    if item.get("evidence_id")
                ],
            ],
            aggregate_query=(
                "Qdrant cosine similarity search; incident facts hydrated from PostgreSQL."
            ),
            record_origin=incident.record_origins,
            simulation_run_id=incident.simulation_run_id,
            period_start=(incident.period_start.isoformat() if incident.period_start else None),
            period_end_exclusive=(incident.period_end.isoformat() if incident.period_end else None),
            limitations=[
                "Semantic similarity is contextual relevance, not proof of the same cause.",
                "Outcome claims are included only when a measured outcome with evidence is stored.",
            ],
        )
        findings.append(
            Finding(
                finding_id=f"similar-incident-{incident.id}",
                domain=InvestigationDomain.MEMORY,
                statement=(
                    f"Similar incident '{incident.title}' (similarity {point.score:.3f}; "
                    f"severity {incident.severity}) had root-cause classification "
                    f"{incident.root_cause_classification}. {incident.summary} "
                    f"{outcome_summary}"
                ),
                classification=FindingClassification.OBSERVED_FACT,
                evidence=[evidence],
                metrics=[
                    MetricObservation(
                        metric_name="semantic_similarity",
                        value=f"{point.score:.4f}",
                        unit="cosine_similarity",
                        period_start=request.start_date,
                        period_end_exclusive=request.end_date_exclusive,
                        dimensions={"incident_id": str(incident.id)},
                        metric_version=settings.embedding_model,
                    )
                ],
                record_origins=incident.record_origins,
                confidence=1,
                confidence_explanation=(
                    "Similarity ranks prior context only; PostgreSQL is the authority for "
                    "incident details and measured outcomes."
                ),
                limitations=evidence.limitations,
            )
        )
    if findings:
        return findings
    return [
        Finding(
            finding_id="incident-memory-no-matches",
            domain=InvestigationDomain.MEMORY,
            statement="No accessible similar incident records were found for this data scope.",
            classification=FindingClassification.UNKNOWN,
            confidence=0,
            confidence_explanation=(
                "No incident candidates passed similarity, provenance and access checks."
            ),
            limitations=[
                "Semantic memory is contextual and requires prior incident records.",
                "A missing match does not establish that a similar incident never occurred.",
            ],
        )
    ]
