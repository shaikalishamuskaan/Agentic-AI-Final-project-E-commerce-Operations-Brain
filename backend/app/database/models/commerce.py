"""Versioned source metadata and canonical commerce records."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class DatasetSource(Base):
    __tablename__ = "dataset_sources"

    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    publisher: Mapped[str] = mapped_column(String(200), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    license_name: Mapped[str] = mapped_column(String(200), nullable=False)
    license_url: Mapped[str] = mapped_column(Text, nullable=False)
    attribution_text: Mapped[str] = mapped_column(Text, nullable=False)
    use_restrictions: Mapped[str] = mapped_column(Text, nullable=False)
    geography: Mapped[str] = mapped_column(String(120), nullable=False)
    currency: Mapped[str | None] = mapped_column(String(3))
    source_timezone: Mapped[str] = mapped_column(String(80), nullable=False)
    date_coverage: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_source_id", "version_label", name="uq_dataset_version_label"),
        Index("ix_dataset_versions_source_retrieved", "dataset_source_id", "retrieved_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("dataset_sources.source_id", ondelete="RESTRICT"), nullable=False
    )
    version_label: Mapped[str] = mapped_column(String(32), nullable=False)
    file_manifest: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False)
    date_coverage: Mapped[dict[str, object] | None] = mapped_column(JSON)
    schema_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class IngestionBatch(Base):
    __tablename__ = "ingestion_batches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('STAGED', 'STAGED_WITH_REJECTIONS', 'LOADED')",
            name="ck_ingestion_batches_status",
        ),
        CheckConstraint("rows_read = rows_accepted + rows_rejected", name="ck_batch_row_counts"),
        Index("ix_ingestion_batches_status_started", "status", "started_at"),
    )

    batch_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    rows_read: Mapped[int] = mapped_column(Integer, nullable=False)
    rows_accepted: Mapped[int] = mapped_column(Integer, nullable=False)
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False)
    validation_summary: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    mapping_version: Mapped[str] = mapped_column(String(64), nullable=False)
    transform_version: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SourceEntityMap(Base):
    __tablename__ = "source_entity_maps"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id",
            "source_entity_type",
            "source_record_id",
            name="uq_source_entity_mapping",
        ),
        CheckConstraint(
            "review_status IN ('APPROVED', 'REVIEW_REQUIRED')",
            name="ck_source_entity_map_review_status",
        ),
        Index("ix_source_entity_maps_canonical", "canonical_entity_type", "canonical_entity_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("dataset_sources.source_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    source_entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    canonical_entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    canonical_entity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    mapping_method: Mapped[str] = mapped_column(String(40), nullable=False)
    mapping_version: Mapped[str] = mapped_column(String(64), nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False)


class _HistoricalRecord:
    id: Mapped[UUID]
    dataset_source_id: Mapped[str]
    dataset_version_id: Mapped[UUID]
    ingestion_batch_id: Mapped[str]
    source_record_id: Mapped[str]
    record_origin: Mapped[str]
    simulation_run_id: Mapped[UUID | None]


class Customer(Base, _HistoricalRecord):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_id", name="uq_customer_source_record"
        ),
        CheckConstraint(
            "record_origin IN ('HISTORICAL', 'SIMULATED')",
            name="ck_customers_record_origin",
        ),
        CheckConstraint(
            "(record_origin = 'HISTORICAL' AND simulation_run_id IS NULL) OR "
            "(record_origin = 'SIMULATED' AND simulation_run_id IS NOT NULL)",
            name="ck_customers_origin_run",
        ),
        Index("ix_customers_provenance", "dataset_source_id", "dataset_version_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("dataset_sources.source_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    ingestion_batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ingestion_batches.batch_id", ondelete="RESTRICT"), nullable=False
    )
    source_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    record_origin: Mapped[str] = mapped_column(String(20), nullable=False, default="HISTORICAL")
    simulation_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))


class Seller(Base, _HistoricalRecord):
    __tablename__ = "sellers"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", "source_record_id", name="uq_seller_source_record"),
        CheckConstraint(
            "record_origin IN ('HISTORICAL', 'SIMULATED')", name="ck_sellers_record_origin"
        ),
        CheckConstraint(
            "(record_origin = 'HISTORICAL' AND simulation_run_id IS NULL) OR "
            "(record_origin = 'SIMULATED' AND simulation_run_id IS NOT NULL)",
            name="ck_sellers_origin_run",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("dataset_sources.source_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    ingestion_batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ingestion_batches.batch_id", ondelete="RESTRICT"), nullable=False
    )
    source_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    record_origin: Mapped[str] = mapped_column(String(20), nullable=False, default="HISTORICAL")
    simulation_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    state: Mapped[str | None] = mapped_column(String(8))


class Product(Base, _HistoricalRecord):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", "source_record_id", name="uq_product_source_record"),
        CheckConstraint(
            "record_origin IN ('HISTORICAL', 'SIMULATED')", name="ck_products_record_origin"
        ),
        CheckConstraint(
            "(record_origin = 'HISTORICAL' AND simulation_run_id IS NULL) OR "
            "(record_origin = 'SIMULATED' AND simulation_run_id IS NOT NULL)",
            name="ck_products_origin_run",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("dataset_sources.source_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    ingestion_batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ingestion_batches.batch_id", ondelete="RESTRICT"), nullable=False
    )
    source_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    record_origin: Mapped[str] = mapped_column(String(20), nullable=False, default="HISTORICAL")
    simulation_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    category_name_source: Mapped[str | None] = mapped_column(String(120))
    category_name_english: Mapped[str | None] = mapped_column(String(120))
    name_length: Mapped[int | None] = mapped_column(Integer)
    description_length: Mapped[int | None] = mapped_column(Integer)
    photos_qty: Mapped[int | None] = mapped_column(Integer)
    weight_g: Mapped[int | None] = mapped_column(Integer)
    length_cm: Mapped[int | None] = mapped_column(Integer)
    height_cm: Mapped[int | None] = mapped_column(Integer)
    width_cm: Mapped[int | None] = mapped_column(Integer)


class Order(Base, _HistoricalRecord):
    __tablename__ = "commerce_orders"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", "source_record_id", name="uq_order_source_record"),
        CheckConstraint(
            "status IN ('delivered', 'invoiced', 'shipped', 'processing', 'unavailable', "
            "'canceled', 'created', 'approved')",
            name="ck_commerce_orders_status",
        ),
        CheckConstraint(
            "record_origin IN ('HISTORICAL', 'SIMULATED')", name="ck_commerce_orders_record_origin"
        ),
        CheckConstraint(
            "(record_origin = 'HISTORICAL' AND simulation_run_id IS NULL) OR "
            "(record_origin = 'SIMULATED' AND simulation_run_id IS NOT NULL)",
            name="ck_commerce_orders_origin_run",
        ),
        Index("ix_commerce_orders_purchase_origin", "purchase_at", "record_origin"),
        Index("ix_commerce_orders_customer", "customer_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("dataset_sources.source_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    ingestion_batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ingestion_batches.batch_id", ondelete="RESTRICT"), nullable=False
    )
    source_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    record_origin: Mapped[str] = mapped_column(String(20), nullable=False, default="HISTORICAL")
    simulation_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    customer_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    purchase_at: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    delivered_carrier_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    delivered_customer_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    estimated_delivery_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))


class OrderItem(Base, _HistoricalRecord):
    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint(
            "dataset_version_id", "source_record_id", name="uq_order_item_source_record"
        ),
        CheckConstraint(
            "price >= 0 AND freight_value >= 0", name="ck_order_items_money_nonnegative"
        ),
        CheckConstraint("length(currency) = 3", name="ck_order_items_currency_iso_length"),
        CheckConstraint(
            "record_origin IN ('HISTORICAL', 'SIMULATED')", name="ck_order_items_record_origin"
        ),
        CheckConstraint(
            "(record_origin = 'HISTORICAL' AND simulation_run_id IS NULL) OR "
            "(record_origin = 'SIMULATED' AND simulation_run_id IS NOT NULL)",
            name="ck_order_items_origin_run",
        ),
        Index("ix_order_items_product", "product_id"),
        Index("ix_order_items_order", "order_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("dataset_sources.source_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    ingestion_batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ingestion_batches.batch_id", ondelete="RESTRICT"), nullable=False
    )
    source_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    record_origin: Mapped[str] = mapped_column(String(20), nullable=False, default="HISTORICAL")
    simulation_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("commerce_orders.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    seller_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sellers.id", ondelete="RESTRICT"), nullable=False
    )
    source_order_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_item_number: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    freight_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)


class Payment(Base, _HistoricalRecord):
    __tablename__ = "commerce_payments"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", "source_record_id", name="uq_payment_source_record"),
        CheckConstraint("payment_value >= 0", name="ck_commerce_payments_value_nonnegative"),
        CheckConstraint(
            "payment_installments >= 0", name="ck_commerce_payments_installments_nonnegative"
        ),
        CheckConstraint("length(currency) = 3", name="ck_commerce_payments_currency_iso_length"),
        CheckConstraint(
            "record_origin IN ('HISTORICAL', 'SIMULATED')",
            name="ck_commerce_payments_record_origin",
        ),
        CheckConstraint(
            "(record_origin = 'HISTORICAL' AND simulation_run_id IS NULL) OR "
            "(record_origin = 'SIMULATED' AND simulation_run_id IS NOT NULL)",
            name="ck_commerce_payments_origin_run",
        ),
        Index("ix_commerce_payments_order", "order_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("dataset_sources.source_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    ingestion_batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ingestion_batches.batch_id", ondelete="RESTRICT"), nullable=False
    )
    source_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    record_origin: Mapped[str] = mapped_column(String(20), nullable=False, default="HISTORICAL")
    simulation_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("commerce_orders.id", ondelete="RESTRICT"), nullable=False
    )
    source_order_id: Mapped[str] = mapped_column(String(64), nullable=False)
    payment_sequential: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_type: Mapped[str] = mapped_column(String(40), nullable=False)
    payment_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_installments: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)


class Review(Base, _HistoricalRecord):
    __tablename__ = "commerce_reviews"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", "source_record_id", name="uq_review_source_record"),
        CheckConstraint("review_score BETWEEN 1 AND 5", name="ck_commerce_reviews_score_range"),
        CheckConstraint(
            "record_origin IN ('HISTORICAL', 'SIMULATED')", name="ck_commerce_reviews_record_origin"
        ),
        CheckConstraint(
            "(record_origin = 'HISTORICAL' AND simulation_run_id IS NULL) OR "
            "(record_origin = 'SIMULATED' AND simulation_run_id IS NOT NULL)",
            name="ck_commerce_reviews_origin_run",
        ),
        Index("ix_commerce_reviews_order", "order_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    dataset_source_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("dataset_sources.source_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    ingestion_batch_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ingestion_batches.batch_id", ondelete="RESTRICT"), nullable=False
    )
    source_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    record_origin: Mapped[str] = mapped_column(String(20), nullable=False, default="HISTORICAL")
    simulation_run_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("commerce_orders.id", ondelete="RESTRICT"), nullable=False
    )
    source_order_id: Mapped[str] = mapped_column(String(64), nullable=False)
    review_score: Mapped[int] = mapped_column(Integer, nullable=False)
    review_creation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    review_answer_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
