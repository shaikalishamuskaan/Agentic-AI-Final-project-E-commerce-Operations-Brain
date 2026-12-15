"""Normalized relational tables for the NovaMart v1 source dataset."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class NovaMartRecord:
    """Common source provenance for a row imported from a versioned CSV table."""

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="RESTRICT"), nullable=False
    )
    ingestion_batch_id: Mapped[str] = mapped_column(
        ForeignKey("ingestion_batches.batch_id", ondelete="RESTRICT"), nullable=False
    )


class NovaMartStore(Base, NovaMartRecord):
    __tablename__ = "novamart_stores"

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    timezone: Mapped[str] = mapped_column(String(80), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NovaMartCategory(Base, NovaMartRecord):
    __tablename__ = "novamart_categories"
    __table_args__ = (Index("ix_novamart_categories_store", "store_id"),)

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)


class NovaMartCustomer(Base, NovaMartRecord):
    __tablename__ = "novamart_customers"
    __table_args__ = (Index("ix_novamart_customers_store", "store_id"),)

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NovaMartExperiment(Base, NovaMartRecord):
    __tablename__ = "novamart_experiments"
    __table_args__ = (Index("ix_novamart_experiments_store_period", "store_id", "start_at"),)

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NovaMartSupplier(Base, NovaMartRecord):
    __tablename__ = "novamart_suppliers"
    __table_args__ = (Index("ix_novamart_suppliers_store", "store_id"),)

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False)


class NovaMartWarehouse(Base, NovaMartRecord):
    __tablename__ = "novamart_warehouses"
    __table_args__ = (Index("ix_novamart_warehouses_store", "store_id"),)

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    location: Mapped[str] = mapped_column(String(160), nullable=False)


class NovaMartCampaign(Base, NovaMartRecord):
    __tablename__ = "novamart_campaigns"
    __table_args__ = (
        CheckConstraint("budget >= 0", name="ck_novamart_campaign_budget_nonnegative"),
        CheckConstraint("target_roas >= 0", name="ck_novamart_campaign_target_roas_nonnegative"),
        Index("ix_novamart_campaigns_store_period", "store_id", "start_date"),
    )

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    channel: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    start_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    budget: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    target_roas: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)


class NovaMartProduct(Base, NovaMartRecord):
    __tablename__ = "novamart_products"
    __table_args__ = (
        CheckConstraint("price >= 0", name="ck_novamart_product_price_nonnegative"),
        UniqueConstraint("store_id", "sku", name="uq_novamart_product_store_sku"),
        Index("ix_novamart_products_category", "category_id"),
    )

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    category_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_categories.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    sku: Mapped[str] = mapped_column(String(80), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False)


class NovaMartPromotion(Base, NovaMartRecord):
    __tablename__ = "novamart_promotions"
    __table_args__ = (
        UniqueConstraint("store_id", "code", name="uq_novamart_promotion_store_code"),
        Index("ix_novamart_promotions_campaign", "campaign_id"),
    )

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    discount_type: Mapped[str] = mapped_column(String(32), nullable=False)
    discount_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    campaign_id: Mapped[str | None] = mapped_column(
        ForeignKey("novamart_campaigns.id", ondelete="RESTRICT")
    )


class NovaMartOrder(Base, NovaMartRecord):
    __tablename__ = "novamart_orders"
    __table_args__ = (
        CheckConstraint("total_amount >= 0", name="ck_novamart_order_total_nonnegative"),
        CheckConstraint("discount_amount >= 0", name="ck_novamart_order_discount_nonnegative"),
        UniqueConstraint("store_id", "order_number", name="uq_novamart_order_store_number"),
        Index("ix_novamart_orders_store_ordered_at", "store_id", "ordered_at"),
        Index("ix_novamart_orders_customer", "customer_id"),
    )

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_customers.id", ondelete="RESTRICT"), nullable=False
    )
    order_number: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    ordered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    promotion_id: Mapped[str | None] = mapped_column(
        ForeignKey("novamart_promotions.id", ondelete="RESTRICT")
    )
    campaign_id: Mapped[str | None] = mapped_column(
        ForeignKey("novamart_campaigns.id", ondelete="RESTRICT")
    )
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)


class NovaMartOrderItem(Base, NovaMartRecord):
    __tablename__ = "novamart_order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_novamart_order_item_quantity_positive"),
        CheckConstraint("unit_price >= 0", name="ck_novamart_order_item_price_nonnegative"),
        CheckConstraint("line_total >= 0", name="ck_novamart_order_item_total_nonnegative"),
        Index("ix_novamart_order_items_order", "order_id"),
        Index("ix_novamart_order_items_product", "product_id"),
    )

    order_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_orders.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)


class NovaMartPayment(Base, NovaMartRecord):
    __tablename__ = "novamart_payments"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_novamart_payment_amount_nonnegative"),
        Index("ix_novamart_payments_attempted", "attempted_at"),
    )

    order_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_orders.id", ondelete="RESTRICT"), nullable=False
    )
    payment_method: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(120))


class NovaMartRefund(Base, NovaMartRecord):
    __tablename__ = "novamart_refunds"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="ck_novamart_refund_amount_nonnegative"),
        Index("ix_novamart_refunds_order", "order_id"),
    )

    order_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_orders.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_customers.id", ondelete="RESTRICT"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(160), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NovaMartInventory(Base, NovaMartRecord):
    __tablename__ = "novamart_inventory"
    __table_args__ = (
        UniqueConstraint(
            "product_id", "warehouse_id", name="uq_novamart_inventory_product_warehouse"
        ),
        CheckConstraint("quantity_on_hand >= 0", name="ck_novamart_inventory_quantity_nonnegative"),
        CheckConstraint("reorder_level >= 0", name="ck_novamart_inventory_reorder_nonnegative"),
        Index("ix_novamart_inventory_warehouse", "warehouse_id"),
    )

    product_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_products.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    quantity_on_hand: Mapped[int] = mapped_column(Integer, nullable=False)
    reorder_level: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NovaMartPurchaseOrder(Base, NovaMartRecord):
    __tablename__ = "novamart_purchase_orders"
    __table_args__ = (
        Index("ix_novamart_purchase_orders_store_expected", "store_id", "expected_delivery"),
        Index("ix_novamart_purchase_orders_supplier", "supplier_id"),
    )

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    supplier_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    expected_delivery: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NovaMartPurchaseOrderItem(Base, NovaMartRecord):
    __tablename__ = "novamart_purchase_order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_novamart_po_item_quantity_positive"),
        CheckConstraint("unit_cost >= 0", name="ck_novamart_po_item_cost_nonnegative"),
        Index("ix_novamart_purchase_order_items_product", "product_id"),
    )

    purchase_order_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_purchase_orders.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)


class NovaMartCampaignMetric(Base, NovaMartRecord):
    __tablename__ = "novamart_campaign_metrics"
    __table_args__ = (
        UniqueConstraint("campaign_id", "metric_date", name="uq_novamart_campaign_metric_day"),
        CheckConstraint("spend >= 0", name="ck_novamart_campaign_metric_spend_nonnegative"),
        CheckConstraint(
            "impressions >= 0", name="ck_novamart_campaign_metric_impressions_nonnegative"
        ),
        CheckConstraint("clicks >= 0", name="ck_novamart_campaign_metric_clicks_nonnegative"),
        CheckConstraint(
            "conversions >= 0", name="ck_novamart_campaign_metric_conversions_nonnegative"
        ),
        CheckConstraint(
            "attributed_revenue >= 0", name="ck_novamart_campaign_metric_revenue_nonnegative"
        ),
        Index("ix_novamart_campaign_metrics_date", "metric_date"),
    )

    campaign_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_campaigns.id", ondelete="RESTRICT"), nullable=False
    )
    metric_date: Mapped[date] = mapped_column(Date, nullable=False)
    spend: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    impressions: Mapped[int] = mapped_column(Integer, nullable=False)
    clicks: Mapped[int] = mapped_column(Integer, nullable=False)
    conversions: Mapped[int] = mapped_column(Integer, nullable=False)
    attributed_revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)


class NovaMartExperimentVariant(Base, NovaMartRecord):
    __tablename__ = "novamart_experiment_variants"
    __table_args__ = (
        CheckConstraint(
            "traffic_percentage >= 0 AND traffic_percentage <= 100",
            name="ck_novamart_variant_traffic_range",
        ),
        Index("ix_novamart_experiment_variants_experiment", "experiment_id"),
    )

    experiment_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_experiments.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    traffic_percentage: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)


class NovaMartReview(Base, NovaMartRecord):
    __tablename__ = "novamart_reviews"
    __table_args__ = (
        CheckConstraint("rating >= 1 AND rating <= 5", name="ck_novamart_review_rating_range"),
        Index("ix_novamart_reviews_product_date", "product_id", "created_at"),
        Index("ix_novamart_reviews_customer", "customer_id"),
    )

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_customers.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_products.id", ondelete="RESTRICT"), nullable=False
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    review_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NovaMartSupportTicket(Base, NovaMartRecord):
    __tablename__ = "novamart_support_tickets"
    __table_args__ = (
        CheckConstraint(
            "satisfaction_rating IS NULL OR "
            "(satisfaction_rating >= 1 AND satisfaction_rating <= 5)",
            name="ck_novamart_ticket_satisfaction_range",
        ),
        Index("ix_novamart_support_tickets_store_date", "store_id", "created_at"),
        Index("ix_novamart_support_tickets_product", "product_id"),
    )

    store_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_stores.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_customers.id", ondelete="RESTRICT"), nullable=False
    )
    order_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_orders.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    priority: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str] = mapped_column(String(240), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    product_id: Mapped[str | None] = mapped_column(
        ForeignKey("novamart_products.id", ondelete="RESTRICT")
    )
    satisfaction_rating: Mapped[int | None] = mapped_column(Integer)


class NovaMartTicketMessage(Base, NovaMartRecord):
    __tablename__ = "novamart_ticket_messages"
    __table_args__ = (Index("ix_novamart_ticket_messages_ticket_time", "ticket_id", "created_at"),)

    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_support_tickets.id", ondelete="RESTRICT"), nullable=False
    )
    sender_type: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NovaMartInventoryMovement(Base, NovaMartRecord):
    __tablename__ = "novamart_inventory_movements"
    __table_args__ = (
        Index("ix_novamart_inventory_movements_inventory_time", "inventory_id", "created_at"),
    )

    inventory_id: Mapped[str] = mapped_column(
        ForeignKey("novamart_inventory.id", ondelete="RESTRICT"), nullable=False
    )
    movement_type: Mapped[str] = mapped_column(String(48), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_type: Mapped[str] = mapped_column(String(48), nullable=False)
    reference_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
