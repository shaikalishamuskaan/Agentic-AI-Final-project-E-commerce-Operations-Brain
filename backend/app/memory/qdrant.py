"""Qdrant collection and point operations; PostgreSQL remains authoritative."""

from uuid import NAMESPACE_URL, UUID, uuid5

from qdrant_client import QdrantClient, models

from app.config import Settings
from app.database.models.memory import Incident, IncidentLearningDocument


def create_client(settings: Settings) -> QdrantClient:
    api_key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
    return QdrantClient(url=settings.qdrant_url, api_key=api_key, timeout=3.0)


def ensure_collection(client: QdrantClient, settings: Settings) -> None:
    if not client.collection_exists(settings.qdrant_collection):
        client.create_collection(
            collection_name=settings.qdrant_collection,
            vectors_config=models.VectorParams(
                size=settings.embedding_dimension,
                distance=models.Distance.COSINE,
            ),
        )
        payload_schema = {}
    else:
        collection = client.get_collection(settings.qdrant_collection)
        vectors = collection.config.params.vectors
        if not isinstance(vectors, models.VectorParams):
            raise ValueError("The incident memory collection must use a single dense vector.")
        if (
            vectors.size != settings.embedding_dimension
            or vectors.distance is not models.Distance.COSINE
        ):
            raise ValueError(
                "The existing incident memory collection does not match configured vector "
                "dimension and cosine distance."
            )
        payload_schema = collection.payload_schema or {}
    for field_name in ("record_origins", "requester_id", "domains"):
        if field_name in payload_schema:
            continue
        client.create_payload_index(
            collection_name=settings.qdrant_collection,
            field_name=field_name,
            field_schema=models.PayloadSchemaType.KEYWORD,
            wait=True,
        )


def deterministic_point_id(incident_id: UUID, learning_version: int) -> UUID:
    return uuid5(NAMESPACE_URL, f"incident-memory:{incident_id}:{learning_version}")


def upsert_learning_document(
    client: QdrantClient,
    settings: Settings,
    document: IncidentLearningDocument,
    incident: Incident,
    vector: list[float],
    *,
    has_measured_outcome: bool,
) -> None:
    ensure_collection(client, settings)
    client.upsert(
        collection_name=settings.qdrant_collection,
        wait=True,
        points=[
            models.PointStruct(
                id=str(document.point_id),
                vector=vector,
                payload={
                    "incident_id": str(incident.id),
                    "requester_id": str(incident.requested_by),
                    "domains": incident.domains,
                    "record_origins": incident.record_origins,
                    "business_period_start": (
                        incident.period_start.isoformat() if incident.period_start else None
                    ),
                    "business_period_end": (
                        incident.period_end.isoformat() if incident.period_end else None
                    ),
                    "simulation_run_id": (
                        str(incident.simulation_run_id) if incident.simulation_run_id else None
                    ),
                    "scenario_id": str(incident.scenario_id) if incident.scenario_id else None,
                    "embedding_model": document.embedding_model,
                    "embedding_version": document.embedding_version,
                    "embedding_dimension": document.embedding_dimension,
                    "learning_version": document.learning_version,
                    "has_measured_outcome": has_measured_outcome,
                },
            )
        ],
    )


def search_points(
    client: QdrantClient,
    settings: Settings,
    vector: list[float],
    *,
    allowed_origins: list[str],
    simulation_run_id: UUID | None,
    requester_id: UUID | None,
    limit: int = 5,
):
    access = []
    if requester_id is not None:
        access.append(
            models.FieldCondition(
                key="requester_id", match=models.MatchValue(value=str(requester_id))
            )
        )
    scope = []
    if "HISTORICAL" in allowed_origins:
        scope.append(
            models.Filter(
                must=[
                    models.FieldCondition(
                        key="record_origins",
                        match=models.MatchValue(value="HISTORICAL"),
                    )
                ]
            )
        )
    if "SIMULATED" in allowed_origins and simulation_run_id is not None:
        scope.append(
            models.Filter(
                must=[
                    models.FieldCondition(
                        key="record_origins", match=models.MatchValue(value="SIMULATED")
                    ),
                    models.FieldCondition(
                        key="simulation_run_id",
                        match=models.MatchValue(value=str(simulation_run_id)),
                    ),
                ]
            )
        )
    query_filter = models.Filter(
        must=access,
        should=scope,
    )
    return client.query_points(
        collection_name=settings.qdrant_collection,
        query=vector,
        query_filter=query_filter,
        limit=limit,
        with_payload=True,
    ).points
