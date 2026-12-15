from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.agents.contracts import InvestigationRequest
from app.agents.tools import sales_findings, support_findings
from app.analytics.commerce import (
    get_product_category_summary,
    get_sales_summary,
    get_sales_trend,
)
from app.analytics.provenance import DataMode
from app.core.time import business_date_utc_bounds, parse_source_local_datetime
from app.database.base import Base
from app.database.models.commerce import (
    Customer,
    DatasetSource,
    DatasetVersion,
    IngestionBatch,
    Order,
    OrderItem,
    Product,
    Review,
    Seller,
)


def _source(source_id: str, currency: str, timezone_name: str) -> DatasetSource:
    return DatasetSource(
        source_id=source_id,
        name=source_id,
        publisher="test",
        source_url="https://example.test/source",
        license_name="test",
        license_url="https://example.test/license",
        attribution_text="test",
        use_restrictions="test only",
        geography="test",
        currency=currency,
        source_timezone=timezone_name,
    )


def test_sales_summary_filters_provenance_and_keeps_currencies_separate() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    historical_run = uuid4()
    with Session(engine) as session:
        inr_source = _source("test-inr", "INR", "UNSPECIFIED")
        usd_source = _source("test-usd", "USD", "UTC")
        session.add_all([inr_source, usd_source])
        session.flush()

        versions: dict[str, DatasetVersion] = {}
        batches: dict[str, IngestionBatch] = {}
        for source in (inr_source, usd_source):
            version = DatasetVersion(
                dataset_source_id=source.source_id,
                version_label="test-v1",
                file_manifest=[],
                schema_fingerprint="0" * 64,
                retrieved_at=datetime.now(UTC),
            )
            session.add(version)
            session.flush()
            batch = IngestionBatch(
                batch_id=(source.source_id + "0" * 64)[:64],
                dataset_version_id=version.id,
                status="LOADED",
                rows_read=1,
                rows_accepted=1,
                rows_rejected=0,
                validation_summary={},
                mapping_version="test-v1",
                transform_version="test-v1",
                started_at=datetime.now(UTC),
                completed_at=datetime.now(UTC),
            )
            session.add(batch)
            versions[source.source_id] = version
            batches[source.source_id] = batch
        session.flush()

        customer_ids = [uuid4() for _ in range(4)]
        product_ids = [uuid4() for _ in range(2)]
        seller_ids = [uuid4() for _ in range(2)]
        session.add_all(
            [
                Customer(
                    id=customer_ids[index],
                    dataset_source_id=source.source_id,
                    dataset_version_id=versions[source.source_id].id,
                    ingestion_batch_id=batches[source.source_id].batch_id,
                    source_record_id=f"customer-{index}",
                    record_origin="HISTORICAL",
                )
                for index, source in enumerate([inr_source, inr_source, inr_source, usd_source])
            ]
            + [
                Product(
                    id=product_ids[index],
                    dataset_source_id=source.source_id,
                    dataset_version_id=versions[source.source_id].id,
                    ingestion_batch_id=batches[source.source_id].batch_id,
                    source_record_id=f"product-{index}",
                    record_origin="HISTORICAL",
                    category_name_english="electronics" if index == 0 else "home_goods",
                )
                for index, source in enumerate([inr_source, usd_source])
            ]
            + [
                Seller(
                    id=seller_ids[index],
                    dataset_source_id=source.source_id,
                    dataset_version_id=versions[source.source_id].id,
                    ingestion_batch_id=batches[source.source_id].batch_id,
                    source_record_id=f"seller-{index}",
                    record_origin="HISTORICAL",
                )
                for index, source in enumerate([inr_source, usd_source])
            ]
        )
        session.flush()

        orders = [
            Order(
                id=uuid4(),
                dataset_source_id=inr_source.source_id,
                dataset_version_id=versions[inr_source.source_id].id,
                ingestion_batch_id=batches[inr_source.source_id].batch_id,
                source_record_id="inr-delivered",
                record_origin="HISTORICAL",
                customer_id=customer_ids[0],
                status="delivered",
                purchase_at=datetime(2024, 1, 1, 12),
            ),
            Order(
                id=uuid4(),
                dataset_source_id=inr_source.source_id,
                dataset_version_id=versions[inr_source.source_id].id,
                ingestion_batch_id=batches[inr_source.source_id].batch_id,
                source_record_id="inr-canceled",
                record_origin="HISTORICAL",
                customer_id=customer_ids[1],
                status="canceled",
                purchase_at=datetime(2024, 1, 1, 13),
            ),
            Order(
                id=uuid4(),
                dataset_source_id=inr_source.source_id,
                dataset_version_id=versions[inr_source.source_id].id,
                ingestion_batch_id=batches[inr_source.source_id].batch_id,
                source_record_id="inr-simulated",
                record_origin="SIMULATED",
                simulation_run_id=historical_run,
                customer_id=customer_ids[2],
                status="delivered",
                purchase_at=datetime(2024, 1, 1, 14),
            ),
            Order(
                id=uuid4(),
                dataset_source_id=usd_source.source_id,
                dataset_version_id=versions[usd_source.source_id].id,
                ingestion_batch_id=batches[usd_source.source_id].batch_id,
                source_record_id="usd-delivered",
                record_origin="HISTORICAL",
                customer_id=customer_ids[3],
                status="delivered",
                purchase_at=datetime(2024, 1, 1, 12),
            ),
            Order(
                id=uuid4(),
                dataset_source_id=inr_source.source_id,
                dataset_version_id=versions[inr_source.source_id].id,
                ingestion_batch_id=batches[inr_source.source_id].batch_id,
                source_record_id="inr-feb-delivered",
                record_origin="HISTORICAL",
                customer_id=customer_ids[0],
                status="delivered",
                purchase_at=datetime(2024, 2, 1, 12),
            ),
        ]
        session.add_all(orders)
        session.flush()

        for index, (order, source) in enumerate(
            [
                (orders[0], inr_source),
                (orders[2], inr_source),
                (orders[3], usd_source),
                (orders[4], inr_source),
            ]
        ):
            source_index = 1 if source is usd_source else 0
            session.add(
                OrderItem(
                    id=uuid4(),
                    dataset_source_id=source.source_id,
                    dataset_version_id=versions[source.source_id].id,
                    ingestion_batch_id=batches[source.source_id].batch_id,
                    source_record_id=f"item-{index}",
                    record_origin="SIMULATED"
                    if order.record_origin == "SIMULATED"
                    else "HISTORICAL",
                    simulation_run_id=historical_run
                    if order.record_origin == "SIMULATED"
                    else None,
                    order_id=order.id,
                    product_id=product_ids[source_index],
                    seller_id=seller_ids[source_index],
                    source_order_id=order.source_record_id,
                    source_item_number=1,
                    price=Decimal("5.00")
                    if order.record_origin == "SIMULATED"
                    else Decimal(
                        "20.00"
                        if order.source_record_id == "inr-feb-delivered"
                        else "10.00"
                        if source.currency == "INR"
                        else "7.00"
                    ),
                    freight_value=Decimal("2.00"),
                    currency=source.currency,
                )
            )
        session.flush()

        orders[0].delivered_customer_at = datetime(2024, 1, 3)
        orders[0].estimated_delivery_at = datetime(2024, 1, 3)
        orders[4].delivered_customer_at = datetime(2024, 2, 5)
        orders[4].estimated_delivery_at = datetime(2024, 2, 4)
        session.add_all(
            [
                Review(
                    id=uuid4(),
                    dataset_source_id=inr_source.source_id,
                    dataset_version_id=versions[inr_source.source_id].id,
                    ingestion_batch_id=batches[inr_source.source_id].batch_id,
                    source_record_id="review-on-time",
                    record_origin="HISTORICAL",
                    order_id=orders[0].id,
                    source_order_id=orders[0].source_record_id,
                    review_score=5,
                    review_creation_at=datetime(2024, 1, 4),
                ),
                Review(
                    id=uuid4(),
                    dataset_source_id=inr_source.source_id,
                    dataset_version_id=versions[inr_source.source_id].id,
                    ingestion_batch_id=batches[inr_source.source_id].batch_id,
                    source_record_id="review-late",
                    record_origin="HISTORICAL",
                    order_id=orders[4].id,
                    source_order_id=orders[4].source_record_id,
                    review_score=2,
                    review_creation_at=datetime(2024, 2, 6),
                ),
            ]
        )
        session.flush()

        start = datetime(2024, 1, 1)
        end = datetime(2024, 1, 2)
        historical = get_sales_summary(session, start, end)
        assert [
            (item.currency, item.total_orders, item.delivered_item_gmv) for item in historical
        ] == [
            ("INR", 2, Decimal("10.00")),
            ("USD", 1, Decimal("7.00")),
        ]
        assert historical[0].average_order_value == Decimal("10.00")
        assert historical[0].cancellation_rate == Decimal("0.5")
        canceled_only = get_sales_summary(
            session,
            datetime(2024, 1, 1, 13),
            datetime(2024, 1, 1, 14),
            currency="INR",
        )[0]
        assert canceled_only.total_orders == 1
        assert canceled_only.average_order_value is None

        combined = get_sales_summary(
            session,
            start,
            end,
            data_mode=DataMode.COMBINED,
            simulation_run_id=historical_run,
        )
        inr_combined = next(item for item in combined if item.currency == "INR")
        assert inr_combined.total_orders == 3
        assert inr_combined.delivered_item_gmv == Decimal("15.00")
        assert inr_combined.average_order_value == Decimal("7.5")

        full_period_start = datetime(2024, 1, 1)
        full_period_end = datetime(2024, 3, 1)
        trend = get_sales_trend(session, full_period_start, full_period_end, currency="INR")
        assert [(row.month.isoformat(), row.delivered_item_gmv) for row in trend] == [
            ("2024-01-01", Decimal("10.00")),
            ("2024-02-01", Decimal("20.00")),
        ]
        categories = get_product_category_summary(
            session, full_period_start, full_period_end, currency="INR"
        )
        assert [(row.category, row.delivered_item_gmv) for row in categories] == [
            ("electronics", Decimal("30.00")),
        ]

        sales = sales_findings(
            session,
            InvestigationRequest(
                question="How did sales change and which product categories contributed?",
                start_date="2024-01-01",
                end_date_exclusive="2024-03-01",
            ),
        )
        trend_finding = next(item for item in sales if item.finding_id.startswith("sales-trend"))
        category_finding = next(
            item for item in sales if item.finding_id.startswith("sales-categories")
        )
        assert "(+100.00%)" in trend_finding.statement
        assert "electronics" in category_finding.statement
        assert all(evidence.source_provenance for evidence in category_finding.evidence)

        total_only = sales_findings(
            session,
            InvestigationRequest(
                question="How much total sales revenue did we generate?",
                start_date="2024-01-01",
                end_date_exclusive="2024-03-01",
            ),
        )
        assert total_only
        assert all(finding.finding_id.startswith("sales-summary") for finding in total_only)

        monthly_extremes = sales_findings(
            session,
            InvestigationRequest(
                question="Which fully covered month had the highest and lowest sales revenue?",
                start_date="2024-01-01",
                end_date_exclusive="2024-03-01",
            ),
        )
        monthly_finding = next(
            item for item in monthly_extremes if item.finding_id.startswith("sales-trend")
        )
        assert "lowest delivered item GMV was INR 10.00 in 2024-01" in monthly_finding.statement
        assert "highest was INR 20.00 in 2024-02" in monthly_finding.statement
        assert not any(item.finding_id.startswith("sales-categories") for item in monthly_extremes)

        annual_findings = sales_findings(
            session,
            InvestigationRequest(
                question="What was delivered item GMV by calendar year?",
                start_date="2024-01-01",
                end_date_exclusive="2024-03-01",
            ),
        )
        annual_finding = next(
            item for item in annual_findings if item.finding_id.startswith("sales-annual")
        )
        assert "2024 (partial selected period): INR 30.00" in annual_finding.statement
        assert not any(item.finding_id.startswith("sales-trend") for item in annual_findings)

        support = support_findings(
            session,
            InvestigationRequest(
                question="Which product categories have the highest customer dissatisfaction?",
                start_date="2024-01-01",
                end_date_exclusive="2024-03-01",
            ),
        )
        category_reviews = next(
            item for item in support if item.finding_id.startswith("support-review-categories")
        )
        delivery_reviews = next(
            item
            for item in support
            if item.finding_id.startswith("support-delivery-review-comparison")
        )
        assert "electronics" in category_reviews.statement
        assert {metric.metric_name for metric in category_reviews.metrics} == {
            "review_count",
            "average_review_score",
            "low_review_count",
            "low_review_share_pct",
        }
        assert "on_time_or_early: 1 reviews, average 5.00/5" in delivery_reviews.statement
        assert "late: 1 reviews, average 2.00/5" in delivery_reviews.statement
        assert delivery_reviews.metrics
    engine.dispose()


def test_source_timestamp_stays_naive_and_business_dates_convert_to_utc() -> None:
    value = parse_source_local_datetime("2018-10-17T17:30:18")
    assert value == datetime(2018, 10, 17, 17, 30, 18)
    assert value.tzinfo is None
    start, end = business_date_utc_bounds(datetime(2024, 1, 1).date(), datetime(2024, 1, 2).date())
    assert start.isoformat() == "2023-12-31T18:30:00+00:00"
    assert end.isoformat() == "2024-01-01T18:30:00+00:00"
