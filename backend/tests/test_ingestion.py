import hashlib
from pathlib import Path

import pytest

from app.ingestion.contracts import DatasetSource
from app.ingestion.pipeline import IngestionError, profile_csv, stage_csv
from app.ingestion.registry import get_source, load_catalog
from app.ingestion.relationships import review_relationships


def test_source_catalog_records_license_and_geography() -> None:
    catalog = load_catalog(Path(__file__).parents[2] / "data/catalog/sources.json")
    olist = get_source(catalog, "olist-brazilian-ecommerce")
    uci = get_source(catalog, "uci-online-retail-ii")

    assert olist.use_status == "selected"
    assert "Non-commercial" in olist.use_restrictions
    assert olist.geography == "Brazil"
    assert olist.currency == "BRL"
    assert uci.use_status == "deferred"
    assert uci.currency == "GBP"


def test_csv_staging_preserves_raw_quarantines_bad_rows_and_is_idempotent(
    tmp_path: Path,
) -> None:
    source_file = tmp_path / "orders.csv"
    source_file.write_text(
        "order_id,status\n001,delivered\n001,duplicate\n,missing-id\n002,canceled\n",
        encoding="utf-8",
    )
    original_hash = hashlib.sha256(source_file.read_bytes()).hexdigest()
    source = DatasetSource(
        source_id="test-source",
        name="Test source",
        publisher="Tests",
        source_url="https://example.test/data",
        license_name="Test license",
        license_url="https://example.test/license",
        attribution_text="Test attribution",
        use_status="selected",
        use_restrictions="Test use only",
        domain=["commerce"],
        geography="Test geography",
        required_columns=["order_id", "status"],
        source_record_key="order_id",
    )
    paths = {
        "raw_root": tmp_path / "raw",
        "staging_root": tmp_path / "staging",
        "quarantine_root": tmp_path / "quarantine",
        "batch_root": tmp_path / "manifests/batches",
    }

    first = stage_csv(source, source_file, **paths)
    raw_file = paths["raw_root"] / "test-source" / first.source_version / "orders.csv"
    accepted = paths["staging_root"] / "test-source" / first.batch_id / "orders.csv"
    quarantined = paths["quarantine_root"] / "test-source" / first.batch_id / "orders.jsonl"
    assert first.rows_read == 4
    assert first.rows_accepted == 3
    assert first.rows_rejected == 1
    assert first.files[0].duplicate_key_count == 1
    assert hashlib.sha256(source_file.read_bytes()).hexdigest() == original_hash
    assert hashlib.sha256(raw_file.read_bytes()).hexdigest() == original_hash
    assert accepted.read_text(encoding="utf-8").count("\n") == 4
    assert '"row_number": 4' in quarantined.read_text(encoding="utf-8")

    second = stage_csv(source, source_file, **paths)
    assert second.batch_id == first.batch_id
    assert second.model_dump() == first.model_dump()


def test_csv_staging_rejects_unregistered_columns_and_wrong_file_type(tmp_path: Path) -> None:
    source = DatasetSource(
        source_id="test-source",
        name="Test source",
        publisher="Tests",
        source_url="https://example.test/data",
        license_name="Test license",
        license_url="https://example.test/license",
        attribution_text="Test attribution",
        use_status="selected",
        use_restrictions="Test use only",
        domain=["commerce"],
        geography="Test geography",
        required_columns=["required_field"],
    )
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("wrong_field\nvalue\n", encoding="utf-8")
    roots = [tmp_path / name for name in ("raw", "staging", "quarantine", "batches")]
    kwargs = dict(
        zip(("raw_root", "staging_root", "quarantine_root", "batch_root"), roots, strict=True)
    )

    with pytest.raises(IngestionError, match="Required columns"):
        stage_csv(source, bad_csv, **kwargs)
    with pytest.raises(IngestionError, match="CSV files only"):
        stage_csv(source, tmp_path / "bad.xlsx", **kwargs)


def test_date_profile_and_staging_quarantine_invalid_dates(tmp_path: Path) -> None:
    source_file = tmp_path / "events.csv"
    source_file.write_text(
        "event_id,event_at\n1,2024-01-02T03:04:05Z\n2,not-a-date\n",
        encoding="utf-8",
    )
    source = DatasetSource(
        source_id="date-source",
        name="Date test source",
        publisher="Tests",
        source_url="https://example.test/data",
        license_name="Test license",
        license_url="https://example.test/license",
        attribution_text="Test attribution",
        use_status="selected",
        use_restrictions="Test use only",
        domain=["events"],
        geography="Test geography",
        file_contracts={
            "events.csv": {
                "required_columns": ["event_id"],
                "source_record_key": "event_id",
                "date_columns": ["event_at"],
            }
        },
    )
    profile = profile_csv(source_file, "event_id", ["event_at"])
    assert profile["date_ranges"]["event_at"]["min"] == "2024-01-02T03:04:05+00:00"
    assert profile["invalid_date_counts"] == {"event_at": 1}

    result = stage_csv(
        source,
        source_file,
        raw_root=tmp_path / "raw",
        staging_root=tmp_path / "staging",
        quarantine_root=tmp_path / "quarantine",
        batch_root=tmp_path / "batches",
    )
    assert result.rows_accepted == 1
    assert result.rows_rejected == 1
    assert result.validation_counts == {"INVALID_DATE_VALUE": 1}


def test_relationship_review_reports_counts_without_source_keys(tmp_path: Path) -> None:
    orders = tmp_path / "orders.csv"
    items = tmp_path / "items.csv"
    orders.write_text("order_id\norder-1\n", encoding="utf-8")
    items.write_text("order_id\norder-1\nmissing-order\n", encoding="utf-8")

    report = review_relationships(
        {"orders.csv": orders, "items.csv": items},
        [
            {
                "source_file": "items.csv",
                "source_column": "order_id",
                "target_file": "orders.csv",
                "target_column": "order_id",
                "nullable": False,
            }
        ],
    )

    assert report["overall_status"] == "REVIEW"
    check = report["checks"][0]
    assert check["unmatched_source_rows"] == 1
    assert check["status"] == "REVIEW"
    assert "missing-order" not in str(report)
