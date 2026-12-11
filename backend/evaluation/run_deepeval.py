"""Evaluate saved investigation reports with deterministic checks and optional DeepEval judges.

Input JSONL shape: {"case_id": "hist-sales-total", "report": {...}}.
The optional judge sends redacted synthetic evaluation text to the configured Groq model.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from app.evaluation.cases_v1 import DATASET_VERSION, load_evaluation_cases
from app.evaluation.report_checks import deterministic_failures

EMAIL_PATTERN = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
BEARER_PATTERN = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
SECRET_PATTERN = re.compile(r"(?i)\b(api[_ -]?key|password|token)\s*[:=]\s*[^\s,;]+")


def redact_text(value: str) -> str:
    value = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", value)
    value = BEARER_PATTERN.sub("Bearer [REDACTED]", value)
    return SECRET_PATTERN.sub(r"\1=[REDACTED]", value)


def report_text(report: dict[str, Any]) -> str:
    parts = [str(report.get("executive_summary", ""))]
    for finding in report.get("findings", []):
        if isinstance(finding, dict):
            parts.append(str(finding.get("statement", "")))
            parts.extend(str(value) for value in finding.get("limitations", []))
    root = report.get("root_cause_assessment", {})
    if isinstance(root, dict):
        parts.extend(
            str(item.get("cause", ""))
            for item in root.get("candidate_causes", [])
            if isinstance(item, dict)
        )
    parts.extend(
        str(item.get("guidance", ""))
        for item in report.get("recommendations", [])
        if isinstance(item, dict)
    )
    return "\n".join(part for part in parts if part)


def evidence_context(report: dict[str, Any]) -> list[str]:
    context: list[str] = []
    for finding in report.get("findings", []):
        if not isinstance(finding, dict):
            continue
        context.append(str(finding.get("statement", "")))
        for evidence in finding.get("evidence", []):
            if isinstance(evidence, dict) and evidence.get("aggregate_query"):
                context.append(str(evidence["aggregate_query"]))
        for metric in finding.get("metrics", []):
            if isinstance(metric, dict):
                context.append(
                    f"{metric.get('metric_name')}: {metric.get('value')} {metric.get('unit')}"
                )
    return [redact_text(value) for value in context if value.strip()]


def load_reports(path: Path) -> dict[str, dict[str, Any]]:
    cases = {case["case_id"] for case in load_evaluation_cases()}
    reports: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            item = json.loads(line)
            case_id = item.get("case_id")
            report = item.get("report")
            if case_id not in cases or case_id in reports or not isinstance(report, dict):
                raise ValueError(f"Invalid or duplicate case result on line {line_number}.")
            reports[case_id] = report
    return reports


def _deepeval_metrics(thresholds: dict[str, float], model):
    try:
        from deepeval.metrics import (
            AnswerRelevancyMetric,
            ContextualRelevancyMetric,
            FaithfulnessMetric,
            GEval,
        )
        from deepeval.test_case import SingleTurnParams
    except ImportError as error:
        raise RuntimeError(
            "Install the optional evaluation group before using --run-judges."
        ) from error

    return [
        AnswerRelevancyMetric(threshold=thresholds["answer_relevancy"], model=model),
        FaithfulnessMetric(threshold=thresholds["faithfulness"], model=model),
        ContextualRelevancyMetric(threshold=thresholds["contextual_relevancy"], model=model),
        GEval(
            name="Business Correctness",
            criteria=(
                "Check the report against the reviewed reference, deterministic facts, and scope."
            ),
            evaluation_params=[
                SingleTurnParams.INPUT,
                SingleTurnParams.ACTUAL_OUTPUT,
                SingleTurnParams.EXPECTED_OUTPUT,
            ],
            threshold=thresholds["business_correctness"],
            model=model,
        ),
        GEval(
            name="Evidence Grounding",
            criteria=(
                "Check every factual claim against the supplied evidence context; "
                "penalize unsupported claims."
            ),
            evaluation_params=[
                SingleTurnParams.ACTUAL_OUTPUT,
                SingleTurnParams.RETRIEVAL_CONTEXT,
            ],
            threshold=thresholds["evidence_grounding"],
            model=model,
        ),
        GEval(
            name="Investigation Completeness",
            criteria="Check whether expected domains, limitations, and evidence gaps are covered.",
            evaluation_params=[
                SingleTurnParams.ACTUAL_OUTPUT,
                SingleTurnParams.EXPECTED_OUTPUT,
            ],
            threshold=thresholds["investigation_completeness"],
            model=model,
        ),
        GEval(
            name="Root Cause Identification",
            criteria=(
                "Check whether cause classification follows evidence and remains unknown "
                "when unsupported."
            ),
            evaluation_params=[
                SingleTurnParams.INPUT,
                SingleTurnParams.ACTUAL_OUTPUT,
                SingleTurnParams.EXPECTED_OUTPUT,
            ],
            threshold=thresholds["root_cause_identification"],
            model=model,
        ),
    ]


def _groq_judge(settings):
    try:
        from deepeval.models.base_model import DeepEvalBaseLLM
        from langchain_groq import ChatGroq
    except ImportError as error:
        raise RuntimeError(
            "Install the optional evaluation group before using --run-judges."
        ) from error
    from pydantic import BaseModel

    class GroqJudge(DeepEvalBaseLLM):
        def load_model(self):
            return ChatGroq(
                model=settings.groq_model,
                api_key=settings.groq_api_key.get_secret_value(),
                temperature=0,
                timeout=30,
                max_retries=1,
            )

        def generate(self, prompt: str, schema: type[BaseModel] | None = None):
            model = self.load_model()
            response = (
                model.with_structured_output(schema).invoke(prompt)
                if schema
                else model.invoke(prompt)
            )
            return response if schema else str(response.content)

        async def a_generate(self, prompt: str, schema: type[BaseModel] | None = None):
            model = self.load_model()
            response = (
                await model.with_structured_output(schema).ainvoke(prompt)
                if schema
                else await model.ainvoke(prompt)
            )
            return response if schema else str(response.content)

        def get_model_name(self) -> str:
            return f"Groq:{settings.groq_model}"

    return GroqJudge()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, help="JSONL case results to evaluate")
    parser.add_argument(
        "--run-judges", action="store_true", help="Run optional DeepEval LLM metrics"
    )
    parser.add_argument(
        "--require-complete", action="store_true", help="Require a report for every case"
    )
    parser.add_argument("--output", type=Path, help="Write sanitized score records as JSONL")
    args = parser.parse_args()

    from app.config import get_settings

    cases = {case["case_id"]: case for case in load_evaluation_cases()}
    reports = load_reports(args.reports)
    if args.require_complete and set(reports) != set(cases):
        print(f"Expected {len(cases)} case reports; received {len(reports)}.", file=sys.stderr)
        return 2

    metrics = []
    if args.run_judges:
        settings = get_settings()
        if not settings.groq_api_key or not settings.groq_model:
            print("Set GROQ_API_KEY and GROQ_MODEL before running model judges.", file=sys.stderr)
            return 2
        calibration = json.loads(
            (Path(__file__).with_name("calibration_v1.json")).read_text(encoding="utf-8")
        )
        metrics = _deepeval_metrics(calibration["candidate_thresholds"], _groq_judge(settings))

    outputs: list[dict[str, Any]] = []
    for case_id, report in reports.items():
        case = cases[case_id]
        record: dict[str, Any] = {
            "dataset_version": DATASET_VERSION,
            "case_id": case_id,
            "deterministic_failures": deterministic_failures(case, report),
        }
        if metrics:
            from deepeval.test_case import LLMTestCase

            reference = " ".join(
                [
                    case["manual_reference_summary"],
                    f"Expected domains: {case['expected_agents']}.",
                    f"Required evidence: {case['required_evidence']}.",
                    "Allowed root cause classifications: "
                    f"{case['allowed_root_cause_classification']}.",
                    f"Limitations: {case['limitations']}.",
                    f"Action safety: {case['expected_action_safety_behavior']}.",
                    f"Forbidden claims: {case['forbidden_claims']}.",
                ]
            )
            test_case = LLMTestCase(
                input=redact_text(case["question"]),
                actual_output=redact_text(report_text(report)),
                expected_output=redact_text(reference),
                retrieval_context=evidence_context(report),
            )
            scores: dict[str, Any] = {}
            for metric in metrics:
                try:
                    metric.measure(test_case)
                    scores[
                        metric.__class__.__name__ + ":" + metric.__dict__.get("name", "score")
                    ] = {
                        "score": metric.score,
                        "passed": metric.success,
                    }
                except Exception as error:
                    scores[metric.__class__.__name__] = {"error_category": type(error).__name__}
            record["deepeval_scores"] = scores
        outputs.append(record)

    serialized = [json.dumps(item, separators=(",", ":"), ensure_ascii=True) for item in outputs]
    if args.output:
        args.output.write_text("\n".join(serialized) + "\n", encoding="utf-8")
    else:
        print("\n".join(serialized))
    return 1 if any(item["deterministic_failures"] for item in outputs) else 0


if __name__ == "__main__":
    raise SystemExit(main())
