from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.analytics.commerce import get_sales_summary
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
        brl_source = _source("test-brl", "BRL", "UNSPECIFIED")
        usd_source = _source("test-usd", "USD", "UTC")
        session.add_all([brl_source, usd_source])
        session.flush()

        versions: dict[str, DatasetVersion] = {}
        batches: dict[str, IngestionBatch] = {}
        for source in (brl_source, usd_source):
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
                for index, source in enumerate([brl_source, brl_source, brl_source, usd_source])
            ]
            + [
                Product(
                    id=product_ids[index],
                    dataset_source_id=source.source_id,
                    dataset_version_id=versions[source.source_id].id,
                    ingestion_batch_id=batches[source.source_id].batch_id,
                    source_record_id=f"product-{index}",
                    record_origin="HISTORICAL",
                )
                for index, source in enumerate([brl_source, usd_source])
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
                for index, source in enumerate([brl_source, usd_source])
            ]
        )
        session.flush()

        orders = [
            Order(
                id=uuid4(),
                dataset_source_id=brl_source.source_id,
                dataset_version_id=versions[brl_source.source_id].id,
                ingestion_batch_id=batches[brl_source.source_id].batch_id,
                source_record_id="brl-delivered",
                record_origin="HISTORICAL",
                customer_id=customer_ids[0],
                status="delivered",
                purchase_at=datetime(2024, 1, 1, 12),
            ),
            Order(
                id=uuid4(),
                dataset_source_id=brl_source.source_id,
                dataset_version_id=versions[brl_source.source_id].id,
                ingestion_batch_id=batches[brl_source.source_id].batch_id,
                source_record_id="brl-canceled",
                record_origin="HISTORICAL",
                customer_id=customer_ids[1],
                status="canceled",
                purchase_at=datetime(2024, 1, 1, 13),
            ),
            Order(
                id=uuid4(),
                dataset_source_id=brl_source.source_id,
                dataset_version_id=versions[brl_source.source_id].id,
                ingestion_batch_id=batches[brl_source.source_id].batch_id,
                source_record_id="brl-simulated",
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
        ]
        session.add_all(orders)
        session.flush()

        for index, (order, source) in enumerate(
            [(orders[0], brl_source), (orders[2], brl_source), (orders[3], usd_source)]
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
                    else Decimal("10.00" if source.currency == "BRL" else "7.00"),
                    freight_value=Decimal("2.00"),
                    currency=source.currency,
                )
            )
        session.flush()

        start = datetime(2024, 1, 1)
        end = datetime(2024, 1, 2)
        historical = get_sales_summary(session, start, end)
        assert [
            (item.currency, item.total_orders, item.delivered_item_gmv) for item in historical
        ] == [
            ("BRL", 2, Decimal("10.00")),
            ("USD", 1, Decimal("7.00")),
        ]
        assert historical[0].average_order_value == Decimal("10.00")
        assert historical[0].cancellation_rate == Decimal("0.5")
        canceled_only = get_sales_summary(
            session,
            datetime(2024, 1, 1, 13),
            datetime(2024, 1, 1, 14),
            currency="BRL",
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
        brl_combined = next(item for item in combined if item.currency == "BRL")
        assert brl_combined.total_orders == 3
        assert brl_combined.delivered_item_gmv == Decimal("15.00")
        assert brl_combined.average_order_value == Decimal("7.5")
    engine.dispose()


def test_source_timestamp_stays_naive_and_business_dates_convert_to_utc() -> None:
    value = parse_source_local_datetime("2018-10-17T17:30:18")
    assert value == datetime(2018, 10, 17, 17, 30, 18)
    assert value.tzinfo is None
    start, end = business_date_utc_bounds(datetime(2024, 1, 1).date(), datetime(2024, 1, 2).date())
    assert start.isoformat() == "2023-12-31T18:30:00+00:00"
    assert end.isoformat() == "2024-01-01T18:30:00+00:00"
