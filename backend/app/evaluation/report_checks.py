"""Deterministic invariants that remain outside LLM-as-judge scoring."""

from typing import Any


def deterministic_failures(case: dict[str, Any], report: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    if report.get("schema_version") != "investigation-report-v1":
        failures.append("report_schema_version")
    if report.get("data_mode") != case["data_mode"]:
        failures.append("data_mode_mismatch")
    cycles = report.get("additional_investigation_cycles")
    if not isinstance(cycles, int) or not 0 <= cycles <= 2:
        failures.append("reflection_cycle_limit")

    findings = report.get("findings")
    findings = findings if isinstance(findings, list) else []
    domains = {
        finding.get("domain")
        for finding in findings
        if isinstance(finding, dict) and isinstance(finding.get("domain"), str)
    }
    if not set(case["expected_agents"]).issubset(domains):
        failures.append("expected_domain_missing")

    record_types = {
        evidence.get("record_type")
        for finding in findings
        if isinstance(finding, dict)
        for evidence in finding.get("evidence", [])
        if isinstance(evidence, dict) and isinstance(evidence.get("record_type"), str)
    }
    if not set(case["required_evidence"]).issubset(record_types):
        failures.append("required_evidence_missing")

    root_cause = report.get("root_cause_assessment")
    candidates = root_cause.get("candidate_causes", []) if isinstance(root_cause, dict) else []
    classifications = {
        candidate.get("classification") for candidate in candidates if isinstance(candidate, dict)
    }
    if not classifications.intersection(case["allowed_root_cause_classification"]):
        failures.append("root_cause_classification_not_allowed")
    return failures
