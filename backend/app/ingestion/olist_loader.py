"""Map the reviewed Olist source records into versioned canonical commerce rows."""

import csv
import hashlib
import json
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.time import parse_source_local_datetime
from app.database.models.commerce import (
    Customer,
    DatasetSource,
    DatasetVersion,
    IngestionBatch,
    Order,
    OrderItem,
    Payment,
    Product,
    Review,
    Seller,
    SourceEntityMap,
)
from app.ingestion.contracts import BatchStatus, IngestionBatchResult, SourceCatalog
from app.ingestion.registry import get_source

SOURCE_ID = "olist-brazilian-ecommerce"
MAPPING_VERSION = "olist-candidate-v1"
CANONICAL_TRANSFORM_VERSION = "olist-canonical-v1"

FILE_NAMES = (
    "olist_orders_dataset.csv",
    "olist_customers_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_order_reviews_dataset.csv",
    "olist_products_dataset.csv",
    "olist_sellers_dataset.csv",
    "product_category_name_translation.csv",
)


class OlistLoadError(ValueError):
    """Raised when the staged Olist batch set is incomplete or inconsistent."""


def _read_rows(path: Path) -> Iterable[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        yield from csv.DictReader(file)


def _required_string(row: dict[str, str], field: str) -> str:
    value = row.get(field, "").strip()
    if not value:
        raise OlistLoadError(f"Required field {field!r} is blank.")
    return value


def _optional_int(row: dict[str, str], field: str) -> int | None:
    value = row.get(field, "").strip()
    return int(value) if value else None


def _optional_date(row: dict[str, str], field: str) -> datetime | None:
    value = row.get(field, "").strip()
    return parse_source_local_datetime(value) if value else None


def _source_record_id(*parts: str | int) -> str:
    return json.dumps(parts, ensure_ascii=True, separators=(",", ":"))


def _batch_id(stage_batch_id: str) -> str:
    key = f"{stage_batch_id}:{MAPPING_VERSION}:{CANONICAL_TRANSFORM_VERSION}"
    return hashlib.sha256(key.encode()).hexdigest()


def _add_chunk(session: Session, rows: list[object]) -> None:
    if rows:
        session.add_all(rows)
        session.flush()
        rows.clear()


def _mapping(
    source_id: str,
    version_id: UUID,
    entity_type: str,
    source_record_id: str,
    canonical_type: str,
    canonical_id: UUID,
) -> SourceEntityMap:
    return SourceEntityMap(
        dataset_source_id=source_id,
        dataset_version_id=version_id,
        source_entity_type=entity_type,
        source_record_id=source_record_id,
        canonical_entity_type=canonical_type,
        canonical_entity_id=canonical_id,
        mapping_method="EXACT_SOURCE_KEY",
        mapping_version=MAPPING_VERSION,
        review_status="APPROVED",
    )


def load_olist_dataset(
    session: Session,
    catalog: SourceCatalog,
    data_root: Path,
) -> dict[str, object]:
    """Load all eight staged files in one transaction, or load none of them."""
    source = get_source(catalog, SOURCE_ID)
    if source.use_status != "selected":
        raise OlistLoadError("Olist is not selected in the reviewed source catalog.")
    if source.source_timezone != "UNSPECIFIED":
        raise OlistLoadError("Review source timezone metadata before applying this source adapter.")

    batch_root = data_root / "manifests" / "batches"
    staged_root = data_root / "staging" / SOURCE_ID
    results_by_file: dict[str, IngestionBatchResult] = {}
    stage_paths: dict[str, Path] = {}
    canonical_batch_ids: dict[str, str] = {}
    for file_name in FILE_NAMES:
        matches = []
        for manifest_path in batch_root.glob("*.json"):
            result = IngestionBatchResult.model_validate_json(
                manifest_path.read_text(encoding="utf-8")
            )
            if (
                result.source_id == SOURCE_ID
                and result.transform_version == "csv-stage-v2"
                and len(result.files) == 1
                and result.files[0].file_name == file_name
            ):
                matches.append(result)
        if not matches:
            raise OlistLoadError(f"No completed staging batch exists for {file_name}.")
        result = max(matches, key=lambda item: item.completed_at)
        if result.status is not BatchStatus.STAGED or result.rows_rejected:
            raise OlistLoadError(
                f"{file_name} has quarantined rows; resolve before canonical load."
            )
        accepted_file = staged_root / result.batch_id / file_name
        if not accepted_file.is_file():
            raise OlistLoadError(f"Staged output for {file_name} is missing.")
        results_by_file[file_name] = result
        stage_paths[file_name] = accepted_file
        canonical_batch_ids[file_name] = _batch_id(result.batch_id)

    batch_ids = list(canonical_batch_ids.values())
    with session.begin():
        existing_batches = list(
            session.scalars(select(IngestionBatch).where(IngestionBatch.batch_id.in_(batch_ids)))
        )
        if existing_batches:
            if len(existing_batches) == len(batch_ids) and all(
                batch.status == "LOADED" for batch in existing_batches
            ):
                return {
                    "already_loaded": True,
                    "batches": len(existing_batches),
                    "rows_loaded": sum(batch.rows_accepted for batch in existing_batches),
                    "mapping_version": MAPPING_VERSION,
                    "transform_version": CANONICAL_TRANSFORM_VERSION,
                }
            raise OlistLoadError(
                "A partial or incomplete canonical load exists; refusing to duplicate it."
            )

        source_row = session.get(DatasetSource, source.source_id)
        if source_row is None:
            source_row = DatasetSource(
                source_id=source.source_id,
                name=source.name,
                publisher=source.publisher,
                source_url=str(source.source_url),
                license_name=source.license_name,
                license_url=str(source.license_url),
                attribution_text=source.attribution_text,
                use_restrictions=source.use_restrictions,
                geography=source.geography,
                currency=source.currency,
                source_timezone=source.source_timezone,
                date_coverage=source.date_coverage,
            )
            session.add(source_row)
            session.flush()

        version_ids: dict[str, UUID] = {}
        for file_name, result in results_by_file.items():
            profile_path = stage_paths[file_name].parent / "profile.json"
            profile = json.loads(profile_path.read_text(encoding="utf-8"))
            version_id = uuid4()
            dataset_version = DatasetVersion(
                id=version_id,
                dataset_source_id=source.source_id,
                version_label=result.source_version,
                file_manifest=[item.model_dump(mode="json") for item in result.files],
                date_coverage=profile.get("date_ranges") or None,
                schema_fingerprint=result.files[0].schema_fingerprint,
                retrieved_at=result.started_at,
            )
            session.add(dataset_version)
            version_ids[file_name] = version_id
            session.add(
                IngestionBatch(
                    batch_id=canonical_batch_ids[file_name],
                    dataset_version_id=version_id,
                    status="STAGED",
                    rows_read=result.rows_read,
                    rows_accepted=result.rows_accepted,
                    rows_rejected=result.rows_rejected,
                    validation_summary={
                        "staging_batch_id": result.batch_id,
                        "duplicate_key_count": result.files[0].duplicate_key_count,
                        "mapping_review": "candidate mapping; exact source keys",
                    },
                    mapping_version=MAPPING_VERSION,
                    transform_version=CANONICAL_TRANSFORM_VERSION,
                    started_at=result.started_at,
                    completed_at=result.completed_at,
                )
            )
        session.flush()

        ids = {
            "customers_by_unique": {},
            "customers_by_order_customer": {},
            "products": {},
            "sellers": {},
            "orders": {},
        }
        mapping_rows: list[SourceEntityMap] = []
        chunk: list[object] = []

        customer_file = FILE_NAMES[1]
        customer_version = version_ids[customer_file]
        for row in _read_rows(stage_paths[customer_file]):
            unique_id = _required_string(row, "customer_unique_id")
            customer_source_id = _required_string(row, "customer_id")
            customer_id = ids["customers_by_unique"].get(unique_id)
            if customer_id is None:
                customer_id = uuid4()
                ids["customers_by_unique"][unique_id] = customer_id
                chunk.append(
                    Customer(
                        id=customer_id,
                        dataset_source_id=source.source_id,
                        dataset_version_id=customer_version,
                        ingestion_batch_id=canonical_batch_ids[customer_file],
                        source_record_id=unique_id,
                        record_origin="HISTORICAL",
                    )
                )
                mapping_rows.append(
                    _mapping(
                        source.source_id,
                        customer_version,
                        "customer_unique_id",
                        unique_id,
                        "customer",
                        customer_id,
                    )
                )
            ids["customers_by_order_customer"][customer_source_id] = customer_id
            mapping_rows.append(
                _mapping(
                    source.source_id,
                    customer_version,
                    "customer_id",
                    customer_source_id,
                    "customer",
                    customer_id,
                )
            )
            if len(chunk) >= 1000:
                _add_chunk(session, chunk)
            if len(mapping_rows) >= 1000:
                _add_chunk(session, mapping_rows)
        _add_chunk(session, chunk)
        _add_chunk(session, mapping_rows)

        seller_file = "olist_sellers_dataset.csv"
        seller_version = version_ids[seller_file]
        for row in _read_rows(stage_paths[seller_file]):
            source_record_id = _required_string(row, "seller_id")
            entity_id = uuid4()
            ids["sellers"][source_record_id] = entity_id
            chunk.append(
                Seller(
                    id=entity_id,
                    dataset_source_id=source.source_id,
                    dataset_version_id=seller_version,
                    ingestion_batch_id=canonical_batch_ids[seller_file],
                    source_record_id=source_record_id,
                    record_origin="HISTORICAL",
                    state=row.get("seller_state") or None,
                )
            )
            mapping_rows.append(
                _mapping(
                    source.source_id,
                    seller_version,
                    "seller_id",
                    source_record_id,
                    "seller",
                    entity_id,
                )
            )
            if len(chunk) >= 1000:
                _add_chunk(session, chunk)
            if len(mapping_rows) >= 1000:
                _add_chunk(session, mapping_rows)
        _add_chunk(session, chunk)
        _add_chunk(session, mapping_rows)

        translation_map = {
            _required_string(row, "product_category_name"): _required_string(
                row, "product_category_name_english"
            )
            for row in _read_rows(stage_paths["product_category_name_translation.csv"])
        }
        product_file = "olist_products_dataset.csv"
        product_version = version_ids[product_file]
        product_missing_category = 0
        product_untranslated_category = 0
        for row in _read_rows(stage_paths[product_file]):
            source_record_id = _required_string(row, "product_id")
            source_category = row.get("product_category_name") or None
            translated_category = translation_map.get(source_category) if source_category else None
            if not source_category:
                product_missing_category += 1
            elif translated_category is None:
                product_untranslated_category += 1
            entity_id = uuid4()
            ids["products"][source_record_id] = entity_id
            chunk.append(
                Product(
                    id=entity_id,
                    dataset_source_id=source.source_id,
                    dataset_version_id=product_version,
                    ingestion_batch_id=canonical_batch_ids[product_file],
                    source_record_id=source_record_id,
                    record_origin="HISTORICAL",
                    category_name_source=source_category,
                    category_name_english=translated_category,
                    name_length=_optional_int(row, "product_name_lenght"),
                    description_length=_optional_int(row, "product_description_lenght"),
                    photos_qty=_optional_int(row, "product_photos_qty"),
                    weight_g=_optional_int(row, "product_weight_g"),
                    length_cm=_optional_int(row, "product_length_cm"),
                    height_cm=_optional_int(row, "product_height_cm"),
                    width_cm=_optional_int(row, "product_width_cm"),
                )
            )
            mapping_rows.append(
                _mapping(
                    source.source_id,
                    product_version,
                    "product_id",
                    source_record_id,
                    "product",
                    entity_id,
                )
            )
            if len(chunk) >= 1000:
                _add_chunk(session, chunk)
            if len(mapping_rows) >= 1000:
                _add_chunk(session, mapping_rows)
        _add_chunk(session, chunk)
        _add_chunk(session, mapping_rows)

        order_file = "olist_orders_dataset.csv"
        order_version = version_ids[order_file]
        for row in _read_rows(stage_paths[order_file]):
            source_record_id = _required_string(row, "order_id")
            order_customer_source_id = _required_string(row, "customer_id")
            try:
                customer_id = ids["customers_by_order_customer"][order_customer_source_id]
            except KeyError as error:
                raise OlistLoadError("An order references an unmapped customer key.") from error
            entity_id = uuid4()
            ids["orders"][source_record_id] = entity_id
            chunk.append(
                Order(
                    id=entity_id,
                    dataset_source_id=source.source_id,
                    dataset_version_id=order_version,
                    ingestion_batch_id=canonical_batch_ids[order_file],
                    source_record_id=source_record_id,
                    record_origin="HISTORICAL",
                    customer_id=customer_id,
                    status=_required_string(row, "order_status"),
                    purchase_at=parse_source_local_datetime(
                        _required_string(row, "order_purchase_timestamp")
                    ),
                    approved_at=_optional_date(row, "order_approved_at"),
                    delivered_carrier_at=_optional_date(row, "order_delivered_carrier_date"),
                    delivered_customer_at=_optional_date(row, "order_delivered_customer_date"),
                    estimated_delivery_at=_optional_date(row, "order_estimated_delivery_date"),
                )
            )
            mapping_rows.append(
                _mapping(
                    source.source_id,
                    order_version,
                    "order_id",
                    source_record_id,
                    "order",
                    entity_id,
                )
            )
            if len(chunk) >= 1000:
                _add_chunk(session, chunk)
            if len(mapping_rows) >= 1000:
                _add_chunk(session, mapping_rows)
        _add_chunk(session, chunk)
        _add_chunk(session, mapping_rows)

        item_file = "olist_order_items_dataset.csv"
        item_version = version_ids[item_file]
        for row in _read_rows(stage_paths[item_file]):
            source_order_id = _required_string(row, "order_id")
            source_item_number = int(_required_string(row, "order_item_id"))
            source_product_id = _required_string(row, "product_id")
            source_seller_id = _required_string(row, "seller_id")
            try:
                order_id = ids["orders"][source_order_id]
                product_id = ids["products"][source_product_id]
                seller_id = ids["sellers"][source_seller_id]
            except KeyError as error:
                raise OlistLoadError("An order item references an unmapped source key.") from error
            source_record_id = _source_record_id(source_order_id, source_item_number)
            entity_id = uuid4()
            chunk.append(
                OrderItem(
                    id=entity_id,
                    dataset_source_id=source.source_id,
                    dataset_version_id=item_version,
                    ingestion_batch_id=canonical_batch_ids[item_file],
                    source_record_id=source_record_id,
                    record_origin="HISTORICAL",
                    order_id=order_id,
                    product_id=product_id,
                    seller_id=seller_id,
                    source_order_id=source_order_id,
                    source_item_number=source_item_number,
                    price=Decimal(_required_string(row, "price")),
                    freight_value=Decimal(_required_string(row, "freight_value")),
                    currency=source.currency,
                )
            )
            mapping_rows.append(
                _mapping(
                    source.source_id,
                    item_version,
                    "order_item",
                    source_record_id,
                    "order_item",
                    entity_id,
                )
            )
            if len(chunk) >= 1000:
                _add_chunk(session, chunk)
            if len(mapping_rows) >= 1000:
                _add_chunk(session, mapping_rows)
        _add_chunk(session, chunk)
        _add_chunk(session, mapping_rows)

        payment_file = "olist_order_payments_dataset.csv"
        payment_version = version_ids[payment_file]
        mapping_rows: list[SourceEntityMap] = []
        for row in _read_rows(stage_paths[payment_file]):
            source_order_id = _required_string(row, "order_id")
            sequence = int(_required_string(row, "payment_sequential"))
            try:
                order_id = ids["orders"][source_order_id]
            except KeyError as error:
                raise OlistLoadError("A payment references an unmapped order key.") from error
            source_record_id = _source_record_id(source_order_id, sequence)
            entity_id = uuid4()
            chunk.append(
                Payment(
                    id=entity_id,
                    dataset_source_id=source.source_id,
                    dataset_version_id=payment_version,
                    ingestion_batch_id=canonical_batch_ids[payment_file],
                    source_record_id=source_record_id,
                    record_origin="HISTORICAL",
                    order_id=order_id,
                    source_order_id=source_order_id,
                    payment_sequential=sequence,
                    payment_type=_required_string(row, "payment_type"),
                    payment_value=Decimal(_required_string(row, "payment_value")),
                    payment_installments=int(_required_string(row, "payment_installments")),
                    currency=source.currency,
                )
            )
            mapping_rows.append(
                _mapping(
                    source.source_id,
                    payment_version,
                    "payment",
                    source_record_id,
                    "payment",
                    entity_id,
                )
            )
            if len(chunk) >= 1000:
                _add_chunk(session, chunk)
            if len(mapping_rows) >= 1000:
                _add_chunk(session, mapping_rows)
        _add_chunk(session, chunk)
        _add_chunk(session, mapping_rows)

        review_file = "olist_order_reviews_dataset.csv"
        review_version = version_ids[review_file]
        mapping_rows = []
        for row in _read_rows(stage_paths[review_file]):
            source_order_id = _required_string(row, "order_id")
            source_review_id = _required_string(row, "review_id")
            try:
                order_id = ids["orders"][source_order_id]
            except KeyError as error:
                raise OlistLoadError("A review references an unmapped order key.") from error
            source_record_id = _source_record_id(source_review_id, source_order_id)
            entity_id = uuid4()
            chunk.append(
                Review(
                    id=entity_id,
                    dataset_source_id=source.source_id,
                    dataset_version_id=review_version,
                    ingestion_batch_id=canonical_batch_ids[review_file],
                    source_record_id=source_record_id,
                    record_origin="HISTORICAL",
                    order_id=order_id,
                    source_order_id=source_order_id,
                    review_score=int(_required_string(row, "review_score")),
                    review_creation_at=_optional_date(row, "review_creation_date"),
                    review_answer_at=_optional_date(row, "review_answer_timestamp"),
                )
            )
            mapping_rows.append(
                _mapping(
                    source.source_id,
                    review_version,
                    "review",
                    source_record_id,
                    "review",
                    entity_id,
                )
            )
            if len(chunk) >= 1000:
                _add_chunk(session, chunk)
            if len(mapping_rows) >= 1000:
                _add_chunk(session, mapping_rows)
        _add_chunk(session, chunk)
        _add_chunk(session, mapping_rows)

        session.execute(
            update(IngestionBatch)
            .where(IngestionBatch.batch_id.in_(batch_ids))
            .values(status="LOADED")
        )

    return {
        "already_loaded": False,
        "batches": len(batch_ids),
        "rows_loaded": sum(result.rows_accepted for result in results_by_file.values()),
        "canonical_customers": len(ids["customers_by_unique"]),
        "customer_aliases": len(ids["customers_by_order_customer"]),
        "product_category_rows_without_source_label": product_missing_category,
        "product_rows_without_english_translation": product_untranslated_category,
        "mapping_version": MAPPING_VERSION,
        "transform_version": CANONICAL_TRANSFORM_VERSION,
        "source_timezone": source.source_timezone,
        "currency": source.currency,
    }
