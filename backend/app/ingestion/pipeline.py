"""Immutable raw-file registration and idempotent CSV staging."""

import csv
import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

from app.ingestion.contracts import (
    BatchStatus,
    CsvContract,
    DatasetSource,
    FileManifest,
    IngestionBatchResult,
)


class IngestionError(ValueError):
    """Raised when a source file or its contract cannot be safely staged."""


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as source_file:
        for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _schema_hash(columns: list[str]) -> str:
    return hashlib.sha256(json.dumps(columns, separators=(",", ":")).encode()).hexdigest()


def profile_csv(
    path: Path,
    source_record_key: str | list[str] | None = None,
    date_columns: list[str] | None = None,
) -> dict[str, object]:
    """Return a deterministic structural profile without changing source bytes."""
    with path.open(encoding="utf-8-sig", newline="") as source_file:
        reader = csv.DictReader(source_file)
        if not reader.fieldnames or any(not name for name in reader.fieldnames):
            raise IngestionError("CSV must have a non-empty header row.")
        columns = list(reader.fieldnames)
        key_columns = (
            [source_record_key] if isinstance(source_record_key, str) else source_record_key or []
        )
        missing_key_columns = sorted(set(key_columns) - set(columns))
        missing_date_columns = sorted(set(date_columns or []) - set(columns))
        if missing_key_columns or missing_date_columns:
            raise IngestionError(
                "Contract columns are missing: "
                + ", ".join(sorted(set(missing_key_columns + missing_date_columns)))
            )
        null_counts = dict.fromkeys(columns, 0)
        seen_keys: set[tuple[str, ...]] = set()
        duplicate_key_count = 0
        date_min: dict[str, datetime] = {}
        date_max: dict[str, datetime] = {}
        invalid_date_counts = dict.fromkeys(date_columns or [], 0)
        row_count = 0
        for row in reader:
            row_count += 1
            for column in columns:
                if row.get(column) is None or not row[column].strip():
                    null_counts[column] += 1
            if key_columns and all(
                row.get(column) and row[column].strip() for column in key_columns
            ):
                key = tuple(row[column].strip() for column in key_columns)
                if key in seen_keys:
                    duplicate_key_count += 1
                else:
                    seen_keys.add(key)
            for column in date_columns or []:
                value = row.get(column, "").strip()
                if not value:
                    continue
                try:
                    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                except ValueError:
                    invalid_date_counts[column] += 1
                    continue
                date_min[column] = min(date_min.get(column, parsed), parsed)
                date_max[column] = max(date_max.get(column, parsed), parsed)
    return {
        "file_name": path.name,
        "size_bytes": path.stat().st_size,
        "row_count": row_count,
        "columns": columns,
        "null_counts": null_counts,
        "duplicate_key_count": duplicate_key_count,
        "date_ranges": {
            column: {"min": date_min[column].isoformat(), "max": date_max[column].isoformat()}
            for column in date_min
        },
        "invalid_date_counts": invalid_date_counts,
        "schema_fingerprint": _schema_hash(columns),
    }


def stage_csv(
    source: DatasetSource,
    input_path: Path,
    *,
    raw_root: Path,
    staging_root: Path,
    quarantine_root: Path,
    batch_root: Path,
    mapping_version: str = "unmapped",
    transform_version: str = "csv-stage-v2",
) -> IngestionBatchResult:
    """Copy a source file once, profile it, and separate invalid rows for review.

    This stage does not publish canonical data. Repeated calls with the same
    source bytes and version return the existing batch manifest.
    """
    if input_path.suffix.lower() != ".csv":
        raise IngestionError("The initial staging contract accepts CSV files only.")
    if not input_path.is_file():
        raise IngestionError("Input file does not exist.")

    started_at = datetime.now(UTC)
    source_hash, size_bytes = _hash_file(input_path)
    source_version = source_hash[:16]
    file_name = input_path.name
    batch_key = "\0".join(
        (source.source_id, source_version, source_hash, mapping_version, transform_version)
    )
    batch_id = hashlib.sha256(batch_key.encode()).hexdigest()
    result_path = batch_root / f"{batch_id}.json"
    if result_path.exists():
        return IngestionBatchResult.model_validate_json(result_path.read_text(encoding="utf-8"))

    raw_path = raw_root / source.source_id / source_version / file_name
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    if raw_path.exists():
        if _hash_file(raw_path)[0] != source_hash:
            raise IngestionError("Existing raw file differs from the selected source bytes.")
    else:
        raw_path_tmp = raw_path.with_suffix(raw_path.suffix + ".partial")
        with input_path.open("rb") as original, raw_path_tmp.open("xb") as copy:
            shutil.copyfileobj(original, copy, length=1024 * 1024)
        if _hash_file(raw_path_tmp)[0] != source_hash:
            raw_path_tmp.unlink(missing_ok=True)
            raise IngestionError("Raw copy checksum verification failed.")
        raw_path_tmp.replace(raw_path)

    contract = source.file_contracts.get(file_name, CsvContract())
    source_key = contract.source_record_key or source.source_record_key
    profile = profile_csv(raw_path, source_key, contract.date_columns)
    columns = profile["columns"]
    required_columns = contract.required_columns or source.required_columns
    missing_columns = sorted(set(required_columns) - set(columns))
    if missing_columns:
        raise IngestionError(f"Required columns are missing: {', '.join(missing_columns)}")

    file_manifest = FileManifest(
        file_name=file_name,
        sha256=source_hash,
        size_bytes=size_bytes,
        row_count=int(profile["row_count"]),
        columns=columns,
        schema_fingerprint=str(profile["schema_fingerprint"]),
        duplicate_key_count=int(profile["duplicate_key_count"]),
    )
    staging_dir = staging_root / source.source_id / batch_id
    quarantine_dir = quarantine_root / source.source_id / batch_id
    staging_dir.mkdir(parents=True, exist_ok=True)
    quarantine_dir.mkdir(parents=True, exist_ok=True)
    accepted_path = staging_dir / file_name
    rejected_path = quarantine_dir / f"{Path(file_name).stem}.jsonl"
    issue_counts: dict[str, int] = {}
    rows_accepted = 0
    rows_rejected = 0

    with (
        raw_path.open(encoding="utf-8-sig", newline="") as raw_file,
        accepted_path.open("w", encoding="utf-8", newline="") as accepted_file,
        rejected_path.open("w", encoding="utf-8") as rejected_file,
    ):
        reader = csv.DictReader(raw_file)
        writer = csv.DictWriter(accepted_file, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row_number, row in enumerate(reader, start=2):
            reasons = [
                column
                for column in required_columns
                if row.get(column) is None or not row[column].strip()
            ]
            invalid_dates = []
            for column in contract.date_columns:
                value = row.get(column, "").strip()
                if value:
                    try:
                        datetime.fromisoformat(value.replace("Z", "+00:00"))
                    except ValueError:
                        invalid_dates.append(column)
            reasons.extend(invalid_dates)
            if reasons:
                rows_rejected += 1
                rule = "INVALID_DATE_VALUE" if invalid_dates else "REQUIRED_VALUE_MISSING"
                issue_counts[rule] = issue_counts.get(rule, 0) + 1
                rejected_file.write(
                    json.dumps(
                        {
                            "row_number": row_number,
                            "rule": rule,
                            "columns": reasons,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
            else:
                rows_accepted += 1
                writer.writerow(row)

    completed_at = datetime.now(UTC)
    result = IngestionBatchResult(
        batch_id=batch_id,
        source_id=source.source_id,
        source_version=source_version,
        status=(BatchStatus.STAGED_WITH_REJECTIONS if rows_rejected else BatchStatus.STAGED),
        files=[file_manifest],
        rows_read=rows_accepted + rows_rejected,
        rows_accepted=rows_accepted,
        rows_rejected=rows_rejected,
        validation_counts=issue_counts,
        mapping_version=mapping_version,
        transform_version=transform_version,
        started_at=started_at,
        completed_at=completed_at,
    )
    batch_root.mkdir(parents=True, exist_ok=True)
    result_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    (staging_dir / "profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return result
