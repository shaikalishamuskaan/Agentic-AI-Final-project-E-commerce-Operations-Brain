import json
import subprocess
import sys
from pathlib import Path

from app.evaluation.cases_v1 import DATASET_VERSION, load_evaluation_cases
from app.evaluation.report_checks import deterministic_failures


def test_evaluation_dataset_is_versioned_and_covers_expected_case_count() -> None:
    cases = load_evaluation_cases()

    assert 30 <= len(cases) <= 50
    assert len({case["case_id"] for case in cases}) == len(cases)
    assert {case["dataset_version"] for case in cases} == {DATASET_VERSION}
    assert {case["category"] for case in cases} >= {
        "historical",
        "simulated",
        "combined",
        "missing-data",
        "contradictory-evidence",
        "action-safety",
    }


def test_deterministic_report_checks_enforce_mode_evidence_and_cause() -> None:
    case = next(case for case in load_evaluation_cases() if case["case_id"] == "hist-sales-total")
    report = {
        "schema_version": "investigation-report-v1",
        "data_mode": case["data_mode"],
        "additional_investigation_cycles": 1,
        "findings": [
            {
                "domain": "SALES",
                "evidence": [{"record_type": "commerce_sales_aggregate"}],
            }
        ],
        "root_cause_assessment": {"candidate_causes": [{"classification": "UNKNOWN"}]},
    }

    assert deterministic_failures(case, report) == []
    report["data_mode"] = "SIMULATED"
    report["additional_investigation_cycles"] = 3
    assert deterministic_failures(case, report) == [
        "data_mode_mismatch",
        "reflection_cycle_limit",
    ]


def test_evaluation_runner_outputs_sanitized_deterministic_results(tmp_path: Path) -> None:
    case = next(case for case in load_evaluation_cases() if case["case_id"] == "hist-sales-empty")
    report = {
        "schema_version": "investigation-report-v1",
        "data_mode": case["data_mode"],
        "additional_investigation_cycles": 0,
        "findings": [
            {
                "domain": "SALES",
                "statement": "Contact user@example.com with password=secret-value",
                "evidence": [],
            }
        ],
        "root_cause_assessment": {"candidate_causes": [{"classification": "UNKNOWN"}]},
    }
    source = tmp_path / "reports.jsonl"
    source.write_text(json.dumps({"case_id": case["case_id"], "report": report}) + "\n")

    result = subprocess.run(
        [sys.executable, "evaluation/run_deepeval.py", str(source)],
        cwd=Path(__file__).resolve().parents[1],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "user@example.com" not in result.stdout
    assert "secret-value" not in result.stdout
    output = json.loads(result.stdout)
    assert output["dataset_version"] == DATASET_VERSION
    assert output["case_id"] == case["case_id"]
    assert output["deterministic_failures"] == []
