"""Reviewed NovaMart investigation scenarios derived from the supplied ground truth."""

from datetime import date

from app.agents.contracts import InvestigationDomain, InvestigationRequest

NOVAMART_SCENARIOS = (
    {
        "id": "supplier-stockout-001",
        "question": (
            "Check stock and late supplier deliveries for Bluetooth Earbuds and Power Bank."
        ),
        "start": date(2026, 10, 17),
        "end_exclusive": date(2026, 11, 1),
        "domain": InvestigationDomain.INVENTORY,
        "expected_terms": ("purchase orders", "stock snapshot"),
        "limitations": ("single latest snapshot", "do not estimate lost sales"),
    },
    {
        "id": "marketing-001",
        "question": "How did the Mega Electronics Campaign perform during this period?",
        "start": date(2026, 10, 17),
        "end_exclusive": date(2026, 11, 16),
        "domain": InvestigationDomain.MARKETING,
        "expected_terms": ("mega electronics campaign", "roas"),
        "limitations": ("does not prove ads caused sales",),
    },
    {
        "id": "quality-001",
        "question": "Review ratings and product tickets for Wireless Headphones.",
        "start": date(2026, 10, 25),
        "end_exclusive": date(2026, 11, 11),
        "domain": InvestigationDomain.SUPPORT,
        "expected_terms": ("wireless headphones", "rating", "tickets"),
        "limitations": ("refunds lack product ids",),
    },
    {
        "id": "payment-001",
        "question": "Did UPI payment failures occur, and what reasons were recorded?",
        "start": date(2026, 11, 5),
        "end_exclusive": date(2026, 11, 13),
        "domain": InvestigationDomain.PAYMENTS,
        "expected_terms": ("upi", "failure reasons", "gateway_timeout"),
        "limitations": ("outside this dataset",),
    },
    {
        "id": "promotion-001",
        "question": "Summarize paid sales associated with the FESTIVE20 promotion.",
        "start": date(2026, 11, 16),
        "end_exclusive": date(2026, 12, 1),
        "domain": InvestigationDomain.MARKETING,
        "expected_terms": ("festive20", "paid orders"),
        "limitations": ("do not prove the promotion caused extra sales",),
    },
)


def scenario_request(scenario: dict[str, object]) -> InvestigationRequest:
    """Build a validated request for one reviewed ground-truth scenario."""
    return InvestigationRequest(
        question=str(scenario["question"]),
        start_date=scenario["start"],
        end_date_exclusive=scenario["end_exclusive"],
    )
