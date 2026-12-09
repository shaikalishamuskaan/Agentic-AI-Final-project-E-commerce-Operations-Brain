"""Privacy-safe source-key and foreign-key review for Olist CSV files."""

import csv
import json
from pathlib import Path


def _values(path: Path, column: str) -> list[str]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not reader.fieldnames or column not in reader.fieldnames:
            raise ValueError(f"Expected column {column!r} in {path.name}.")
        return [(row.get(column) or "").strip() for row in reader]


def review_relationships(
    raw_files: dict[str, Path], checks: list[dict[str, object]]
) -> dict[str, object]:
    """Count key coverage without retaining or printing any source identifiers."""
    reports = []
    for check in checks:
        source_file = str(check["source_file"])
        source_column = str(check["source_column"])
        target_file = str(check["target_file"])
        target_column = str(check["target_column"])
        target_values = _values(raw_files[target_file], target_column)
        target_keys = {value for value in target_values if value}
        source_values = _values(raw_files[source_file], source_column)
        nonempty = [value for value in source_values if value]
        unmatched = sum(value not in target_keys for value in nonempty)
        nullable = bool(check.get("nullable", False))
        duplicate_target_keys = len(target_values) - len(target_keys)
        status = "PASS"
        if (
            unmatched
            or duplicate_target_keys
            or (not nullable and len(nonempty) != len(source_values))
        ):
            status = "REVIEW"
        reports.append(
            {
                "source_file": source_file,
                "source_column": source_column,
                "target_file": target_file,
                "target_column": target_column,
                "source_rows": len(source_values),
                "source_nonempty_keys": len(nonempty),
                "target_distinct_keys": len(target_keys),
                "target_duplicate_keys": duplicate_target_keys,
                "unmatched_source_rows": unmatched,
                "nullable": nullable,
                "status": status,
            }
        )
    return {
        "checks": reports,
        "overall_status": "REVIEW"
        if any(item["status"] == "REVIEW" for item in reports)
        else "PASS",
    }


def load_relationship_checks(path: Path) -> list[dict[str, object]]:
    with path.open(encoding="utf-8") as file:
        return json.load(file)["relationship_checks"]
