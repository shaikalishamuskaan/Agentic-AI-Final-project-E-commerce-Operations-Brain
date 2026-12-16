"""Evidence-building adapters from deterministic NovaMart analytics to agent findings."""

import re
from datetime import date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.contracts import (
    EvidenceReference,
    Finding,
    FindingClassification,
    InvestigationDomain,
    InvestigationRequest,
    MetricObservation,
    SourceProvenance,
)
from app.analytics.novamart import (
    PERIOD_END_EXCLUSIVE,
    PERIOD_START,
    get_novamart_analytics,
)
from app.analytics.provenance import DataMode
from app.core.time import business_date_utc_bounds
from app.database.models import (
    NovaMartCampaign,
    NovaMartOrder,
    NovaMartOrderItem,
    NovaMartPayment,
    NovaMartProduct,
    NovaMartStore,
)


def has_novamart_data(session: Session) -> bool:
    return session.scalar(select(NovaMartStore.id).limit(1)) is not None


def _product_revenue_declines(session: Session, request: InvestigationRequest) -> Finding:
    """Compare product-attributed paid revenue on the final day with its prior-week average."""
    assert request.start_date is not None and request.end_date_exclusive is not None
    target_day = request.end_date_exclusive - timedelta(days=1)
    baseline_start = target_day - timedelta(days=7)
    if baseline_start < PERIOD_START or request.end_date_exclusive > PERIOD_END_EXCLUSIVE:
        return _unavailable_finding(
            InvestigationDomain.SALES,
            request,
            "Product contributions to the sales change cannot be calculated because the full "
            "target day and seven-day baseline are not covered.",
            f"NovaMart source coverage is {PERIOD_START} through "
            f"{PERIOD_END_EXCLUSIVE - date.resolution}; choose a fully covered comparison window.",
        )
    start_at, end_at = business_date_utc_bounds(baseline_start, request.end_date_exclusive)
    rows = session.execute(
        select(
            NovaMartPayment.id,
            NovaMartPayment.order_id,
            NovaMartPayment.paid_at,
            NovaMartPayment.amount,
            NovaMartOrderItem.id.label("item_id"),
            NovaMartOrderItem.product_id,
            NovaMartOrderItem.line_total,
            NovaMartProduct.name,
        )
        .join(NovaMartOrder, NovaMartOrder.id == NovaMartPayment.order_id)
        .join(NovaMartOrderItem, NovaMartOrderItem.order_id == NovaMartOrder.id)
        .join(NovaMartProduct, NovaMartProduct.id == NovaMartOrderItem.product_id)
        .where(
            NovaMartPayment.status == "successful",
            NovaMartPayment.paid_at >= start_at,
            NovaMartPayment.paid_at < end_at,
            NovaMartOrder.total_amount > 0,
        )
        .order_by(NovaMartPayment.paid_at, NovaMartPayment.id, NovaMartProduct.name)
    ).all()
    if not rows:
        return _unavailable_finding(
            InvestigationDomain.SALES,
            request,
            "No successful paid sales were found in the target and baseline dates to compare "
            "product contributions.",
            "The product decline comparison requires paid orders with linked order items.",
        )
    order_lines: dict[str, dict[str, Decimal]] = {}
    for row in rows:
        order_lines.setdefault(row.order_id, {})[str(row.item_id)] = Decimal(row.line_total)
    daily: dict[date, dict[str, Decimal]] = {}
    product_names: dict[str, str] = {}
    payment_ids: list[str] = []
    for row in rows:
        paid_at = row.paid_at
        assert paid_at is not None
        business_day = paid_at.astimezone(ZoneInfo("Asia/Kolkata")).date()
        line_total = sum(order_lines[row.order_id].values(), Decimal("0"))
        allocated = (
            Decimal(row.amount) * Decimal(row.line_total) / line_total
            if line_total
            else Decimal("0")
        )
        daily.setdefault(business_day, {})[row.product_id] = (
            daily.setdefault(business_day, {}).get(row.product_id, Decimal("0")) + allocated
        )
        product_names[row.product_id] = row.name
        if str(row.id) not in payment_ids:
            payment_ids.append(str(row.id))
    baseline_days = [baseline_start + timedelta(days=offset) for offset in range(7)]
    declines: list[tuple[str, Decimal, Decimal, Decimal]] = []
    for product_id, name in product_names.items():
        baseline_average = sum(
            (daily.get(day, {}).get(product_id, Decimal("0")) for day in baseline_days),
            Decimal("0"),
        ) / Decimal(7)
        target_revenue = daily.get(target_day, {}).get(product_id, Decimal("0"))
        if baseline_average > target_revenue:
            declines.append(
                (product_id, baseline_average, target_revenue, baseline_average - target_revenue)
            )
    declines.sort(key=lambda item: (-item[3], product_names[item[0]]))
    limit = _requested_product_limit(request.question.casefold()) or 5
    selected = declines[:limit]
    if not selected:
        statement = (
            f"No product's paid revenue on {target_day} was below its preceding seven-day "
            "daily average."
        )
    else:
        details = "; ".join(
            f"{product_names[product_id]}: INR {current:.2f} versus INR {baseline:.2f}/day "
            f"(down INR {drop:.2f})"
            for product_id, baseline, current, drop in selected
        )
        statement = (
            f"Largest product-level paid-revenue declines on {target_day} versus the prior "
            f"seven-day average: {details}. This is descriptive and does not identify a cause."
        )
    evidence = EvidenceReference(
        evidence_id=f"novamart:product-paid-revenue-change:{baseline_start}:{target_day}",
        domain=InvestigationDomain.SALES,
        record_type="product_paid_revenue_change",
        record_ids=payment_ids[:200],
        aggregate_query=(
            "Allocate each successful order payment to its product lines by line-total share; "
            "compare target business date with preceding seven-day daily averages."
        ),
        record_origin=["HISTORICAL"],
        source_dataset="novamart-synthetic-v1",
        period_start=start_at,
        period_end_exclusive=end_at,
        currency="INR",
        metric_version="novamart-product-paid-sales-v1",
        limitations=[
            "The source is synthetic NovaMart data, not verified real store history.",
            "Revenue is allocated by line-total share; product-level refund attribution is "
            "unavailable.",
            "The comparison is descriptive and does not establish why sales changed.",
        ],
    )
    metrics = [
        MetricObservation(
            metric_name="product_paid_revenue_change",
            value=str((target - baseline).quantize(Decimal("0.01"))),
            unit="INR",
            currency="INR",
            period_start=baseline_start,
            period_end_exclusive=request.end_date_exclusive,
            dimensions={"product": product_names[product_id], "target_day": str(target_day)},
            metric_version="novamart-product-paid-sales-v1",
        )
        for product_id, baseline, target, _drop in selected
    ]
    return Finding(
        finding_id=f"novamart-product-paid-revenue-change-{target_day}",
        domain=InvestigationDomain.SALES,
        statement=statement,
        classification=FindingClassification.OBSERVED_FACT,
        evidence=[evidence],
        metrics=metrics,
        record_origins=["HISTORICAL"],
        confidence=1,
        confidence_explanation=(
            "Paid order amounts are deterministically allocated to linked product lines for "
            "the compared dates."
        ),
        limitations=evidence.limitations,
    )


def _unavailable_finding(
    domain: InvestigationDomain,
    request: InvestigationRequest,
    statement: str,
    limitation: str,
) -> Finding:
    return Finding(
        finding_id=(
            f"novamart-unavailable-{domain.value.lower()}-"
            f"{request.start_date}-{request.end_date_exclusive}"
        ),
        domain=domain,
        statement=statement,
        classification=FindingClassification.UNKNOWN,
        record_origins=["HISTORICAL"],
        confidence=0,
        confidence_explanation="The selected source does not contain the requested evidence.",
        limitations=[limitation],
    )


def _requested_product_limit(text: str) -> int | None:
    words = {
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
    }
    match = re.search(
        r"\b(?:top|first|any|only|give|show|list|retrieve|return|are|of)\s+(\d{1,2})\b|"
        r"\b(\d{1,2})\s+(?:products?|items?|results?)\b",
        text,
    )
    numeric_limit = next((group for group in match.groups() if group), None) if match else None
    if numeric_limit and 1 <= int(numeric_limit) <= 25:
        return int(numeric_limit)
    for word, value in words.items():
        if re.search(rf"\b{word}\b", text):
            return value
    return None


def _observations(
    domain: InvestigationDomain,
    data: dict[str, object],
    start: date,
    end: date,
) -> list[MetricObservation]:
    currency = str(data["currency"])
    values: list[tuple[str, object, str, bool]] = []
    if domain is InvestigationDomain.SALES:
        sales = data["sales"]
        assert isinstance(sales, dict)
        values = [
            ("total_orders", sales["total_orders"], "orders", False),
            ("paid_orders", sales["paid_orders"], "orders", False),
            ("gross_revenue", sales["gross_revenue"], "currency", True),
            ("successful_refunds", sales["successful_refunds"], "currency", True),
            ("net_revenue", sales["net_revenue"], "currency", True),
            ("average_paid_order_value", sales["average_paid_order_value"], "currency", True),
        ]
    elif domain is InvestigationDomain.INVENTORY:
        inventory = data["inventory"]
        assert isinstance(inventory, dict)
        values = [
            ("units_on_hand", inventory["units_on_hand"], "units", False),
            ("low_stock_rows", inventory["low_stock_rows"], "product_warehouse_rows", False),
            ("out_of_stock_rows", inventory["out_of_stock_rows"], "product_warehouse_rows", False),
            ("late_purchase_orders", inventory["late_purchase_orders"], "purchase_orders", False),
        ]
    elif domain is InvestigationDomain.MARKETING:
        marketing = data["marketing"]
        assert isinstance(marketing, dict)
        values = [
            ("campaign_spend", marketing["spend"], "currency", True),
            ("campaign_impressions", marketing["impressions"], "impressions", False),
            ("campaign_clicks", marketing["clicks"], "clicks", False),
            ("campaign_conversions", marketing["conversions"], "orders", False),
            ("attributed_revenue", marketing["attributed_revenue"], "currency", True),
            ("roas", marketing["roas"], "ratio", False),
        ]
    elif domain is InvestigationDomain.PAYMENTS:
        payments = data["payments"]
        assert isinstance(payments, dict)
        values = [
            ("payment_attempts", payments["attempts"], "attempts", False),
            ("successful_payment_attempts", payments["successful_attempts"], "attempts", False),
            ("failed_payment_attempts", payments["failed_attempts"], "attempts", False),
            ("payment_failure_rate_pct", payments["failure_rate"], "percent", False),
            (
                "orders_with_multiple_payment_attempts",
                payments["orders_with_multiple_attempts"],
                "orders",
                False,
            ),
        ]
    elif domain is InvestigationDomain.SUPPORT:
        support = data["customer_experience"]
        assert isinstance(support, dict)
        values = [
            ("support_tickets", support["tickets"], "tickets", False),
            ("reviews", support["reviews"], "reviews", False),
            ("average_review_rating", support["average_rating"], "rating_out_of_5", False),
            ("negative_reviews", support["negative_reviews_rating_1_or_2"], "reviews", False),
            ("successful_defect_refunds", support["defective_product_refunds"], "refunds", False),
            ("defect_refund_amount", support["defective_product_refund_amount"], "currency", True),
        ]

    metrics = []
    for name, value, unit, is_currency in values:
        if value is None:
            continue
        metrics.append(
            MetricObservation(
                metric_name=name,
                value=str(value),
                unit=unit,
                currency=currency if is_currency else None,
                period_start=start,
                period_end_exclusive=end,
                metric_version="novamart-kpis-v1",
            )
        )
    return metrics


def _domain_statement(
    domain: InvestigationDomain, data: dict[str, object]
) -> tuple[str, list[str]]:
    if domain is InvestigationDomain.SALES:
        sales = data["sales"]
        assert isinstance(sales, dict)
        categories = sales["paid_revenue_by_category"]
        assert isinstance(categories, list)
        top = ", ".join(
            f"{item['category']} ({data['currency']} {item['revenue']})" for item in categories[:3]
        )
        statement = (
            f"From {data['period_start']} to {data['period_end_exclusive']}, EPAM Store had "
            f"{sales['total_orders']} orders, including {sales['paid_orders']} paid orders. "
            f"Paid sales before refunds were {data['currency']} {sales['gross_revenue']}; "
            f"after {data['currency']} {sales['successful_refunds']} in successful refunds, "
            f"net sales were {data['currency']} {sales['net_revenue']}."
        )
        if top:
            statement += f" The leading categories were {top}."
        return statement, [
            "No profit is estimated because complete product cost history is unavailable."
        ]
    if domain is InvestigationDomain.INVENTORY:
        inventory = data["inventory"]
        assert isinstance(inventory, dict)
        low_stock = inventory["low_stock_products"]
        assert isinstance(low_stock, list)
        low_stock_summary = ", ".join(
            f"{item['product']} at {item['warehouse']} ({item['quantity_on_hand']} left; "
            f"reorder at {item['reorder_level']})"
            for item in low_stock[:10]
        )
        detail = f" Examples: {low_stock_summary}." if low_stock_summary else ""
        return (
            f"The latest stock snapshot ({inventory['snapshot_at']}) has "
            f"{inventory['units_on_hand']} units across {inventory['product_warehouse_rows']} "
            f"product and warehouse checks. {inventory['low_stock_rows']} checks are at or below "
            f"their reorder level, and {inventory['late_purchase_orders']} purchase orders arrived "
            f"late.{detail}",
            list(inventory["limitations"]),
        )
    if domain is InvestigationDomain.MARKETING:
        marketing = data["marketing"]
        assert isinstance(marketing, dict)
        campaigns = marketing["campaigns"]
        assert isinstance(campaigns, list)
        ranked_campaigns = sorted(
            (campaign for campaign in campaigns if campaign["roas"] is not None),
            key=lambda campaign: float(campaign["roas"]),
        )
        campaign_detail = ""
        if ranked_campaigns:
            worst = ranked_campaigns[0]
            campaign_detail = (
                f" The lowest-ROAS campaign was {worst['campaign']} "
                f"(ROAS {worst['roas']}, {data['currency']} "
                f"{worst['attributed_revenue']} attributed sales)."
            )
        promotions = data["promotions"]
        assert isinstance(promotions, dict)
        promo_rows = promotions["by_code"]
        assert isinstance(promo_rows, list)
        promo_detail = ", ".join(
            f"{item['code']} ({item['paid_orders']} paid orders)" for item in promo_rows
        )
        if promo_detail:
            campaign_detail += f" Promotion codes with paid orders: {promo_detail}."
        return (
            f"Campaigns recorded {marketing['impressions']} impressions, {marketing['clicks']} "
            f"clicks and {marketing['conversions']} conversions, spending {data['currency']} "
            f"{marketing['spend']} for {data['currency']} {marketing['attributed_revenue']} in "
            f"attributed sales (ROAS {marketing['roas'] or 'not available'}).{campaign_detail}",
            [
                str(marketing["limitation"]),
                str(promotions["limitation"]),
            ],
        )
    if domain is InvestigationDomain.PAYMENTS:
        payments = data["payments"]
        assert isinstance(payments, dict)
        methods = payments["attempts_by_method"]
        reasons = payments["failures_by_reason"]
        assert isinstance(methods, dict) and isinstance(reasons, dict)
        method_summary = ", ".join(f"{name}: {count}" for name, count in methods.items())
        reason_summary = ", ".join(f"{name}: {count}" for name, count in reasons.items())
        details = []
        if method_summary:
            details.append(f"Attempts by method: {method_summary}.")
        if reason_summary:
            details.append(f"Failure reasons: {reason_summary}.")
        suffix = f" {' '.join(details)}" if details else ""
        return (
            f"There were {payments['attempts']} payment attempts in this period; "
            f"{payments['failed_attempts']} failed, a "
            f"{payments['failure_rate'] or 'not available'}% failure rate. "
            f"{payments['orders_with_multiple_attempts']} orders had more than "
            f"one attempt.{suffix}",
            [
                "Payment failures may have causes outside this dataset; reason labels alone "
                "do not establish a gateway root cause."
            ],
        )
    support = data["customer_experience"]
    assert isinstance(support, dict)
    ratings = support["ratings_by_product"]
    tickets = support["tickets_by_product"]
    assert isinstance(ratings, dict) and isinstance(tickets, dict)
    lowest_rated = sorted(ratings.items(), key=lambda item: item[1])[:3]
    product_detail = ", ".join(
        f"{name}: rating {rating}/5, {tickets.get(name, 0)} linked tickets"
        for name, rating in lowest_rated
    )
    detail = f" Product details: {product_detail}." if product_detail else ""
    return (
        f"Customers opened {support['tickets']} support tickets and left {support['reviews']} "
        f"reviews, with an average rating of "
        f"{support['average_rating'] or 'not available'} out of 5. "
        f"There were {support['negative_reviews_rating_1_or_2']} low-rated reviews and "
        f"{support['defective_product_refunds']} successful defective-product refunds totalling "
        f"{data['currency']} {support['defective_product_refund_amount']}.{detail}",
        [str(support["limitation"])],
    )


def novamart_findings(
    session: Session,
    request: InvestigationRequest,
    domain: InvestigationDomain,
) -> list[Finding]:
    """Build one plain-language, evidence-backed fact from NovaMart historical tables."""
    if request.data_mode is DataMode.SIMULATED:
        return []
    assert request.start_date is not None and request.end_date_exclusive is not None
    if request.end_date_exclusive <= PERIOD_START or request.start_date >= PERIOD_END_EXCLUSIVE:
        return [
            _unavailable_finding(
                domain,
                request,
                (
                    f"No NovaMart {domain.value.lower()} records are available for the selected "
                    f"period. Historical coverage is {PERIOD_START} through "
                    f"{PERIOD_END_EXCLUSIVE - date.resolution} (end exclusive "
                    f"{PERIOD_END_EXCLUSIVE})."
                ),
                "The requested period does not overlap the available historical dataset.",
            )
        ]
    text = request.question.casefold()
    if re.search(r"\b(yesterday|today|last week|this week|last month|this month)\b", text) and (
        request.start_date < PERIOD_START or request.end_date_exclusive > PERIOD_END_EXCLUSIVE
    ):
        return [
            _unavailable_finding(
                domain,
                request,
                (
                    "The requested relative-date period is not fully covered by the historical "
                    f"source ({PERIOD_START} through {PERIOD_END_EXCLUSIVE - date.resolution})."
                ),
                "The report will not treat dates outside source coverage as zero activity.",
            )
        ]
    if domain is InvestigationDomain.SALES and re.search(r"\b(region|regional)\b", text):
        return [
            _unavailable_finding(
                domain,
                request,
                "Regional sales cannot be compared because the available source has no "
                "region field.",
                "The NovaMart dataset covers one store and does not include regional sales data.",
            )
        ]
    if domain is InvestigationDomain.SALES and re.search(
        r"\bcontribut\w*\b.*\b(drop|declin\w*)\b|\b(drop|declin\w*)\b.*\bcontribut\w*\b",
        text,
    ):
        return [_product_revenue_declines(session, request)]
    if (
        domain is InvestigationDomain.SALES
        and re.search(
            r"\bfewer orders?\b.*\blower order value\b|"
            r"\blower order value\b.*\bfewer orders?\b",
            text,
        )
        and not re.search(r"\b(compare|versus|vs\.?|between)\b", text)
    ):
        return [
            _unavailable_finding(
                domain,
                request,
                "The data cannot tell whether a sales drop came from fewer orders or lower order "
                "value without a comparison period.",
                "Choose comparable date ranges; the report must compare paid order counts and "
                "average paid order value across both periods.",
            )
        ]
    if (
        domain is InvestigationDomain.SALES
        and re.search(r"\b(anomal\w*|normal)\b", text)
        and not re.search(r"\b(yesterday|today|on \d{4}-\d{2}-\d{2})\b", text)
    ):
        return [
            _unavailable_finding(
                domain,
                request,
                "An anomaly check needs a specific date or comparison window.",
                "The question does not identify which sales date should be compared with its "
                "baseline.",
            )
        ]
    if (
        domain is InvestigationDomain.SALES
        and re.search(r"\bhigher than usual\b|\bmore than usual\b|\busual\b", text)
        and re.search(r"\b(refund|return)\w*\b", text)
    ):
        return [
            _unavailable_finding(
                domain,
                request,
                "Refunds and returns can be counted for a period, but this request needs a "
                "comparison baseline to say whether they are unusually high.",
                "Select the current period and a comparable baseline period; the source does not "
                "define a universal usual refund rate.",
            )
        ]
    if domain is InvestigationDomain.INVENTORY and re.search(
        r"\b(view(?:ed|s)?|browse(?:d)?|not purchased|conversion)\b", text
    ):
        return [
            _unavailable_finding(
                domain,
                request,
                "The source cannot identify products viewed but not purchased due to stock issues.",
                "The dataset has no product-view, cart, or stock-linked conversion events.",
            )
        ]
    if domain is InvestigationDomain.INVENTORY and re.search(
        r"\b(yesterday|today|last week|this week|historical|daily)\b", text
    ):
        return [
            _unavailable_finding(
                domain,
                request,
                "Historical day-by-day stock levels cannot be compared for the requested date.",
                "The NovaMart source contains a latest inventory snapshot, not daily stock "
                "history.",
            )
        ]
    if domain is InvestigationDomain.MARKETING and re.search(
        r"\bmiss\w*\b.*\bpromot\w*\b|\bpromot\w*\b.*\bmiss\w*\b",
        text,
    ):
        return [
            _unavailable_finding(
                domain,
                request,
                "Missed scheduled promotions cannot be confirmed from the available records.",
                "The source records promotion redemptions but not a complete schedule-to-delivery "
                "log.",
            )
        ]
    data = get_novamart_analytics(session, request.start_date, request.end_date_exclusive)
    if data["coverage"] != "AVAILABLE":
        return [
            _unavailable_finding(
                domain,
                request,
                f"No historical {domain.value.lower()} data is available for the requested period.",
                "; ".join(str(item) for item in data.get("limitations", []))
                or "The selected source has no records for this period.",
            )
        ]
    store = session.scalar(select(NovaMartStore).order_by(NovaMartStore.id).limit(1))
    assert store is not None
    start_at, end_at = business_date_utc_bounds(request.start_date, request.end_date_exclusive)
    statement, limitations = _domain_statement(domain, data)
    if request.start_date < PERIOD_START or request.end_date_exclusive > PERIOD_END_EXCLUSIVE:
        limitations.append(
            f"Historical source coverage is limited to {PERIOD_START} through "
            f"{PERIOD_END_EXCLUSIVE} (end exclusive); the requested period is only partially "
            "covered."
        )
    if re.search(r"\b(out of stock|stockout|stock-out)\b", text) and re.search(
        r"\bcampaign\w*\b", text
    ):
        limitations.append(
            "The source does not provide a verified product-to-campaign mapping, so it cannot "
            "confirm whether out-of-stock products had active campaigns."
        )
    if domain is InvestigationDomain.MARKETING and re.search(r"\b(paused|pause)\b", text):
        status_rows = session.execute(
            select(NovaMartCampaign.name, NovaMartCampaign.status).order_by(NovaMartCampaign.name)
        ).all()
        if status_rows:
            statement += (
                " Current catalog campaign statuses: "
                + "; ".join(f"{name}: {status}" for name, status in status_rows)
                + "."
            )
        limitations.append(
            "Historical campaign records provide current status, not a dated status-change log; "
            "they cannot prove whether a campaign was paused on a specific past day."
        )
    extra_metrics: list[MetricObservation] = []
    requested_limit = _requested_product_limit(text)
    asks_low_rating = bool(
        re.search(
            r"\b(least|lowest|worst|low(?:est)?)\b.{0,35}\b(rated|rating|ratings)\b|"
            r"\b(rated|rating|ratings)\b.{0,35}\b(least|lowest|worst)\b",
            text,
        )
    )
    if domain is InvestigationDomain.SUPPORT and asks_low_rating:
        customer = data["customer_experience"]
        assert isinstance(customer, dict)
        rows = customer["review_counts_by_product"]
        assert isinstance(rows, list)
        rated = [row for row in rows if row["average_rating"] is not None]
        rated.sort(key=lambda row: (float(row["average_rating"]), str(row["product"])))
        selected = rated[:requested_limit] if requested_limit else rated[:5]
        statement = (
            f"The {len(selected)} lowest-rated product(s) in the selected period: "
            + "; ".join(
                f"{row['product']} ({row['average_rating']}/5, {row['review_count']} reviews)"
                for row in selected
            )
            + "."
            if selected
            else "No product ratings were recorded in the selected period."
        )
        for rank, row in enumerate(selected, start=1):
            extra_metrics.append(
                MetricObservation(
                    metric_name="product_average_rating",
                    value=str(row["average_rating"]),
                    unit="rating_out_of_5",
                    period_start=request.start_date,
                    period_end_exclusive=request.end_date_exclusive,
                    dimensions={
                        "product_id": str(row["product_id"]),
                        "product": str(row["product"]),
                        "review_count": str(row["review_count"]),
                        "rank": str(rank),
                    },
                    metric_version="novamart-kpis-v1",
                )
            )
        limitations.append(
            "Product ratings are averages of reviews recorded in the selected period."
        )
    if domain is InvestigationDomain.SUPPORT and re.search(
        r"\b(least|fewest|less|lowest number of|minimum)\b.*\breview(?:s|ed)?\b|"
        r"\breview(?:s|ed)?\b.*\b(least|fewest|less)\b",
        text,
    ):
        customer = data["customer_experience"]
        assert isinstance(customer, dict)
        review_counts = customer["review_counts_by_product"]
        assert isinstance(review_counts, list)
        minimum_review_count = int(review_counts[0]["review_count"]) if review_counts else 0
        all_least_reviewed = [
            row for row in review_counts if int(row["review_count"]) == minimum_review_count
        ]
        least_reviewed = (
            all_least_reviewed[:requested_limit] if requested_limit else all_least_reviewed
        )
        statement = (
            f"{len(least_reviewed)} product(s) with the fewest reviews "
            f"({minimum_review_count}) in the selected period: "
            + "; ".join(
                f"{row['product']} ({row['review_count']} reviews)" for row in least_reviewed
            )
            + "."
            if least_reviewed
            else "No products had reviews in the selected period."
        )
        for rank, row in enumerate(least_reviewed, start=1):
            extra_metrics.append(
                MetricObservation(
                    metric_name="product_review_count",
                    value=str(row["review_count"]),
                    unit="reviews",
                    period_start=request.start_date,
                    period_end_exclusive=request.end_date_exclusive,
                    dimensions={
                        "product_id": str(row["product_id"]),
                        "product": str(row["product"]),
                        "rank": str(rank),
                    },
                    metric_version="novamart-kpis-v1",
                )
            )
        limitations.append(
            "Review counts are scoped to the selected period; zero means no review record was "
            "found for that product in this dataset and period."
        )
    if (
        domain is InvestigationDomain.SUPPORT
        and re.search(r"\b(complaints?|tickets?)\b", text)
        and re.search(r"\b(increas\w*|higher|more|compare)\b", text)
    ):
        target_day = request.end_date_exclusive - timedelta(days=1)
        prior_start = target_day - timedelta(days=7)
        if prior_start < PERIOD_START or target_day >= PERIOD_END_EXCLUSIVE:
            return [
                _unavailable_finding(
                    domain,
                    request,
                    "Complaint change cannot be compared because a full prior-week baseline "
                    "is unavailable.",
                    "The comparison requires the target date and seven preceding days within "
                    "source coverage.",
                )
            ]
        prior_support = get_novamart_analytics(session, prior_start, target_day)[
            "customer_experience"
        ]
        target_support = get_novamart_analytics(
            session, target_day, target_day + timedelta(days=1)
        )["customer_experience"]
        assert isinstance(prior_support, dict) and isinstance(target_support, dict)
        prior_tickets = int(prior_support["tickets"])
        target_tickets = int(target_support["tickets"])
        prior_daily_average = Decimal(prior_tickets) / Decimal(7)
        statement = (
            f"There were {target_tickets} support tickets on {target_day}, versus an average "
            f"of {prior_daily_average:.2f} per day across the preceding seven days "
            f"({prior_start} to {target_day})."
        )
        extra_metrics.extend(
            [
                MetricObservation(
                    metric_name="target_day_support_tickets",
                    value=str(target_tickets),
                    unit="tickets",
                    period_start=target_day,
                    period_end_exclusive=target_day + timedelta(days=1),
                ),
                MetricObservation(
                    metric_name="prior_week_average_daily_support_tickets",
                    value=f"{prior_daily_average:.2f}",
                    unit="tickets_per_day",
                    period_start=prior_start,
                    period_end_exclusive=target_day,
                ),
            ]
        )
    if domain is InvestigationDomain.MARKETING and re.search(
        r"\b(compare|compared|drop|decrease|decline)\b.*\blast week\b", text
    ):
        period_days = (request.end_date_exclusive - request.start_date).days
        if period_days >= 14:
            recent_start = request.end_date_exclusive - timedelta(days=7)
            prior_start = recent_start - timedelta(days=7)
            prior_data = get_novamart_analytics(session, prior_start, recent_start)
            recent_data = get_novamart_analytics(session, recent_start, request.end_date_exclusive)
            prior_marketing = prior_data.get("marketing", {})
            recent_marketing = recent_data.get("marketing", {})
            if isinstance(prior_marketing, dict) and isinstance(recent_marketing, dict):
                prior_spend = Decimal(str(prior_marketing["spend"]))
                recent_spend = Decimal(str(recent_marketing["spend"]))
                prior_revenue = Decimal(str(prior_marketing["attributed_revenue"]))
                recent_revenue = Decimal(str(recent_marketing["attributed_revenue"]))
                prior_roas = prior_revenue / prior_spend if prior_spend else None
                recent_roas = recent_revenue / recent_spend if recent_spend else None
                roas_display = (
                    f"ROAS changed from {prior_roas:.2f}x to {recent_roas:.2f}x"
                    if prior_roas is not None and recent_roas is not None
                    else "ROAS could not be compared because one week had zero spend"
                )
                statement = (
                    f"Campaign performance for the previous week ({prior_start} to "
                    f"{recent_start}) versus the most recent week ({recent_start} to "
                    f"{request.end_date_exclusive}): attributed revenue changed from "
                    f"{data['currency']} {prior_revenue} to {data['currency']} {recent_revenue}; "
                    f"spend changed from {data['currency']} {prior_spend} to "
                    f"{data['currency']} {recent_spend}; {roas_display}. "
                    "Attributed revenue does not prove campaign causation."
                )
                limitations.append(
                    "The comparison uses two adjacent seven-day periods; it does not adjust for "
                    "seasonality."
                )
                for window, spend, revenue, roas in (
                    ("previous_week", prior_spend, prior_revenue, prior_roas),
                    ("most_recent_week", recent_spend, recent_revenue, recent_roas),
                ):
                    metric_start = prior_start if window == "previous_week" else recent_start
                    metric_end = (
                        recent_start if window == "previous_week" else request.end_date_exclusive
                    )
                    extra_metrics.extend(
                        [
                            MetricObservation(
                                metric_name="weekly_campaign_spend",
                                value=str(spend),
                                unit="currency",
                                currency=str(data["currency"]),
                                period_start=metric_start,
                                period_end_exclusive=metric_end,
                                dimensions={"window": window},
                                metric_version="novamart-kpis-v1",
                            ),
                            MetricObservation(
                                metric_name="weekly_campaign_attributed_revenue",
                                value=str(revenue),
                                unit="currency",
                                currency=str(data["currency"]),
                                period_start=metric_start,
                                period_end_exclusive=metric_end,
                                dimensions={"window": window},
                                metric_version="novamart-kpis-v1",
                            ),
                        ]
                    )
                    if roas is not None:
                        extra_metrics.append(
                            MetricObservation(
                                metric_name="weekly_campaign_roas",
                                value=f"{roas:.4f}",
                                unit="ratio",
                                period_start=metric_start,
                                period_end_exclusive=metric_end,
                                dimensions={"window": window},
                                metric_version="novamart-kpis-v1",
                            )
                        )
    if domain is InvestigationDomain.MARKETING and re.search(r"\bchannels?\b", text):
        marketing = data["marketing"]
        assert isinstance(marketing, dict)
        campaigns = marketing["campaigns"]
        assert isinstance(campaigns, list)
        channels: dict[str, dict[str, object]] = {}
        for campaign in campaigns:
            channel = str(campaign["channel"] or "unknown")
            totals = channels.setdefault(
                channel,
                {
                    "spend": Decimal("0"),
                    "revenue": Decimal("0"),
                    "clicks": 0,
                    "conversions": 0,
                },
            )
            totals["spend"] = Decimal(str(totals["spend"])) + Decimal(str(campaign["spend"]))
            totals["revenue"] = Decimal(str(totals["revenue"])) + Decimal(
                str(campaign["attributed_revenue"])
            )
            totals["clicks"] = int(totals["clicks"]) + int(campaign["clicks"])
            totals["conversions"] = int(totals["conversions"]) + int(campaign["conversions"])
        channel_rows = sorted(
            channels.items(),
            key=lambda item: (
                Decimal(str(item[1]["revenue"])) / Decimal(str(item[1]["spend"]))
                if Decimal(str(item[1]["spend"]))
                else Decimal("Infinity"),
                item[0],
            ),
        )
        if channel_rows:
            channel_detail = "; ".join(
                (
                    f"{name}: {data['currency']} {values['revenue']} attributed revenue / "
                    f"{data['currency']} {values['spend']} spend "
                    f"(ROAS {Decimal(str(values['revenue'])) / Decimal(str(values['spend'])):.2f}x)"
                )
                if Decimal(str(values["spend"]))
                else f"{name}: no spend recorded"
                for name, values in channel_rows
            )
            statement = f"Campaign channel performance ranked by ROAS: {channel_detail}."
    if domain is InvestigationDomain.SUPPORT and re.search(
        r"\b(common issue|common problem|most common|ticket categor\w*)\b", text
    ):
        customer = data["customer_experience"]
        assert isinstance(customer, dict)
        categories = customer["tickets_by_category"]
        assert isinstance(categories, dict)
        category_detail = "; ".join(
            f"{name}: {count} ticket(s)"
            for name, count in sorted(categories.items(), key=lambda item: (-item[1], item[0]))
        )
        statement = (
            f"Support ticket categories in the selected period: {category_detail}."
            if category_detail
            else "No support ticket categories were recorded in the selected period."
        )
    if domain is InvestigationDomain.SALES:
        sales = data["sales"]
        assert isinstance(sales, dict)
        text = request.question.casefold()
        categories = sales["delivered_revenue_by_category"]
        products = sales["delivered_revenue_by_product"]
        monthly = sales["delivered_revenue_by_month"]
        yearly = sales["delivered_revenue_by_year"]
        refunds = sales["refunds_by_product"]
        assert all(
            isinstance(value, list) for value in (categories, products, monthly, yearly, refunds)
        )

        def add_rows(
            metric: str, rows: list[dict[str, object]], keys: tuple[str, ...], unit: str
        ) -> None:
            for rank, row in enumerate(rows, start=1):
                dimensions = {key: str(row[key]) for key in keys}
                dimensions["rank"] = str(rank)
                value_key = "refund_amount" if metric == "refund_amount" else "revenue"
                value = row.get(value_key, row.get("orders", ""))
                extra_metrics.append(
                    MetricObservation(
                        metric_name=metric,
                        value=str(value),
                        unit=unit,
                        currency=str(data["currency"]) if unit == "currency" else None,
                        period_start=request.start_date,
                        period_end_exclusive=request.end_date_exclusive,
                        dimensions=dimensions,
                        metric_version="novamart-kpis-v2",
                    )
                )

        if any(word in text for word in ("refund", "return")):
            refund_rate = (
                float(sales["successful_refunds"]) / float(sales["gross_revenue"]) * 100
                if float(sales["gross_revenue"])
                else 0
            )
            statement = (
                f"Successful refunds total {data['currency']} {sales['successful_refunds']} "
                f"against paid sales of {data['currency']} {sales['gross_revenue']} "
                f"({refund_rate:.2f}% by amount)."
            )
            if refunds:
                statement += (
                    " Product-attributed refunds on single-item orders: "
                    + "; ".join(
                        f"{row['product']} ({data['currency']} {row['refund_amount']}, "
                        f"{row['refund_count']} refunds)"
                        for row in refunds[:10]
                    )
                    + "."
                )
            limitations.append(str(sales["definitions"]["refunds_by_product"]))
            add_rows(
                "refund_amount",
                refunds,
                ("product", "product_id", "category", "refund_count"),
                "currency",
            )
        elif "categor" in text and not any(
            word in text
            for word in ("trend", "month", "monthly", "change", "compare", "highest month")
        ):
            statement = (
                "Delivered item sales by category: "
                + "; ".join(
                    f"{row['category']}: {data['currency']} {row['revenue']} "
                    f"({row['orders']} orders, {row['share_pct']}%)"
                    for row in categories
                )
                + "."
            )
            add_rows(
                "delivered_category_sales",
                categories,
                ("category", "orders", "share_pct"),
                "currency",
            )
        elif any(word in text for word in ("product", "item")) and any(
            word in text for word in ("top", "rank", "most", "highest", "best")
        ):
            product_ranking = (
                sorted(products, key=lambda row: (-int(row["quantity"]), str(row["product_id"])))
                if "quantity" in text or "units" in text
                else products
            )
            result_limit = _requested_product_limit(text) or 5
            statement = (
                (
                    "Top products by delivered quantity: "
                    if "quantity" in text or "units" in text
                    else "Top products by delivered item sales: "
                )
                + "; ".join(
                    f"{row['product']} [{row['product_id']}, {row['category']}]: "
                    f"{data['currency']} {row['revenue']} ({row['quantity']} units, "
                    f"{row['orders']} orders, {row['share_pct']}%)"
                    for row in product_ranking[:result_limit]
                )
                + "."
            )
            add_rows(
                "delivered_product_sales",
                product_ranking[:result_limit],
                ("product", "product_id", "category", "quantity", "orders", "share_pct"),
                "currency",
            )
        elif re.search(
            r"\b(yesterday|today|last week|this week|daily|day by day|each day)\b", text
        ):
            order_rows = sales["orders_by_business_date"]
            revenue_rows = sales["paid_revenue_by_business_date"]
            assert isinstance(order_rows, list) and isinstance(revenue_rows, list)
            orders_by_date = {
                date.fromisoformat(str(row["date"])): int(row["orders"]) for row in order_rows
            }
            revenue_by_date = {
                date.fromisoformat(str(row["date"])): Decimal(str(row["amount"]))
                for row in revenue_rows
            }
            first_day = request.start_date
            last_day = request.end_date_exclusive - timedelta(days=1)
            selected_days = []
            current_day = first_day
            while current_day <= last_day and len(selected_days) < 31:
                selected_days.append(current_day)
                current_day += timedelta(days=1)
            statement = (
                f"Daily paid sales and order counts from {first_day} through {last_day}: "
                + "; ".join(
                    f"{day}: {orders_by_date.get(day, 0)} orders, "
                    f"{data['currency']} {revenue_by_date.get(day, Decimal(0)):.2f} paid sales"
                    for day in selected_days
                )
                + "."
            )
            if any(word in text for word in ("compare", "anomal", "normal", "recover", "trend")):
                target_day = last_day
                baseline_days = [
                    day
                    for day in selected_days
                    if target_day - timedelta(days=7) <= day < target_day
                ]
                if baseline_days:
                    baseline_revenue = sum(
                        (revenue_by_date.get(day, Decimal(0)) for day in baseline_days),
                        Decimal(0),
                    ) / Decimal(len(baseline_days))
                    baseline_orders = sum(orders_by_date.get(day, 0) for day in baseline_days)
                    target_revenue = revenue_by_date.get(target_day, Decimal(0))
                    target_orders = orders_by_date.get(target_day, 0)
                    baseline_aov = (
                        baseline_revenue * Decimal(len(baseline_days)) / Decimal(baseline_orders)
                        if baseline_orders
                        else None
                    )
                    target_aov = target_revenue / Decimal(target_orders) if target_orders else None
                    if baseline_revenue:
                        change_pct = (target_revenue - baseline_revenue) / baseline_revenue * 100
                        statement += (
                            f" {target_day} paid sales were {change_pct:+.2f}% versus the "
                            f"average daily paid sales for the prior {len(baseline_days)} "
                            f"available comparison day(s); it had {target_orders} paid orders "
                            f"versus an average of {baseline_orders / len(baseline_days):.2f}."
                        )
                        if baseline_aov is not None and target_aov is not None:
                            statement += (
                                f" Average paid order value was {data['currency']} "
                                f"{target_aov:.2f} on {target_day} versus {data['currency']} "
                                f"{baseline_aov:.2f} across the baseline."
                            )
                        if "anomal" in text or "normal" in text:
                            limitations.append(
                                "The anomaly flag uses a short seven-day baseline and is a "
                                "screening heuristic, not a statistical forecast."
                            )
                            baseline_values = [
                                revenue_by_date.get(day, Decimal(0)) for day in baseline_days
                            ]
                            variance = sum(
                                ((value - baseline_revenue) ** 2 for value in baseline_values),
                                Decimal(0),
                            ) / Decimal(len(baseline_values))
                            standard_deviation = variance.sqrt()
                            lower_band = baseline_revenue - (Decimal(2) * standard_deviation)
                            upper_band = baseline_revenue + (Decimal(2) * standard_deviation)
                            flag = (
                                "outside"
                                if target_revenue < lower_band or target_revenue > upper_band
                                else "within"
                            )
                            statement += (
                                f" Under a simple two-standard-deviation check, this day is "
                                f"{flag} the prior-week band; treat this as a screening signal, "
                                "not a causal finding."
                            )
                    else:
                        statement += " The comparison baseline has zero paid sales."
                else:
                    statement += " There are not enough earlier days in this period for a baseline."
            for day in selected_days:
                extra_metrics.extend(
                    [
                        MetricObservation(
                            metric_name="daily_paid_orders",
                            value=str(orders_by_date.get(day, 0)),
                            unit="orders",
                            period_start=day,
                            period_end_exclusive=day + timedelta(days=1),
                            dimensions={"business_date": day.isoformat()},
                            metric_version="novamart-kpis-v1",
                        ),
                        MetricObservation(
                            metric_name="daily_paid_revenue",
                            value=str(revenue_by_date.get(day, Decimal(0))),
                            unit="currency",
                            currency=str(data["currency"]),
                            period_start=day,
                            period_end_exclusive=day + timedelta(days=1),
                            dimensions={"business_date": day.isoformat()},
                            metric_version="novamart-kpis-v1",
                        ),
                    ]
                )
        elif any(
            word in text
            for word in (
                "trend",
                "month",
                "monthly",
                "change",
                "compare",
                "highest month",
                "year",
                "yearly",
                "annual",
            )
        ):
            if any(term in text for term in ("year", "yearly", "annual")):
                statement = (
                    f"Delivered item sales by calendar year ({request.start_date} to "
                    f"{request.end_date_exclusive}, end exclusive): "
                    + "; ".join(
                        f"{row['year']}: {data['currency']} {row['revenue']} "
                        f"({row['orders']} orders)"
                        for row in yearly
                    )
                    + ". Each value includes only dates inside the selected period."
                )
                add_rows("delivered_yearly_sales", yearly, ("year", "orders"), "currency")
                limitations.append(
                    "Calendar years at the start or end of the selected dates may be partial."
                )
            else:
                monthly_rows = []
                for row in monthly:
                    year, month_number = (int(part) for part in str(row["month"]).split("-"))
                    month_start = date(year, month_number, 1)
                    month_end = date(year + (month_number == 12), month_number % 12 + 1, 1)
                    fully_covered = (
                        request.start_date <= month_start
                        and request.end_date_exclusive >= month_end
                        and PERIOD_START <= month_start
                        and PERIOD_END_EXCLUSIVE >= month_end
                    )
                    monthly_rows.append({**row, "fully_covered": fully_covered})
                statement = (
                    "Delivered item sales by month ("
                    + request.start_date.isoformat()
                    + " to "
                    + request.end_date_exclusive.isoformat()
                    + ", end exclusive): "
                    + "; ".join(
                        f"{row['month']}: {data['currency']} {row['revenue']} "
                        f"({row['orders']} orders; "
                        f"{'full month' if row['fully_covered'] else 'partial month'})"
                        for row in monthly_rows
                    )
                    + "."
                )
                complete_months = [row for row in monthly_rows if row["fully_covered"]]
                if len(complete_months) == 2:
                    first, last = complete_months
                    first_year, first_month = (int(part) for part in str(first["month"]).split("-"))
                    next_month = (first_month % 12) + 1
                    next_year = first_year + (first_month == 12)
                    adjacent = (next_year, next_month) == tuple(
                        int(part) for part in str(last["month"]).split("-")
                    )
                    change = (
                        (float(last["revenue"]) - float(first["revenue"]))
                        / float(first["revenue"])
                        * 100
                        if float(first["revenue"]) and adjacent
                        else None
                    )
                    if change is not None:
                        statement += (
                            f" Between the fully covered months {first['month']} and "
                            f"{last['month']}, sales changed {change:+.2f}%."
                        )
                if "highest" in text or "most" in text:
                    if complete_months:
                        best_month = max(complete_months, key=lambda row: float(row["revenue"]))
                        statement += (
                            f" The highest delivered sales among fully covered months were in "
                            f"{best_month['month']} ({data['currency']} {best_month['revenue']})."
                        )
                    else:
                        statement += (
                            " No fully covered month is available for a fair monthly ranking."
                        )
                if "categor" in text:
                    statement += (
                        " Top categories for the same period: "
                        + "; ".join(
                            f"{row['category']} ({data['currency']} {row['revenue']}, "
                            f"{row['share_pct']}%)"
                            for row in categories[:5]
                        )
                        + "."
                    )
                    add_rows(
                        "delivered_category_sales",
                        categories,
                        ("category", "orders", "share_pct"),
                        "currency",
                    )
                add_rows(
                    "delivered_monthly_sales",
                    monthly_rows,
                    ("month", "orders", "fully_covered"),
                    "currency",
                )
                limitations.append(
                    "Monthly values include only order dates in the selected date range; partial "
                    "months are not directly comparable to full months."
                )
        elif any(
            word in text
            for word in ("total sales", "total revenue", "how much did we sell", "total amount")
        ):
            statement = (
                f"For {data['period_start']} through {data['period_end_exclusive']} "
                "(end exclusive), "
                f"paid sales before refunds were {data['currency']} {sales['gross_revenue']}; "
                f"paid sales after successful refunds were {data['currency']} "
                f"{sales['net_revenue']}; "
                f"delivered item sales were {data['currency']} {sales['delivered_item_sales']}. "
                "These are different sales definitions, not interchangeable totals."
            )
        elif any(word in text for word in ("summarize", "summary", "overview", "performing")):
            statement = (
                f"From {data['period_start']} through {data['period_end_exclusive']} "
                "(end exclusive), "
                f"NovaMart had {sales['total_orders']} orders, {sales['paid_orders']} paid orders, "
                f"and {sales['delivered_orders']} delivered orders. Paid sales were "
                f"{data['currency']} {sales['gross_revenue']} before refunds and "
                f"{data['currency']} {sales['net_revenue']} "
                f"after {data['currency']} {sales['successful_refunds']} in successful refunds; "
                f"delivered item sales were {data['currency']} {sales['delivered_item_sales']}."
            )
            if monthly:
                statement += (
                    " Monthly delivered item sales: "
                    + "; ".join(
                        f"{row['month']} {data['currency']} {row['revenue']}" for row in monthly
                    )
                    + "."
                )
                add_rows(
                    "delivered_monthly_sales",
                    monthly,
                    ("month", "orders"),
                    "currency",
                )
    evidence = EvidenceReference(
        evidence_id=(
            f"novamart:{domain.value.lower()}:{request.start_date}:{request.end_date_exclusive}"
        ),
        domain=domain,
        record_type=f"novamart_{domain.value.lower()}_aggregate",
        source_provenance=[
            SourceProvenance(
                dataset_version_id=str(store.dataset_version_id),
                ingestion_batch_id=store.ingestion_batch_id,
            )
        ],
        aggregate_query=f"get_novamart_analytics:{domain.value.lower()}:question-routed-v2",
        record_origin=["HISTORICAL"],
        source_dataset="novamart-synthetic-v1",
        source_version="novamart-v1",
        ingestion_batch_id=store.ingestion_batch_id,
        period_start=start_at,
        period_end_exclusive=end_at,
        currency=str(data["currency"]),
        metric_version="novamart-kpis-v1",
        limitations=limitations,
    )
    return [
        Finding(
            finding_id=f"novamart-{domain.value.lower()}-{request.start_date}",
            domain=domain,
            statement=statement,
            classification=FindingClassification.OBSERVED_FACT,
            evidence=[evidence],
            metrics=[
                *_observations(domain, data, request.start_date, request.end_date_exclusive),
                *extra_metrics,
            ],
            record_origins=["HISTORICAL"],
            confidence=0.98,
            confidence_explanation=(
                "Calculated by deterministic database queries over checksum-verified "
                "NovaMart source rows. This supports the measurement, not a causal explanation."
            ),
            limitations=limitations,
        )
    ]
