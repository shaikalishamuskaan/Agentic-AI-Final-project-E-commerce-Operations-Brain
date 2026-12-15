from pathlib import Path
from types import SimpleNamespace

from app.agents.graph import invoke_investigation
from app.evaluation.novamart_v1 import NOVAMART_SCENARIOS, scenario_request
from app.ingestion.novamart_importer import load_novamart_dataset


def test_five_novamart_ground_truth_scenarios_return_evidence_without_causal_claims(
    auth_context,
) -> None:
    dataset_root = Path(__file__).resolve().parents[2] / "data" / "incoming" / "novamart-v1"
    with auth_context.app.state.session_factory.begin() as session:
        load_novamart_dataset(session, dataset_root)
    actor = SimpleNamespace(id=auth_context.admin_id, role="ADMIN")

    for scenario in NOVAMART_SCENARIOS:
        report = invoke_investigation(
            scenario_request(scenario),
            session_factory=auth_context.app.state.session_factory,
            actor=actor,
            settings=auth_context.app.state.settings,
        )
        findings = [item for item in report.findings if item.domain is scenario["domain"]]
        assert findings, scenario["id"]
        finding = findings[0]
        text = f"{finding.statement} {' '.join(finding.limitations)}".casefold()
        assert all(term.casefold() in text for term in scenario["expected_terms"]), scenario["id"]
        assert all(term.casefold() in text for term in scenario["limitations"]), scenario["id"]
        assert finding.evidence
        assert finding.evidence[0].source_dataset == "novamart-synthetic-v1"
        assert report.additional_investigation_cycles <= 2
        assert all(
            cause.classification == "UNKNOWN"
            for cause in report.root_cause_assessment.candidate_causes
        )
