"""Read-only, bounded business tools used by specialist graph nodes."""

from datetime import date
from decimal import Decimal

from sqlalchemy import case, func, select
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
from app.analytics.commerce import (
    ProductCategorySummary,
    SalesTrendBucket,
    get_product_category_summary,
    get_sales_summary,
    get_sales_trend,
)
from app.analytics.provenance import DataMode, provenance_clause
from app.core.time import business_date_utc_bounds, source_local_date_bounds
from app.database.models import User
from app.database.models.commerce import DatasetSource, Order, OrderItem, Product, Review
from app.database.models.novamart import NovaMartProduct
from app.database.models.simulation import SimulationEvent, SimulationRun, SimulationScenario

MAX_SIMULATION_EVIDENCE_ROWS = 10_000


def _next_month(month: date) -> date:
    return date(month.year + (month.month == 12), 1 if month.month == 12 else month.month + 1, 1)


def _month_is_fully_covered(month: date, start: date, end_exclusive: date) -> bool:
    return start <= month and end_exclusive >= _next_month(month)


def _trend_metrics(
    buckets: list[SalesTrendBucket],
    source_id: str,
    currency: str,
    metric_version: str,
    requested_start: date,
    requested_end_exclusive: date,
) -> list[MetricObservation]:
    metrics: list[MetricObservation] = []
    for bucket in buckets:
        period_start = max(bucket.month, requested_start)
        period_end = min(_next_month(bucket.month), requested_end_exclusive)
        metrics.extend(
            [
                MetricObservation(
                    metric_name="delivered_item_gmv",
                    value=str(bucket.delivered_item_gmv),
                    unit="currency",
                    currency=currency,
                    period_start=period_start,
                    period_end_exclusive=period_end,
                    dimensions={"source_id": source_id},
                    metric_version=metric_version,
                ),
                MetricObservation(
                    metric_name="delivered_orders",
                    value=str(bucket.delivered_orders),
                    unit="orders",
                    period_start=period_start,
                    period_end_exclusive=period_end,
                    dimensions={"source_id": source_id},
                    metric_version=metric_version,
                ),
            ]
        )
    return metrics


def _category_metrics(
    categories: list[ProductCategorySummary],
    source_id: str,
    currency: str,
    metric_version: str,
    period_start: date,
    period_end_exclusive: date,
) -> list[MetricObservation]:
    total_gmv = sum((category.delivered_item_gmv for category in categories), Decimal("0"))
    metrics: list[MetricObservation] = []
    for rank, category in enumerate(categories[:10], start=1):
        share = category.delivered_item_gmv / total_gmv * Decimal("100") if total_gmv else None
        dimensions = {"source_id": source_id, "category": category.category, "rank": str(rank)}
        metrics.extend(
            [
                MetricObservation(
                    metric_name="delivered_item_gmv",
                    value=str(category.delivered_item_gmv),
                    unit="currency",
                    currency=currency,
                    period_start=period_start,
                    period_end_exclusive=period_end_exclusive,
                    dimensions=dimensions,
                    metric_version=metric_version,
                ),
                MetricObservation(
                    metric_name="share_of_delivered_item_gmv_pct",
                    value=f"{share:.2f}" if share is not None else "undefined",
                    unit="percent",
                    period_start=period_start,
                    period_end_exclusive=period_end_exclusive,
                    dimensions=dimensions,
                    metric_version=metric_version,
                ),
                MetricObservation(
                    metric_name="delivered_orders",
                    value=str(category.delivered_orders),
                    unit="orders",
                    period_start=period_start,
                    period_end_exclusive=period_end_exclusive,
                    dimensions=dimensions,
                    metric_version=metric_version,
                ),
            ]
        )
    return metrics


def validate_run_access(session: Session, actor: User, request: InvestigationRequest) -> None:
    if request.data_mode is DataMode.HISTORICAL:
        if request.simulation_run_id is not None:
            raise ValueError("Historical investigations cannot select a simulation run.")
        return
    if request.simulation_run_id is None:
        raise ValueError("Simulated and combined investigations require a simulation run.")
    run = session.get(SimulationRun, request.simulation_run_id)
    shared_novamart = False
    if run is not None and actor.role == "OPS_MANAGER":
        scenario = session.get(SimulationScenario, run.scenario_id)
        shared_novamart = (
            scenario is not None and scenario.scenario_key == "novamart-imported-operations-v1"
        )
    if run is None or (
        actor.role != "ADMIN" and run.created_by != actor.id and not shared_novamart
    ):
        raise LookupError("The requested simulation run was not found.")


def _unknown(
    domain: InvestigationDomain,
    finding_id: str,
    statement: str,
    limitation: str,
) -> Finding:
    return Finding(
        finding_id=finding_id,
        domain=domain,
        statement=statement,
        classification=FindingClassification.UNKNOWN,
        confidence=0,
        confidence_explanation="No matching source evidence was available.",
        limitations=[limitation],
    )


def _event_rows(
    session: Session,
    request: InvestigationRequest,
    event_types: tuple[str, ...],
) -> tuple[list[SimulationEvent], bool]:
    if request.simulation_run_id is None:
        return [], False
    assert request.start_date is not None and request.end_date_exclusive is not None
    start_at, end_at = business_date_utc_bounds(request.start_date, request.end_date_exclusive)
    rows = list(
        session.scalars(
            select(SimulationEvent)
            .where(
                SimulationEvent.simulation_run_id == request.simulation_run_id,
                SimulationEvent.record_origin == "SIMULATED",
                SimulationEvent.event_type.in_(event_types),
                SimulationEvent.occurred_at >= start_at,
                SimulationEvent.occurred_at < end_at,
            )
            .order_by(SimulationEvent.occurred_at, SimulationEvent.event_key)
            .limit(MAX_SIMULATION_EVIDENCE_ROWS + 1)
        )
    )
    truncated = len(rows) > MAX_SIMULATION_EVIDENCE_ROWS
    return rows[:MAX_SIMULATION_EVIDENCE_ROWS], truncated


def _simulation_run_currency(session: Session, run_id) -> str | None:
    if run_id is None:
        return None
    run = session.get(SimulationRun, run_id)
    scenario = session.get(SimulationScenario, run.scenario_id) if run is not None else None
    currency = scenario.configuration.get("currency") if scenario is not None else None
    if isinstance(currency, str) and len(currency) == 3 and currency.isupper():
        return currency
    return None


def _event_evidence(
    domain: InvestigationDomain,
    request: InvestigationRequest,
    events: list[SimulationEvent],
    record_type: str,
    query_name: str,
    *,
    currency: str | None = None,
    limitations: list[str] | None = None,
) -> EvidenceReference:
    assert request.start_date is not None and request.end_date_exclusive is not None
    start_at, end_at = business_date_utc_bounds(request.start_date, request.end_date_exclusive)
    return EvidenceReference(
        evidence_id=f"{domain.value.lower()}:{request.simulation_run_id}:{record_type}",
        domain=domain,
        record_type=record_type,
        record_ids=[str(event.id) for event in events[:200]],
        aggregate_query=query_name,
        record_origin=["SIMULATED"],
        simulation_run_id=request.simulation_run_id,
        period_start=start_at,
        period_end_exclusive=end_at,
        currency=currency,
        unit=currency,
        limitations=limitations or [],
    )


def sales_findings(
    session: Session,
    request: InvestigationRequest,
) -> list[Finding]:
    assert request.start_date is not None and request.end_date_exclusive is not None
    question = request.question.casefold()
    asks_for_annual = any(term in question for term in ("year", "yearly", "annual"))
    asks_for_monthly = any(
        term in question
        for term in (
            "month",
            "monthly",
            "trend",
            "over time",
            "change",
            "compare",
            "drop",
            "declin",
        )
    )
    asks_for_month_extremes = (
        asks_for_monthly
        and any(
            term in question for term in ("highest", "lowest", "maximum", "minimum", "max", "min")
        )
        and any(term in question for term in ("month", "monthly", "per month", "each month"))
    )
    asks_for_categories = any(
        term in question for term in ("category", "categories", "product", "products")
    )
    period_start, period_end = source_local_date_bounds(
        request.start_date, request.end_date_exclusive
    )
    summaries = get_sales_summary(
        session,
        period_start,
        period_end,
        data_mode=request.data_mode,
        simulation_run_id=request.simulation_run_id,
    )
    if not summaries:
        return [
            _unknown(
                InvestigationDomain.SALES,
                "sales-no-coverage",
                "No canonical commerce orders were found in the selected period and data mode.",
                "The selected NovaMart simulation run has no order records in this date range.",
            )
        ]

    trend_buckets = get_sales_trend(
        session,
        period_start,
        period_end,
        data_mode=request.data_mode,
        simulation_run_id=request.simulation_run_id,
    )
    category_summaries = (
        get_product_category_summary(
            session,
            period_start,
            period_end,
            data_mode=request.data_mode,
            simulation_run_id=request.simulation_run_id,
        )
        if asks_for_categories
        else []
    )
    findings: list[Finding] = []
    for item in summaries:
        order_provenance = session.execute(
            select(Order.record_origin, Order.dataset_version_id, Order.ingestion_batch_id)
            .where(
                Order.dataset_source_id == item.source_id,
                Order.purchase_at >= period_start,
                Order.purchase_at < period_end,
                provenance_clause(Order, request.data_mode, request.simulation_run_id),
            )
            .distinct()
        ).all()
        item_provenance = session.execute(
            select(OrderItem.dataset_version_id, OrderItem.ingestion_batch_id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(
                Order.dataset_source_id == item.source_id,
                Order.purchase_at >= period_start,
                Order.purchase_at < period_end,
                Order.status == "delivered",
                OrderItem.currency == item.currency,
                provenance_clause(Order, request.data_mode, request.simulation_run_id),
                provenance_clause(OrderItem, request.data_mode, request.simulation_run_id),
            )
            .distinct()
        ).all()
        actual_origins = list(dict.fromkeys(row[0] for row in order_provenance))
        source_provenance = [
            *[
                SourceProvenance(dataset_version_id=str(version_id), ingestion_batch_id=batch_id)
                for _, version_id, batch_id in order_provenance
            ],
            *[
                SourceProvenance(dataset_version_id=str(version_id), ingestion_batch_id=batch_id)
                for version_id, batch_id in item_provenance
            ],
        ]
        evidence = EvidenceReference(
            evidence_id=f"sales:{item.source_id}:{item.currency}:{request.start_date}",
            domain=InvestigationDomain.SALES,
            record_type="commerce_sales_aggregate",
            aggregate_query=(
                "get_sales_summary; delivered item GMV, all order statuses, same-source currency"
            ),
            record_origin=actual_origins,
            source_dataset=item.source_id,
            source_provenance=source_provenance,
            simulation_run_id=request.simulation_run_id,
            period_start=period_start,
            period_end_exclusive=period_end,
            currency=item.currency,
            metric_version=item.metric_version,
            limitations=(
                ["The source does not declare a timezone; dates use source-local values."]
                if item.source_timezone == "UNSPECIFIED"
                else []
            ),
        )
        finding_id = f"sales-summary-{item.source_id}-{item.currency}".lower()
        findings.append(
            Finding(
                finding_id=finding_id,
                domain=InvestigationDomain.SALES,
                statement=(
                    f"{item.source_id} recorded {item.total_orders} orders, "
                    f"{item.eligible_orders} delivered orders, and {item.currency} "
                    f"{item.delivered_item_gmv} delivered item GMV in the selected period."
                ),
                classification=FindingClassification.OBSERVED_FACT,
                evidence=[evidence],
                record_origins=evidence.record_origin,
                confidence=1,
                confidence_explanation=(
                    "Values come from the deterministic canonical commerce KPI service."
                ),
                limitations=evidence.limitations,
            )
        )
        source_trend = [
            bucket
            for bucket in trend_buckets
            if bucket.source_id == item.source_id and bucket.currency == item.currency
        ]
        trend_limitations = list(
            dict.fromkeys(
                [
                    *evidence.limitations,
                    "Only months with delivered item rows are listed; absent months are not "
                    "assumed to be zero.",
                ]
            )
        )
        trend_evidence = evidence.model_copy(
            update={
                "evidence_id": f"sales-trend:{item.source_id}:{item.currency}:{request.start_date}",
                "record_type": "monthly_delivered_sales_trend",
                "aggregate_query": (
                    "Group delivered item price and distinct delivered orders by source-local "
                    "month."
                ),
                "limitations": trend_limitations,
            }
        )
        complete_months = [
            bucket
            for bucket in source_trend
            if _month_is_fully_covered(bucket.month, request.start_date, request.end_date_exclusive)
        ]
        if asks_for_month_extremes and complete_months:
            lowest_value = min(bucket.delivered_item_gmv for bucket in complete_months)
            highest_value = max(bucket.delivered_item_gmv for bucket in complete_months)
            lowest_months = [
                bucket for bucket in complete_months if bucket.delivered_item_gmv == lowest_value
            ]
            highest_months = [
                bucket for bucket in complete_months if bucket.delivered_item_gmv == highest_value
            ]
            lowest_text = ", ".join(f"{bucket.month:%Y-%m}" for bucket in lowest_months)
            highest_text = ", ".join(f"{bucket.month:%Y-%m}" for bucket in highest_months)
            trend_statement = (
                f"Among {len(complete_months)} fully covered calendar months, the lowest "
                f"delivered item GMV was {item.currency} {lowest_value} in {lowest_text}; "
                f"the highest was {item.currency} {highest_value} in {highest_text}. "
                "Monthly values are listed in the metrics."
            )
        elif asks_for_month_extremes:
            trend_statement = (
                "No fully covered calendar months with delivered item GMV were available "
                "to compare for monthly highs and lows."
            )
        elif not source_trend:
            trend_statement = (
                "No delivered order-item rows were available to calculate a monthly sales trend."
            )
        elif len(complete_months) >= 2:
            first, last = complete_months[0], complete_months[-1]
            if first.delivered_item_gmv:
                pct_change = (
                    (last.delivered_item_gmv - first.delivered_item_gmv)
                    / first.delivered_item_gmv
                    * Decimal("100")
                )
                trend_statement = (
                    f"Across fully covered calendar months, delivered item GMV moved from "
                    f"{item.currency} {first.delivered_item_gmv} in {first.month:%Y-%m} to "
                    f"{item.currency} {last.delivered_item_gmv} in {last.month:%Y-%m} "
                    f"({pct_change:+.2f}%). Monthly GMV and delivered-order counts are "
                    "listed in the metrics."
                )
            else:
                trend_statement = (
                    f"Monthly delivered-sales trend covers {len(source_trend)} calendar-month "
                    f"buckets. The earliest fully covered month ({first.month:%Y-%m}) has zero "
                    "GMV, so a percentage change from that baseline is undefined; monthly "
                    "values are listed in the metrics."
                )
        else:
            trend_statement = (
                f"Monthly delivered-sales trend covers {len(source_trend)} calendar-month "
                "buckets, but fewer than two fully covered months are available for a "
                "like-for-like comparison. Monthly values are listed in the metrics."
            )
        findings.append(
            Finding(
                finding_id=f"sales-trend-{item.source_id}-{item.currency}".lower(),
                domain=InvestigationDomain.SALES,
                statement=trend_statement,
                classification=(
                    FindingClassification.OBSERVED_FACT
                    if source_trend
                    else FindingClassification.UNKNOWN
                ),
                evidence=[trend_evidence] if source_trend else [],
                metrics=_trend_metrics(
                    source_trend,
                    item.source_id,
                    item.currency,
                    item.metric_version,
                    request.start_date,
                    request.end_date_exclusive,
                ),
                record_origins=evidence.record_origin if source_trend else [],
                confidence=1 if source_trend else 0,
                confidence_explanation=(
                    "Monthly aggregates use deterministic delivered-item and order queries."
                    if source_trend
                    else "No delivered item rows were available for monthly grouping."
                ),
                limitations=trend_limitations,
            )
        )

        if any(
            phrase in request.question.casefold()
            for phrase in ("year", "yearly", "annual", "annually")
        ):
            yearly_gmv: dict[int, Decimal] = {}
            for bucket in source_trend:
                yearly_gmv[bucket.month.year] = (
                    yearly_gmv.get(bucket.month.year, Decimal("0")) + bucket.delivered_item_gmv
                )

            annual_evidence = evidence.model_copy(
                update={
                    "evidence_id": (
                        f"sales-annual:{item.source_id}:{item.currency}:{request.start_date}"
                    ),
                    "record_type": "annual_delivered_item_gmv",
                    "aggregate_query": (
                        "Sum delivered item prices by source-local calendar year; freight excluded."
                    ),
                    "limitations": [
                        *trend_limitations,
                        "The first or last calendar year may cover only part of that year.",
                        "Years and months without delivered item rows are omitted, not "
                        "treated as zero.",
                    ],
                }
            )
            annual_lines: list[str] = []
            annual_metrics: list[MetricObservation] = []
            for year, amount in sorted(yearly_gmv.items()):
                year_start = date(year, 1, 1)
                year_end = date(year + 1, 1, 1)
                covered_start = max(year_start, request.start_date)
                covered_end = min(year_end, request.end_date_exclusive)
                partial = covered_start != year_start or covered_end != year_end
                coverage = "PARTIAL_SELECTED_PERIOD" if partial else "FULL_CALENDAR_YEAR"
                annual_lines.append(
                    f"{year}{' (partial selected period)' if partial else ''}: "
                    f"{item.currency} {amount}"
                )
                annual_metrics.append(
                    MetricObservation(
                        metric_name="annual_delivered_item_gmv",
                        value=str(amount),
                        unit="currency",
                        currency=item.currency,
                        period_start=covered_start,
                        period_end_exclusive=covered_end,
                        dimensions={
                            "source_id": item.source_id,
                            "calendar_year": str(year),
                            "coverage": coverage,
                        },
                        metric_version=item.metric_version,
                    )
                )
            if annual_lines:
                findings.append(
                    Finding(
                        finding_id=f"sales-annual-{item.source_id}-{item.currency}".lower(),
                        domain=InvestigationDomain.SALES,
                        statement=(
                            "Delivered item GMV by source-local calendar year "
                            "(item prices, freight excluded): " + "; ".join(annual_lines) + "."
                        ),
                        classification=FindingClassification.OBSERVED_FACT,
                        evidence=[annual_evidence],
                        metrics=annual_metrics,
                        record_origins=annual_evidence.record_origin,
                        confidence=1,
                        confidence_explanation=(
                            "Annual totals are deterministic sums of delivered item GMV "
                            "monthly aggregates from the canonical commerce KPI service."
                        ),
                        limitations=annual_evidence.limitations,
                    )
                )

        if not asks_for_monthly or asks_for_annual:
            findings = [
                finding for finding in findings if not finding.finding_id.startswith("sales-trend-")
            ]

        source_categories = [
            category
            for category in category_summaries
            if category.source_id == item.source_id and category.currency == item.currency
        ]
        if not asks_for_categories:
            continue

        category_evidence = evidence.model_copy(
            update={
                "evidence_id": (
                    f"sales-categories:{item.source_id}:{item.currency}:{request.start_date}"
                ),
                "record_type": "delivered_item_gmv_by_product_category",
                "aggregate_query": (
                    "Group delivered order-item price by linked product category; freight excluded."
                ),
            }
        )
        product_provenance = session.execute(
            select(Product.dataset_version_id, Product.ingestion_batch_id)
            .join(OrderItem, OrderItem.product_id == Product.id)
            .join(Order, Order.id == OrderItem.order_id)
            .join(DatasetSource, DatasetSource.source_id == Order.dataset_source_id)
            .where(
                Order.dataset_source_id == item.source_id,
                OrderItem.currency == item.currency,
                Order.purchase_at >= period_start,
                Order.purchase_at < period_end,
                Order.status == "delivered",
                OrderItem.currency == DatasetSource.currency,
                provenance_clause(Order, request.data_mode, request.simulation_run_id),
                provenance_clause(OrderItem, request.data_mode, request.simulation_run_id),
                provenance_clause(Product, request.data_mode, request.simulation_run_id),
            )
            .distinct()
        ).all()
        category_evidence = category_evidence.model_copy(
            update={
                "source_provenance": [
                    *category_evidence.source_provenance,
                    *[
                        SourceProvenance(
                            dataset_version_id=str(version_id), ingestion_batch_id=batch_id
                        )
                        for version_id, batch_id in product_provenance
                    ],
                ]
            }
        )
        if source_categories:
            top_categories = source_categories[:5]
            category_total = sum(
                (row.delivered_item_gmv for row in source_categories), Decimal("0")
            )
            category_summary = "; ".join(
                f"{category.category}: {item.currency} {category.delivered_item_gmv} "
                f"({(category.delivered_item_gmv / category_total * Decimal('100')):.2f}%)"
                if category_total
                else f"{category.category}: {item.currency} {category.delivered_item_gmv} "
                "(share undefined; zero category GMV)"
                for category in top_categories
            )
            category_statement = (
                "Top product categories by delivered item GMV (item prices, freight excluded): "
                f"{category_summary}. Up to 10 ranked categories and their order counts are "
                "listed in the metrics."
            )
            category_classification = FindingClassification.OBSERVED_FACT
            category_metrics = _category_metrics(
                source_categories,
                item.source_id,
                item.currency,
                item.metric_version,
                request.start_date,
                request.end_date_exclusive,
            )
            category_origins = evidence.record_origin
            category_confidence = 1
            category_confidence_explanation = (
                "Category revenue is the deterministic sum of delivered order-item prices."
            )
            category_evidence_list = [category_evidence]
        else:
            category_statement = (
                "No linked product-category rows were available for delivered order items "
                "in this source and period."
            )
            category_classification = FindingClassification.UNKNOWN
            category_metrics = []
            category_origins = []
            category_confidence = 0
            category_confidence_explanation = (
                "The source category mapping was missing for the selected period."
            )
            category_evidence_list = []
        findings.append(
            Finding(
                finding_id=f"sales-categories-{item.source_id}-{item.currency}".lower(),
                domain=InvestigationDomain.SALES,
                statement=category_statement,
                classification=category_classification,
                evidence=category_evidence_list,
                metrics=category_metrics,
                record_origins=category_origins,
                confidence=category_confidence,
                confidence_explanation=category_confidence_explanation,
                limitations=evidence.limitations,
            )
        )
    return findings


def inventory_findings(
    session: Session,
    request: InvestigationRequest,
) -> list[Finding]:
    if request.data_mode is DataMode.HISTORICAL:
        return [
            _unknown(
                InvestigationDomain.INVENTORY,
                "inventory-no-historical-coverage",
                "No supported historical inventory source is loaded.",
                "The selected dataset is synthetic and contains no historical inventory source.",
            )
        ]
    if any(
        token in request.question.casefold()
        for token in ("viewed", "product view", "browse", "not purchased", "conversion")
    ):
        events, truncated = _event_rows(session, request, ("product.funnel",))
        if not events:
            return [
                _unknown(
                    InvestigationDomain.INVENTORY,
                    "inventory-no-view-conversion-source",
                    "No simulated product funnel events were found for this run and period.",
                    "Only runs produced by the product-funnel generator can answer this "
                    "question, and its views are modeled rather than observed.",
                )
            ]
        grouped: dict[str, dict[str, int]] = {}
        product_ids: dict[str, str] = {}
        for event in events:
            item = grouped.setdefault(
                event.entity_key,
                {
                    "views": 0,
                    "stock_blocked_purchase_intents": 0,
                    "fulfilled_purchase_intents": 0,
                },
            )
            for key in item:
                item[key] += int(event.payload.get(key, 0))
            if event.payload.get("source_product_id"):
                product_ids[event.entity_key] = str(event.payload["source_product_id"])
        names_by_id = (
            {
                str(product_id): name
                for product_id, name in session.execute(
                    select(NovaMartProduct.id, NovaMartProduct.name).where(
                        NovaMartProduct.id.in_(set(product_ids.values()))
                    )
                ).all()
            }
            if product_ids
            else {}
        )
        ranked = sorted(
            grouped.items(),
            key=lambda pair: (-pair[1]["stock_blocked_purchase_intents"], pair[0]),
        )
        limits = [
            "Views and stock-blocked purchase intents are synthetic model outputs, not observed "
            "customer sessions or verified lost sales."
        ]
        if truncated:
            limits.append("Event inspection was capped at 10,000 rows.")
        evidence = _event_evidence(
            InvestigationDomain.INVENTORY,
            request,
            events,
            "simulated_product_funnel",
            "Sum generated product views and stock-blocked purchase intents for this run and "
            "period.",
            limitations=limits,
        )
        detail_rows = []
        for key, values in ranked[:5]:
            display_name = names_by_id.get(product_ids.get(key, ""), key)
            detail_rows.append(
                f"{display_name}: {values['views']} modeled views, "
                f"{values['stock_blocked_purchase_intents']} stock-blocked purchase intents"
            )
        details = "; ".join(detail_rows)
        observations = [
            MetricObservation(
                metric_name="stock_blocked_purchase_intents",
                value=str(values["stock_blocked_purchase_intents"]),
                unit="simulated_units",
                period_start=request.start_date,
                period_end_exclusive=request.end_date_exclusive,
                dimensions={"product_key": key},
                metric_version="simulation-funnel-v1",
            )
            for key, values in ranked[:5]
        ]
        return [
            Finding(
                finding_id="inventory-simulated-product-funnel",
                domain=InvestigationDomain.INVENTORY,
                statement=(
                    "Generated product funnel results, ranked by modeled stock-blocked demand: "
                    f"{details}."
                ),
                classification=FindingClassification.OBSERVED_FACT,
                evidence=[evidence],
                metrics=observations,
                record_origins=["SIMULATED"],
                confidence=1,
                confidence_explanation=(
                    "Values are aggregated from the selected synthetic run, not actual customer "
                    "analytics."
                ),
                limitations=limits,
            )
        ]
    events, truncated = _event_rows(session, request, ("inventory.snapshot", "inventory.movement"))
    if not events:
        return [
            _unknown(
                InvestigationDomain.INVENTORY,
                "inventory-no-run-events",
                "No simulated inventory events were found for this run and period.",
                "Only the selected simulation run and period were queried.",
            )
        ]
    snapshots = [event for event in events if event.event_type == "inventory.snapshot"]
    stockouts = [event for event in snapshots if bool(event.payload.get("is_stockout"))]
    lost_units = sum(int(event.payload.get("lost_units", 0)) for event in snapshots)
    limits = ["Event inspection was capped at 10,000 rows."] if truncated else []
    limits.append(
        "Unfulfilled units are generated model demand, not observed customer demand or verified "
        "lost sales."
    )
    evidence = _event_evidence(
        InvestigationDomain.INVENTORY,
        request,
        events,
        "inventory_snapshot_and_movement",
        "Count run-scoped inventory snapshots and sum generator-modeled lost_units within the "
        "selected run and dates.",
        limitations=limits,
    )
    return [
        Finding(
            finding_id="inventory-simulated-availability",
            domain=InvestigationDomain.INVENTORY,
            statement=(
                f"The selected run contains {len(snapshots)} inventory snapshots, "
                f"{len(stockouts)} zero-on-hand product/warehouse snapshots, and "
                f"{lost_units} simulated unfulfilled-demand units in the selected period."
            ),
            classification=FindingClassification.OBSERVED_FACT,
            evidence=[evidence],
            record_origins=["SIMULATED"],
            confidence=1,
            confidence_explanation=(
                "Counts are calculated from the selected simulation run's generated events."
            ),
            limitations=limits,
        )
    ]


def marketing_findings(
    session: Session,
    request: InvestigationRequest,
) -> list[Finding]:
    if request.data_mode is DataMode.HISTORICAL:
        return [
            _unknown(
                InvestigationDomain.MARKETING,
                "marketing-no-historical-coverage",
                "No supported historical campaign performance source is loaded.",
                "The selected dataset is synthetic and has no historical campaign performance "
                "source.",
            )
        ]
    if "miss" in request.question.casefold() and "promotion" in request.question.casefold():
        return [
            _unknown(
                InvestigationDomain.MARKETING,
                "marketing-no-promotion-schedule",
                "This run cannot confirm whether a scheduled promotion was missed.",
                "The simulation does not record a complete schedule-to-delivery history for "
                "promotions.",
            )
        ]
    events, truncated = _event_rows(session, request, ("campaign.metric", "campaign.status"))
    metrics = [event for event in events if event.event_type == "campaign.metric"]
    paused_campaigns = {
        event.entity_key
        for event in events
        if event.event_type == "campaign.status" and event.payload.get("status") == "PAUSED"
    }
    paused_metric_campaigns: set[str] = set()
    # A campaign paused earlier can remain paused in daily metric events even when no
    # pause transition occurred during the selected date window.
    paused_metric_campaigns.update(
        event.entity_key for event in metrics if event.payload.get("status") == "PAUSED"
    )
    if not metrics:
        return [
            _unknown(
                InvestigationDomain.MARKETING,
                "marketing-no-run-events",
                "No simulated campaign metrics were found for this run and period.",
                "Only the selected simulation run and period were queried.",
            )
        ]

    findings: list[Finding] = []
    by_currency: dict[str, list[SimulationEvent]] = {}
    for event in metrics:
        currency = str(event.payload.get("currency", ""))
        if len(currency) == 3:
            by_currency.setdefault(currency, []).append(event)
    for currency, rows in sorted(by_currency.items()):
        attribution_available = all("attributed_revenue" in row.payload for row in rows)
        impressions = sum(int(row.payload.get("impressions", 0)) for row in rows)
        clicks = sum(int(row.payload.get("clicks", 0)) for row in rows)
        conversions = sum(int(row.payload.get("conversions", 0)) for row in rows)
        spend = sum((Decimal(str(row.payload.get("spend", "0"))) for row in rows), Decimal("0"))
        attributed_revenue = (
            sum(
                (Decimal(str(row.payload["attributed_revenue"])) for row in rows),
                Decimal("0"),
            )
            if attribution_available
            else None
        )
        campaign_totals: dict[str, dict[str, Decimal | int | str]] = {}
        for row in rows:
            name = str(row.payload.get("campaign_name", row.entity_key))
            bucket = campaign_totals.setdefault(
                name,
                {
                    "spend": Decimal("0"),
                    "revenue": Decimal("0") if attribution_available else "not generated",
                    "clicks": 0,
                    "conversions": 0,
                    "channel": str(row.payload.get("channel", "unknown")),
                },
            )
            bucket["spend"] = Decimal(str(bucket["spend"])) + Decimal(
                str(row.payload.get("spend", "0"))
            )
            if attribution_available:
                bucket["revenue"] = Decimal(str(bucket["revenue"])) + Decimal(
                    str(row.payload["attributed_revenue"])
                )
            bucket["clicks"] = int(bucket["clicks"]) + int(row.payload.get("clicks", 0))
            bucket["conversions"] = int(bucket["conversions"]) + int(
                row.payload.get("conversions", 0)
            )
        limits = ["Event inspection was capped at 10,000 rows."] if truncated else []
        limits.append(
            "This simulation has no experiment variant outcome metrics; experiment lift is not "
            "estimated."
        )
        if not attribution_available:
            limits.append(
                "This simulation does not generate campaign-attributed revenue; ROAS cannot be "
                "calculated from this run."
            )
        evidence = _event_evidence(
            InvestigationDomain.MARKETING,
            request,
            events,
            "campaign_metrics_and_status",
            "Sum impressions, clicks, conversions, spend, and attributed revenue; "
            "ROAS = attributed revenue/spend; CTR = clicks/impressions; "
            "count explicit campaign.status PAUSED events.",
            currency=currency,
            limitations=limits,
        )
        ctr = f"{clicks / impressions:.4%}" if impressions else "undefined (zero impressions)"
        conversion = f"{conversions / clicks:.4%}" if clicks else "undefined (zero clicks)"
        attributed_display = (
            f"{currency} {attributed_revenue}"
            if attributed_revenue is not None
            else "not generated"
        )
        roas = (
            f"{attributed_revenue / spend:.2f}x"
            if attributed_revenue is not None and spend
            else "undefined (zero spend)"
            if attributed_revenue is not None
            else "unavailable (no attributed revenue events)"
        )
        campaign_display = {
            name: {
                key: str(value) if isinstance(value, Decimal) else value
                for key, value in totals.items()
            }
            for name, totals in sorted(campaign_totals.items())
        }
        findings.append(
            Finding(
                finding_id=f"marketing-summary-{currency.lower()}",
                domain=InvestigationDomain.MARKETING,
                statement=(
                    f"Simulated campaigns recorded {impressions} impressions, {clicks} clicks, "
                    f"{conversions} conversions, {currency} {spend} spend, "
                    f"{attributed_display} source-attributed revenue "
                    f"(ROAS {roas}), CTR {ctr}, and "
                    f"conversion per click {conversion}; {len(paused_metric_campaigns)} "
                    f"campaign(s) reported PAUSED status, with "
                    f"{len(paused_campaigns)} pause transition(s) during this period. "
                    "Campaign/channel totals: "
                    f"{campaign_display}."
                ),
                classification=FindingClassification.OBSERVED_FACT,
                evidence=[evidence],
                record_origins=["SIMULATED"],
                confidence=1,
                confidence_explanation=(
                    "Metrics are recomputed from deterministic simulated event payloads."
                ),
                limitations=limits,
            )
        )
    return findings or [
        _unknown(
            InvestigationDomain.MARKETING,
            "marketing-invalid-currency",
            "Campaign events had no valid currency label, so money metrics were omitted.",
            "Campaign currency must be an ISO 4217 code.",
        )
    ]


def support_findings(
    session: Session,
    request: InvestigationRequest,
) -> list[Finding]:
    findings: list[Finding] = []
    if request.data_mode in {DataMode.HISTORICAL, DataMode.COMBINED}:
        assert request.start_date is not None and request.end_date_exclusive is not None
        start_at, end_at = source_local_date_bounds(request.start_date, request.end_date_exclusive)
        rows = session.execute(
            select(
                DatasetSource.source_id,
                DatasetSource.source_timezone,
                func.count(Review.id),
                func.avg(Review.review_score),
                func.sum(case((Review.review_score <= 2, 1), else_=0)),
            )
            .join(DatasetSource, DatasetSource.source_id == Review.dataset_source_id)
            .where(
                Review.review_creation_at >= start_at,
                Review.review_creation_at < end_at,
                provenance_clause(Review, request.data_mode, request.simulation_run_id),
            )
            .group_by(DatasetSource.source_id, DatasetSource.source_timezone)
        ).all()
        for source_id, timezone_name, count, average, low_score_count in rows:
            provenance = session.execute(
                select(Review.record_origin, Review.dataset_version_id, Review.ingestion_batch_id)
                .where(
                    Review.dataset_source_id == source_id,
                    Review.review_creation_at >= start_at,
                    Review.review_creation_at < end_at,
                    provenance_clause(Review, request.data_mode, request.simulation_run_id),
                )
                .distinct()
            ).all()
            actual_origins = list(dict.fromkeys(row[0] for row in provenance))
            evidence = EvidenceReference(
                evidence_id=f"reviews:{source_id}:{request.start_date}",
                domain=InvestigationDomain.SUPPORT,
                record_type="customer_review_aggregate",
                aggregate_query="Count review rows, average review_score, and count scores <= 2.",
                record_origin=actual_origins,
                source_dataset=source_id,
                source_provenance=[
                    SourceProvenance(
                        dataset_version_id=str(version_id), ingestion_batch_id=batch_id
                    )
                    for _, version_id, batch_id in provenance
                ],
                period_start=start_at,
                period_end_exclusive=end_at,
                limitations=[
                    "Review scores are customer-feedback signals, not support ticket records.",
                    *(
                        ["The source does not declare a timezone; dates use source-local values."]
                        if timezone_name == "UNSPECIFIED"
                        else []
                    ),
                ],
            )
            findings.append(
                Finding(
                    finding_id=f"support-review-summary-{source_id}",
                    domain=InvestigationDomain.SUPPORT,
                    statement=(
                        f"{source_id} has {int(count)} customer reviews in the selected period, "
                        f"average score {Decimal(average):.2f}/5, and {int(low_score_count or 0)} "
                        "scores of 1 or 2. This is review evidence, not ticket volume."
                    ),
                    classification=FindingClassification.OBSERVED_FACT,
                    evidence=[evidence],
                    record_origins=actual_origins,
                    confidence=1,
                    confidence_explanation="Aggregated from canonical review scores.",
                    limitations=evidence.limitations,
                )
            )

            linked_filters = (
                Review.dataset_source_id == source_id,
                Review.review_creation_at >= start_at,
                Review.review_creation_at < end_at,
                Order.dataset_source_id == Review.dataset_source_id,
                OrderItem.dataset_source_id == Order.dataset_source_id,
                Product.dataset_source_id == OrderItem.dataset_source_id,
                provenance_clause(Review, request.data_mode, request.simulation_run_id),
                provenance_clause(Order, request.data_mode, request.simulation_run_id),
                provenance_clause(OrderItem, request.data_mode, request.simulation_run_id),
                provenance_clause(Product, request.data_mode, request.simulation_run_id),
            )
            category_base = (
                select(
                    Product.category_name_english.label("category_english"),
                    Product.category_name_source.label("category_source"),
                    Review.id.label("review_id"),
                    Review.review_score.label("score"),
                )
                .select_from(Review)
                .join(Order, Order.id == Review.order_id)
                .join(OrderItem, OrderItem.order_id == Order.id)
                .join(Product, Product.id == OrderItem.product_id)
                .where(*linked_filters)
                .distinct()
                .subquery()
            )
            category = func.coalesce(
                category_base.c.category_english,
                category_base.c.category_source,
                "Unmapped category",
            )
            category_rows = session.execute(
                select(
                    category,
                    func.count(category_base.c.review_id),
                    func.avg(category_base.c.score),
                    func.sum(case((category_base.c.score <= 2, 1), else_=0)),
                ).group_by(category)
            ).all()
            category_rows.sort(
                key=lambda row: (
                    -(int(row[3] or 0) / int(row[1])) if row[1] else 0,
                    -int(row[1]),
                    str(row[0]),
                )
            )
            if category_rows:
                category_provenance_rows = session.execute(
                    select(
                        Review.record_origin,
                        Review.dataset_version_id,
                        Review.ingestion_batch_id,
                        Order.dataset_version_id,
                        Order.ingestion_batch_id,
                        OrderItem.dataset_version_id,
                        OrderItem.ingestion_batch_id,
                        Product.dataset_version_id,
                        Product.ingestion_batch_id,
                    )
                    .select_from(Review)
                    .join(Order, Order.id == Review.order_id)
                    .join(OrderItem, OrderItem.order_id == Order.id)
                    .join(Product, Product.id == OrderItem.product_id)
                    .where(*linked_filters)
                    .distinct()
                ).all()
                category_origins = list(dict.fromkeys(row[0] for row in category_provenance_rows))
                category_provenance = list(
                    dict.fromkeys(
                        (str(row[index]), row[index + 1])
                        for row in category_provenance_rows
                        for index in (1, 3, 5, 7)
                    )
                )
                category_limits = [
                    "Categories are ranked by the share of linked reviews scoring 1 or 2.",
                    "A review on an order with multiple categories is counted for each linked "
                    "category.",
                    "Review scores do not establish why dissatisfaction occurred.",
                ]
                category_details = "; ".join(
                    f"{name}: {int(low or 0)}/{int(total)} low scores "
                    f"({Decimal(int(low or 0)) / Decimal(int(total)) * 100:.2f}%, "
                    f"average {Decimal(avg):.2f}/5)"
                    for name, total, avg, low in category_rows[:10]
                )
                category_metrics = []
                for rank, (name, total, avg, low) in enumerate(category_rows[:10], start=1):
                    dimensions = {
                        "source_id": source_id,
                        "category": str(name),
                        "rank": str(rank),
                    }
                    low_share = Decimal(int(low or 0)) / Decimal(int(total)) * Decimal("100")
                    for metric_name, value, unit in (
                        ("review_count", str(int(total)), "reviews"),
                        ("average_review_score", f"{Decimal(avg):.2f}", "score_out_of_5"),
                        ("low_review_count", str(int(low or 0)), "reviews"),
                        ("low_review_share_pct", f"{low_share:.2f}", "percent"),
                    ):
                        category_metrics.append(
                            MetricObservation(
                                metric_name=metric_name,
                                value=value,
                                unit=unit,
                                period_start=request.start_date,
                                period_end_exclusive=request.end_date_exclusive,
                                dimensions=dimensions,
                            )
                        )
                findings.append(
                    Finding(
                        finding_id=f"support-review-categories-{source_id}",
                        domain=InvestigationDomain.SUPPORT,
                        statement=(
                            "Product categories by low-review share (scores 1 or 2): "
                            f"{category_details}."
                        ),
                        classification=FindingClassification.OBSERVED_FACT,
                        evidence=[
                            EvidenceReference(
                                evidence_id=f"review-categories:{source_id}:{request.start_date}",
                                domain=InvestigationDomain.SUPPORT,
                                record_type="review_score_by_product_category",
                                aggregate_query=(
                                    "Join reviews to product categories and rank by share of "
                                    "scores <= 2."
                                ),
                                record_origin=category_origins,
                                source_dataset=source_id,
                                source_provenance=[
                                    SourceProvenance(
                                        dataset_version_id=version, ingestion_batch_id=batch
                                    )
                                    for version, batch in category_provenance
                                ],
                                period_start=start_at,
                                period_end_exclusive=end_at,
                                limitations=category_limits,
                            )
                        ],
                        metrics=category_metrics,
                        record_origins=category_origins,
                        confidence=1,
                        confidence_explanation=(
                            "Canonical review scores were joined to products in the linked "
                            "order items."
                        ),
                        limitations=category_limits,
                    )
                )

            delivery_group = case(
                (Order.delivered_customer_at <= Order.estimated_delivery_at, "on_time_or_early"),
                else_="late",
            )
            delivery_rows = session.execute(
                select(
                    delivery_group,
                    func.count(Review.id),
                    func.avg(Review.review_score),
                    func.sum(case((Review.review_score <= 2, 1), else_=0)),
                )
                .select_from(Review)
                .join(Order, Order.id == Review.order_id)
                .where(
                    Review.dataset_source_id == source_id,
                    Review.review_creation_at >= start_at,
                    Review.review_creation_at < end_at,
                    Order.dataset_source_id == Review.dataset_source_id,
                    Order.status == "delivered",
                    Order.delivered_customer_at.is_not(None),
                    Order.estimated_delivery_at.is_not(None),
                    provenance_clause(Review, request.data_mode, request.simulation_run_id),
                    provenance_clause(Order, request.data_mode, request.simulation_run_id),
                )
                .group_by(delivery_group)
            ).all()
            if delivery_rows:
                delivery_provenance_rows = session.execute(
                    select(
                        Review.record_origin,
                        Review.dataset_version_id,
                        Review.ingestion_batch_id,
                        Order.dataset_version_id,
                        Order.ingestion_batch_id,
                    )
                    .select_from(Review)
                    .join(Order, Order.id == Review.order_id)
                    .where(
                        Review.dataset_source_id == source_id,
                        Review.review_creation_at >= start_at,
                        Review.review_creation_at < end_at,
                        Order.dataset_source_id == Review.dataset_source_id,
                        Order.status == "delivered",
                        Order.delivered_customer_at.is_not(None),
                        Order.estimated_delivery_at.is_not(None),
                        provenance_clause(Review, request.data_mode, request.simulation_run_id),
                        provenance_clause(Order, request.data_mode, request.simulation_run_id),
                    )
                    .distinct()
                ).all()
                delivery_origins = list(dict.fromkeys(row[0] for row in delivery_provenance_rows))
                delivery_provenance = list(
                    dict.fromkeys(
                        (str(row[index]), row[index + 1])
                        for row in delivery_provenance_rows
                        for index in (1, 3)
                    )
                )
                delivery_limits = [
                    "Only reviewed delivered orders with both actual and estimated delivery "
                    "timestamps are compared.",
                    "This descriptive association does not establish that lateness caused a "
                    "lower score.",
                ]
                delivery_details = "; ".join(
                    f"{group}: {int(total)} reviews, average {Decimal(avg):.2f}/5, "
                    f"{int(low or 0)} scores of 1 or 2"
                    for group, total, avg, low in delivery_rows
                )
                delivery_metrics = []
                for group, total, avg, low in delivery_rows:
                    dimensions = {"source_id": source_id, "delivery_performance": group}
                    low_share = Decimal(int(low or 0)) / Decimal(int(total)) * Decimal("100")
                    for metric_name, value, unit in (
                        ("review_count", str(int(total)), "reviews"),
                        ("average_review_score", f"{Decimal(avg):.2f}", "score_out_of_5"),
                        ("low_review_count", str(int(low or 0)), "reviews"),
                        ("low_review_share_pct", f"{low_share:.2f}", "percent"),
                    ):
                        delivery_metrics.append(
                            MetricObservation(
                                metric_name=metric_name,
                                value=value,
                                unit=unit,
                                period_start=request.start_date,
                                period_end_exclusive=request.end_date_exclusive,
                                dimensions=dimensions,
                            )
                        )
                findings.append(
                    Finding(
                        finding_id=f"support-delivery-review-comparison-{source_id}",
                        domain=InvestigationDomain.SUPPORT,
                        statement=f"Review scores by delivery performance: {delivery_details}.",
                        classification=FindingClassification.OBSERVED_FACT,
                        evidence=[
                            EvidenceReference(
                                evidence_id=f"review-delivery:{source_id}:{request.start_date}",
                                domain=InvestigationDomain.SUPPORT,
                                record_type="review_score_by_delivery_performance",
                                aggregate_query=(
                                    "Compare linked review scores for delivered orders received "
                                    "on/before "
                                    "versus after the estimated delivery timestamp."
                                ),
                                record_origin=delivery_origins,
                                source_dataset=source_id,
                                source_provenance=[
                                    SourceProvenance(
                                        dataset_version_id=version, ingestion_batch_id=batch
                                    )
                                    for version, batch in delivery_provenance
                                ],
                                period_start=start_at,
                                period_end_exclusive=end_at,
                                limitations=delivery_limits,
                            )
                        ],
                        metrics=delivery_metrics,
                        record_origins=delivery_origins,
                        confidence=1,
                        confidence_explanation=(
                            "Canonical review scores were compared across observed delivery groups."
                        ),
                        limitations=delivery_limits,
                    )
                )

    if request.data_mode in {DataMode.SIMULATED, DataMode.COMBINED}:
        events, truncated = _event_rows(session, request, ("support.ticket", "support.event"))
        if events:
            categories: dict[str, int] = {}
            tickets = [event for event in events if event.event_type == "support.ticket"]
            reviews = [event for event in events if event.payload.get("event_kind") == "review"]
            refunds = [event for event in events if event.payload.get("event_kind") == "refund"]
            payment_failures = [
                event for event in events if event.payload.get("event_kind") == "payment_failure"
            ]
            promotions = [
                event
                for event in events
                if event.payload.get("event_kind") == "promotion_redemption"
            ]
            for event in tickets:
                category = str(event.payload.get("category", "unknown"))
                categories[category] = categories.get(category, 0) + 1
            avg_rating = (
                sum(int(event.payload.get("rating", 0)) for event in reviews) / len(reviews)
                if reviews
                else None
            )
            rating_summary = f"{avg_rating:.2f}/5" if avg_rating is not None else "unavailable"
            refund_amount = sum(
                (Decimal(str(event.payload.get("amount", "0"))) for event in refunds),
                Decimal("0"),
            )
            discount_amount = sum(
                (Decimal(str(event.payload.get("discount_amount", "0"))) for event in promotions),
                Decimal("0"),
            )
            run_currency = _simulation_run_currency(session, request.simulation_run_id)
            money_currency = run_currency or "currency units"
            limits = [
                "Event inspection was capped at 10,000 rows.",
                "Simulated tickets are not historical customer support records.",
            ]
            evidence = _event_evidence(
                InvestigationDomain.SUPPORT,
                request,
                events,
                "simulated_support_tickets",
                "Count support tickets by category; summarize review ratings, refunds, payment "
                "failures, and promotion discounts from support.event payloads.",
                currency=run_currency,
                limitations=limits,
            )
            findings.append(
                Finding(
                    finding_id="support-simulated-ticket-summary",
                    domain=InvestigationDomain.SUPPORT,
                    statement=(
                        f"The selected simulation run generated {len(tickets)} support "
                        f"ticket(s), {len(reviews)} review(s) "
                        f"(average rating {rating_summary}), and {len(refunds)} refund(s) "
                        f"totalling {money_currency} {refund_amount}; "
                        f"{len(payment_failures)} failed payment attempts; "
                        f"and {len(promotions)} discounted order(s) with "
                        f"{money_currency} {discount_amount} "
                        "discounts. "
                        f"Ticket categories are {dict(sorted(categories.items()))}."
                    ),
                    classification=FindingClassification.OBSERVED_FACT,
                    evidence=[evidence],
                    record_origins=["SIMULATED"],
                    confidence=1,
                    confidence_explanation=(
                        "Counts and amounts are derived from imported synthetic support, review, "
                        "and refund events."
                    ),
                    limitations=limits,
                )
            )

    if findings:
        return findings
    return [
        _unknown(
            InvestigationDomain.SUPPORT,
            "support-no-coverage",
            "No customer review or simulated ticket signals were found in the selected period.",
            "The selected NovaMart run has no customer support, review, or refund events for "
            "this period.",
        )
    ]


def memory_findings(
    session: Session,
    request: InvestigationRequest,
    actor: User,
    settings,
) -> list[Finding]:
    from app.memory.embeddings import EmbeddingModelError
    from app.memory.retrieval import retrieve_similar_incidents

    try:
        return retrieve_similar_incidents(session, actor, request, settings)
    except Exception as error:
        import logging

        logging.getLogger(__name__).warning(
            "incident_memory_unavailable", extra={"error_type": type(error).__name__}
        )
        limitation = (
            "The local embedding model could not be used."
            if isinstance(error, EmbeddingModelError)
            else "The semantic memory index is unavailable; PostgreSQL incident records "
            "remain intact."
        )
        return [
            _unknown(
                InvestigationDomain.MEMORY,
                "incident-memory-unavailable",
                "Semantic incident memory could not be queried for this investigation.",
                limitation,
            )
        ]


def general_findings() -> list[Finding]:
    return [
        _unknown(
            InvestigationDomain.GENERAL,
            "no-supported-domain-route",
            "The question did not match a supported business evidence domain.",
            "Rephrase the question around sales, inventory, marketing, customer feedback, "
            "or incident history.",
        )
    ]
