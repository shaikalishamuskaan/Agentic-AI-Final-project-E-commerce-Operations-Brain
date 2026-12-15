"""Validate and import NovaMart v1 into normalized historical tables."""

import csv
import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String, Text, select
from sqlalchemy.orm import Session

from app.database.models import (
    DatasetSource,
    DatasetVersion,
    IngestionBatch,
    NovaMartCampaign,
    NovaMartCampaignMetric,
    NovaMartCategory,
    NovaMartCustomer,
    NovaMartExperiment,
    NovaMartExperimentVariant,
    NovaMartInventory,
    NovaMartInventoryMovement,
    NovaMartOrder,
    NovaMartOrderItem,
    NovaMartPayment,
    NovaMartProduct,
    NovaMartPromotion,
    NovaMartPurchaseOrder,
    NovaMartPurchaseOrderItem,
    NovaMartRefund,
    NovaMartReview,
    NovaMartStore,
    NovaMartSupplier,
    NovaMartSupportTicket,
    NovaMartTicketMessage,
    NovaMartWarehouse,
)

SOURCE_ID = "novamart-synthetic-v1"
VERSION_LABEL = "novamart-v1"
MAPPING_VERSION = "novamart-relational-v1"
TRANSFORM_VERSION = "novamart-import-v2"
TABLE_MODELS = {
    "stores": NovaMartStore,
    "categories": NovaMartCategory,
    "customers": NovaMartCustomer,
    "experiments": NovaMartExperiment,
    "suppliers": NovaMartSupplier,
    "warehouses": NovaMartWarehouse,
    "campaigns": NovaMartCampaign,
    "products": NovaMartProduct,
    "promotions": NovaMartPromotion,
    "orders": NovaMartOrder,
    "order_items": NovaMartOrderItem,
    "payments": NovaMartPayment,
    "refunds": NovaMartRefund,
    "inventory": NovaMartInventory,
    "purchase_orders": NovaMartPurchaseOrder,
    "purchase_order_items": NovaMartPurchaseOrderItem,
    "campaign_metrics": NovaMartCampaignMetric,
    "experiment_variants": NovaMartExperimentVariant,
    "reviews": NovaMartReview,
    "support_tickets": NovaMartSupportTicket,
    "ticket_messages": NovaMartTicketMessage,
    "inventory_movements": NovaMartInventoryMovement,
}

FOREIGN_KEYS = (
    ("categories", "store_id", "stores"),
    ("products", "store_id", "stores"),
    ("products", "category_id", "categories"),
    ("customers", "store_id", "stores"),
    ("orders", "store_id", "stores"),
    ("orders", "customer_id", "customers"),
    ("orders", "promotion_id", "promotions"),
    ("orders", "campaign_id", "campaigns"),
    ("order_items", "order_id", "orders"),
    ("order_items", "product_id", "products"),
    ("payments", "order_id", "orders"),
    ("refunds", "order_id", "orders"),
    ("refunds", "customer_id", "customers"),
    ("warehouses", "store_id", "stores"),
    ("inventory", "product_id", "products"),
    ("inventory", "warehouse_id", "warehouses"),
    ("inventory_movements", "inventory_id", "inventory"),
    ("suppliers", "store_id", "stores"),
    ("purchase_orders", "store_id", "stores"),
    ("purchase_orders", "supplier_id", "suppliers"),
    ("purchase_order_items", "purchase_order_id", "purchase_orders"),
    ("purchase_order_items", "product_id", "products"),
    ("campaigns", "store_id", "stores"),
    ("campaign_metrics", "campaign_id", "campaigns"),
    ("promotions", "store_id", "stores"),
    ("promotions", "campaign_id", "campaigns"),
    ("experiments", "store_id", "stores"),
    ("experiment_variants", "experiment_id", "experiments"),
    ("support_tickets", "store_id", "stores"),
    ("support_tickets", "customer_id", "customers"),
    ("support_tickets", "order_id", "orders"),
    ("support_tickets", "product_id", "products"),
    ("ticket_messages", "ticket_id", "support_tickets"),
    ("reviews", "store_id", "stores"),
    ("reviews", "customer_id", "customers"),
    ("reviews", "product_id", "products"),
)
MOVEMENT_REFERENCES = {
    "inventory": "inventory",
    "order_item": "order_items",
    "purchase_order_item": "purchase_order_items",
}


class NovaMartLoadError(ValueError):
    """Raised when NovaMart archive content fails validation or import rules."""


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise NovaMartLoadError(f"Cannot read required JSON file {path.name}: {error}") from error
    if not isinstance(value, dict):
        raise NovaMartLoadError(f"Expected {path.name} to contain a JSON object.")
    return value


def _read_tables(root: Path) -> tuple[dict[str, Any], dict[str, list[dict[str, str]]]]:
    generated = root / "datasets" / "generated" / "novamart-v1"
    config_path = root / "datasets" / "configs" / "novamart-v1.json"
    manifest_path = generated / "manifest.json"
    report_path = generated / "validation_report.json"
    config = _read_json(config_path)
    manifest = _read_json(manifest_path)
    report = _read_json(report_path)

    canonical_config = json.dumps(config, sort_keys=True, separators=(",", ":")).encode()
    config_hash = hashlib.sha256(canonical_config).hexdigest()
    if config_hash != manifest.get("configuration_checksum"):
        raise NovaMartLoadError("NovaMart configuration checksum does not match its manifest.")
    if config.get("dataset_id") != "novamart-v1":
        raise NovaMartLoadError("The supplied configuration is not for novamart-v1.")
    if (config.get("business_name"), config.get("currency"), config.get("timezone")) != (
        "EPAM Store",
        "INR",
        "Asia/Kolkata",
    ):
        raise NovaMartLoadError("NovaMart business, currency, or timezone metadata is unexpected.")

    expected_tables = {f"{name}.csv" for name in TABLE_MODELS}
    checksum_entries = manifest.get("csv_checksums")
    count_entries = manifest.get("table_counts")
    if not isinstance(checksum_entries, dict) or set(checksum_entries) != expected_tables:
        raise NovaMartLoadError("Manifest CSV list does not match the expected 22 source tables.")
    if not isinstance(count_entries, dict) or set(count_entries) != set(TABLE_MODELS):
        raise NovaMartLoadError("Manifest table counts do not cover the expected 22 source tables.")

    tables: dict[str, list[dict[str, str]]] = {}
    file_manifest: list[dict[str, object]] = []
    for table_name, model in TABLE_MODELS.items():
        filename = f"{table_name}.csv"
        path = generated / filename
        if not path.is_file():
            raise NovaMartLoadError(f"Required NovaMart file is missing: {filename}")
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != checksum_entries[filename]:
            raise NovaMartLoadError(f"Checksum mismatch for {filename}.")
        try:
            with path.open(encoding="utf-8-sig", newline="") as csv_file:
                reader = csv.DictReader(csv_file)
                if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
                    raise NovaMartLoadError(f"{filename} has missing or duplicate column names.")
                rows = list(reader)
        except (OSError, UnicodeError, csv.Error) as error:
            raise NovaMartLoadError(f"Cannot parse {filename}: {error}") from error

        expected_columns = {
            column.name
            for column in model.__table__.columns
            if column.name not in {"dataset_version_id", "ingestion_batch_id"}
        }
        if set(reader.fieldnames) != expected_columns:
            raise NovaMartLoadError(
                f"{filename} columns differ from the inspected database schema."
            )
        if len(rows) != int(count_entries[table_name]):
            raise NovaMartLoadError(f"Row count mismatch for {filename}.")
        row_ids = [row.get("id", "") for row in rows]
        if any(not row_id for row_id in row_ids) or len(row_ids) != len(set(row_ids)):
            raise NovaMartLoadError(f"{filename} contains a missing or duplicate source ID.")
        if any(None in row or any(value is None for value in row.values()) for row in rows):
            raise NovaMartLoadError(f"{filename} contains rows with a different number of columns.")
        tables[table_name] = rows
        file_manifest.append(
            {
                "file_name": filename,
                "sha256": digest,
                "size_bytes": len(raw),
                "row_count": len(rows),
            }
        )

    actual_counts = {name: len(rows) for name, rows in tables.items()}
    total_rows = sum(actual_counts.values())
    if report.get("valid") is not True or report.get("errors") != []:
        raise NovaMartLoadError("The validation report records an invalid dataset.")
    if (
        report.get("table_counts") != actual_counts
        or report.get("total_business_records") != total_rows
    ):
        raise NovaMartLoadError(
            "Validation report counts do not match independently counted CSV rows."
        )
    if report.get("csv_checksums_verified") != len(expected_tables):
        raise NovaMartLoadError("Validation report does not confirm all CSV checksum validations.")

    _validate_relationships(tables)
    return {"config": config, "manifest": manifest, "files": file_manifest}, tables


def _validate_relationships(tables: dict[str, list[dict[str, str]]]) -> None:
    ids = {name: {row["id"] for row in rows} for name, rows in tables.items()}
    errors: list[str] = []
    for table, field, target in FOREIGN_KEYS:
        for row in tables[table]:
            value = row[field]
            if value and value not in ids[target]:
                errors.append(f"{table}.{field} references a missing {target} row")

    for row in tables["inventory_movements"]:
        target = MOVEMENT_REFERENCES.get(row["reference_type"])
        if target is None:
            errors.append("inventory_movements.reference_type has an unsupported value")
        elif row["reference_id"] not in ids[target]:
            errors.append(f"inventory movement references a missing {target} row")
    if errors:
        sample = "; ".join(errors[:5])
        raise NovaMartLoadError(
            f"NovaMart relationship validation found {len(errors)} failure(s): {sample}"
        )


def _convert(value: str, column: Any, table_name: str, row_id: str) -> Any:
    if value == "":
        if column.nullable:
            return None
        raise NovaMartLoadError(
            f"{table_name} row {row_id} is missing required value {column.name}."
        )
    try:
        if isinstance(column.type, DateTime):
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("timestamp has no timezone offset")
            return parsed.astimezone(UTC)
        if isinstance(column.type, Date):
            return date.fromisoformat(value)
        if isinstance(column.type, Boolean):
            lowered = value.lower()
            if lowered not in {"true", "false"}:
                raise ValueError("expected true or false")
            return lowered == "true"
        if isinstance(column.type, Integer):
            return int(value)
        if isinstance(column.type, Numeric):
            return Decimal(value)
        if isinstance(column.type, (String, Text)):
            return value
    except (ValueError, InvalidOperation) as error:
        raise NovaMartLoadError(
            f"Invalid {column.name} value in {table_name} row {row_id}: {value!r}."
        ) from error
    raise NovaMartLoadError(f"No CSV converter is defined for {table_name}.{column.name}.")


def load_novamart_dataset(session: Session, data_root: Path) -> dict[str, object]:
    """Validate then upsert all NovaMart v1 rows as historical source records.

    The caller owns the surrounding database transaction so every source table and
    its provenance metadata commit or roll back together.
    """
    metadata, tables = _read_tables(data_root)
    config = metadata["config"]
    manifest = metadata["manifest"]
    files = metadata["files"]
    config_hash = str(manifest["configuration_checksum"])
    version_id = uuid5(NAMESPACE_URL, f"{SOURCE_ID}/{config_hash}")
    digest_set = hashlib.sha256(
        "".join(
            str(item["sha256"]) for item in sorted(files, key=lambda item: item["file_name"])
        ).encode()
    ).hexdigest()
    batch_id = hashlib.sha256(
        f"{SOURCE_ID}/normalized-v1/{config_hash}/{digest_set}".encode()
    ).hexdigest()

    existing_batch = session.get(IngestionBatch, batch_id)
    if existing_batch is not None and existing_batch.status == "LOADED":
        return {
            "dataset_source_id": SOURCE_ID,
            "dataset_version_id": str(version_id),
            "ingestion_batch_id": batch_id,
            "status": "ALREADY_LOADED",
            "table_counts": manifest["table_counts"],
            "business_records": sum(len(rows) for rows in tables.values()),
        }

    source = session.get(DatasetSource, SOURCE_ID)
    if source is None:
        source = DatasetSource(
            source_id=SOURCE_ID,
            name="NovaMart v1 synthetic e-commerce operations dataset",
            publisher="User-provided archive",
            source_url="https://local.invalid/novamart-v1",
            license_name="No license statement included in the archive",
            license_url="https://local.invalid/license-not-stated",
            attribution_text="User-provided NovaMart v1 generated dataset.",
            use_restrictions=(
                "Keep local; confirm dataset creator and rights before redistribution."
            ),
            geography="India; one fictional store",
            currency=str(config["currency"]),
            source_timezone=str(config["timezone"]),
            date_coverage=f"{config['historical_start']} through {config['historical_end']}",
            created_at=datetime.now(UTC),
        )
        session.add(source)
        session.flush()

    version = session.get(DatasetVersion, version_id)
    if version is None:
        version = session.scalar(
            select(DatasetVersion).where(
                DatasetVersion.dataset_source_id == SOURCE_ID,
                DatasetVersion.version_label == VERSION_LABEL,
            )
        )
    if version is not None:
        stored_files = {
            item["file_name"]: (item.get("sha256"), item.get("size_bytes"))
            for item in version.file_manifest
        }
        current_files = {
            item["file_name"]: (item.get("sha256"), item.get("size_bytes")) for item in files
        }
        if version.schema_fingerprint != config_hash or stored_files != current_files:
            raise NovaMartLoadError(
                "An existing NovaMart v1 record has different source checksums."
            )
        version.file_manifest = files
    if version is None:
        version = DatasetVersion(
            id=version_id,
            dataset_source_id=SOURCE_ID,
            version_label=VERSION_LABEL,
            file_manifest=files,
            date_coverage={
                "start": config["historical_start"],
                "end_exclusive": "2026-12-01",
                "timezone": config["timezone"],
            },
            schema_fingerprint=config_hash,
            retrieved_at=datetime.now(UTC),
        )
        session.add(version)
        session.flush()
    version_id = version.id

    now = datetime.now(UTC)
    if existing_batch is None:
        total_rows = sum(len(rows) for rows in tables.values())
        session.add(
            IngestionBatch(
                batch_id=batch_id,
                dataset_version_id=version_id,
                status="STAGED",
                rows_read=total_rows,
                rows_accepted=total_rows,
                rows_rejected=0,
                validation_summary={"counts_by_table": manifest["table_counts"], "errors": []},
                mapping_version=MAPPING_VERSION,
                transform_version=TRANSFORM_VERSION,
                started_at=now,
                completed_at=now,
            )
        )
        session.flush()

    summary: dict[str, dict[str, int]] = {}
    for table_name, model in TABLE_MODELS.items():
        summary[table_name] = {"processed": 0, "inserted": 0, "updated": 0, "skipped": 0}
        for row in tables[table_name]:
            row_id = row["id"]
            converted: dict[str, Any] = {}
            for column in model.__table__.columns:
                if column.name in {"dataset_version_id", "ingestion_batch_id"}:
                    continue
                converted[column.name] = _convert(row[column.name], column, table_name, row_id)
            existing = session.get(model, row_id)
            if existing is not None and existing.dataset_version_id != version_id:
                raise NovaMartLoadError(
                    f"Source ID {row_id} in {table_name} belongs to another dataset version."
                )
            summary[table_name]["processed"] += 1
            if existing is None:
                session.add(
                    model(
                        **converted,
                        dataset_version_id=version_id,
                        ingestion_batch_id=batch_id,
                    )
                )
                summary[table_name]["inserted"] += 1
                continue
            changed = False
            for field, value in converted.items():
                if getattr(existing, field) != value:
                    setattr(existing, field, value)
                    changed = True
            if existing.ingestion_batch_id != batch_id:
                existing.ingestion_batch_id = batch_id
                changed = True
            summary[table_name]["updated" if changed else "skipped"] += 1
        session.flush()

    session.flush()
    batch = session.get(IngestionBatch, batch_id)
    assert batch is not None
    batch.status = "LOADED"
    batch.completed_at = datetime.now(UTC)
    batch.validation_summary = {
        "counts_by_table": manifest["table_counts"],
        "records": summary,
        "foreign_keys_validated": len(FOREIGN_KEYS),
        "polymorphic_inventory_references_validated": sum(
            len(rows) for rows in tables["inventory_movements"]
        ),
        "configuration_checksum_valid": True,
        "csv_checksums_valid": len(files),
    }
    session.flush()
    return {
        "dataset_source_id": SOURCE_ID,
        "dataset_version_id": str(version_id),
        "ingestion_batch_id": batch_id,
        "status": "LOADED",
        "table_counts": manifest["table_counts"],
        "records": summary,
        "business_records": sum(len(rows) for rows in tables.values()),
        "dataset": "NovaMart synthetic dataset; not real EPAM Store transactions",
        "currency": config["currency"],
        "business_timezone": config["timezone"],
    }
