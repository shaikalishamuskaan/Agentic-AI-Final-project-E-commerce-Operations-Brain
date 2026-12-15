# ruff: noqa: E501
# ruff: noqa: E501
"""Create normalized NovaMart v1 source tables.

Revision ID: 6a1f2b3c4d5e
Revises: 3e6b8c9d1a20
"""

from collections.abc import Sequence

from alembic import op

revision: str = "6a1f2b3c4d5e"
down_revision: str | Sequence[str] | None = "3e6b8c9d1a20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE novamart_stores (
	name VARCHAR(160) NOT NULL, 
	timezone VARCHAR(80) NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.execute("""
CREATE TABLE novamart_campaigns (
	store_id VARCHAR(36) NOT NULL, 
	name VARCHAR(160) NOT NULL, 
	channel VARCHAR(80) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	start_date TIMESTAMP WITH TIME ZONE NOT NULL, 
	end_date TIMESTAMP WITH TIME ZONE NOT NULL, 
	budget NUMERIC(14, 2) NOT NULL, 
	target_roas NUMERIC(10, 4) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_novamart_campaign_budget_nonnegative CHECK (budget >= 0), 
	CONSTRAINT ck_novamart_campaign_target_roas_nonnegative CHECK (target_roas >= 0), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_campaigns_store_period',
        'novamart_campaigns',
        ['store_id', 'start_date'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_categories (
	store_id VARCHAR(36) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_categories_store',
        'novamart_categories',
        ['store_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_customers (
	store_id VARCHAR(36) NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	name VARCHAR(160) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_customers_store',
        'novamart_customers',
        ['store_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_experiments (
	store_id VARCHAR(36) NOT NULL, 
	name VARCHAR(160) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	start_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	end_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_experiments_store_period',
        'novamart_experiments',
        ['store_id', 'start_at'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_suppliers (
	store_id VARCHAR(36) NOT NULL, 
	name VARCHAR(160) NOT NULL, 
	lead_time_days INTEGER NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_suppliers_store',
        'novamart_suppliers',
        ['store_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_warehouses (
	store_id VARCHAR(36) NOT NULL, 
	name VARCHAR(160) NOT NULL, 
	location VARCHAR(160) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_warehouses_store',
        'novamart_warehouses',
        ['store_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_campaign_metrics (
	campaign_id VARCHAR(36) NOT NULL, 
	metric_date DATE NOT NULL, 
	spend NUMERIC(14, 2) NOT NULL, 
	impressions INTEGER NOT NULL, 
	clicks INTEGER NOT NULL, 
	conversions INTEGER NOT NULL, 
	attributed_revenue NUMERIC(14, 2) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_novamart_campaign_metric_day UNIQUE (campaign_id, metric_date), 
	CONSTRAINT ck_novamart_campaign_metric_spend_nonnegative CHECK (spend >= 0), 
	CONSTRAINT ck_novamart_campaign_metric_impressions_nonnegative CHECK (impressions >= 0), 
	CONSTRAINT ck_novamart_campaign_metric_clicks_nonnegative CHECK (clicks >= 0), 
	CONSTRAINT ck_novamart_campaign_metric_conversions_nonnegative CHECK (conversions >= 0), 
	CONSTRAINT ck_novamart_campaign_metric_revenue_nonnegative CHECK (attributed_revenue >= 0), 
	FOREIGN KEY(campaign_id) REFERENCES novamart_campaigns (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_campaign_metrics_date',
        'novamart_campaign_metrics',
        ['metric_date'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_experiment_variants (
	experiment_id VARCHAR(36) NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	traffic_percentage NUMERIC(5, 2) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_novamart_variant_traffic_range CHECK (traffic_percentage >= 0 AND traffic_percentage <= 100), 
	FOREIGN KEY(experiment_id) REFERENCES novamart_experiments (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_experiment_variants_experiment',
        'novamart_experiment_variants',
        ['experiment_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_products (
	store_id VARCHAR(36) NOT NULL, 
	category_id VARCHAR(36) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	sku VARCHAR(80) NOT NULL, 
	price NUMERIC(14, 2) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_novamart_product_price_nonnegative CHECK (price >= 0), 
	CONSTRAINT uq_novamart_product_store_sku UNIQUE (store_id, sku), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(category_id) REFERENCES novamart_categories (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_products_category',
        'novamart_products',
        ['category_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_promotions (
	store_id VARCHAR(36) NOT NULL, 
	code VARCHAR(80) NOT NULL, 
	discount_type VARCHAR(32) NOT NULL, 
	discount_value NUMERIC(14, 2) NOT NULL, 
	start_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	end_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	campaign_id VARCHAR(36), 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_novamart_promotion_store_code UNIQUE (store_id, code), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(campaign_id) REFERENCES novamart_campaigns (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_promotions_campaign',
        'novamart_promotions',
        ['campaign_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_purchase_orders (
	store_id VARCHAR(36) NOT NULL, 
	supplier_id VARCHAR(36) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	expected_delivery TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	received_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(supplier_id) REFERENCES novamart_suppliers (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_purchase_orders_store_expected',
        'novamart_purchase_orders',
        ['store_id', 'expected_delivery'],
        unique=False,
    )
    op.create_index(
        'ix_novamart_purchase_orders_supplier',
        'novamart_purchase_orders',
        ['supplier_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_inventory (
	product_id VARCHAR(36) NOT NULL, 
	warehouse_id VARCHAR(36) NOT NULL, 
	quantity_on_hand INTEGER NOT NULL, 
	reorder_level INTEGER NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_novamart_inventory_product_warehouse UNIQUE (product_id, warehouse_id), 
	CONSTRAINT ck_novamart_inventory_quantity_nonnegative CHECK (quantity_on_hand >= 0), 
	CONSTRAINT ck_novamart_inventory_reorder_nonnegative CHECK (reorder_level >= 0), 
	FOREIGN KEY(product_id) REFERENCES novamart_products (id) ON DELETE RESTRICT, 
	FOREIGN KEY(warehouse_id) REFERENCES novamart_warehouses (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_inventory_warehouse',
        'novamart_inventory',
        ['warehouse_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_orders (
	store_id VARCHAR(36) NOT NULL, 
	customer_id VARCHAR(36) NOT NULL, 
	order_number VARCHAR(80) NOT NULL, 
	status VARCHAR(40) NOT NULL, 
	total_amount NUMERIC(14, 2) NOT NULL, 
	ordered_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	promotion_id VARCHAR(36), 
	campaign_id VARCHAR(36), 
	discount_amount NUMERIC(14, 2) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_novamart_order_total_nonnegative CHECK (total_amount >= 0), 
	CONSTRAINT ck_novamart_order_discount_nonnegative CHECK (discount_amount >= 0), 
	CONSTRAINT uq_novamart_order_store_number UNIQUE (store_id, order_number), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(customer_id) REFERENCES novamart_customers (id) ON DELETE RESTRICT, 
	FOREIGN KEY(promotion_id) REFERENCES novamart_promotions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(campaign_id) REFERENCES novamart_campaigns (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_orders_customer',
        'novamart_orders',
        ['customer_id'],
        unique=False,
    )
    op.create_index(
        'ix_novamart_orders_store_ordered_at',
        'novamart_orders',
        ['store_id', 'ordered_at'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_purchase_order_items (
	purchase_order_id VARCHAR(36) NOT NULL, 
	product_id VARCHAR(36) NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit_cost NUMERIC(14, 2) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_novamart_po_item_quantity_positive CHECK (quantity > 0), 
	CONSTRAINT ck_novamart_po_item_cost_nonnegative CHECK (unit_cost >= 0), 
	FOREIGN KEY(purchase_order_id) REFERENCES novamart_purchase_orders (id) ON DELETE RESTRICT, 
	FOREIGN KEY(product_id) REFERENCES novamart_products (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_purchase_order_items_product',
        'novamart_purchase_order_items',
        ['product_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_reviews (
	store_id VARCHAR(36) NOT NULL, 
	customer_id VARCHAR(36) NOT NULL, 
	product_id VARCHAR(36) NOT NULL, 
	rating INTEGER NOT NULL, 
	review_text TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_novamart_review_rating_range CHECK (rating >= 1 AND rating <= 5), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(customer_id) REFERENCES novamart_customers (id) ON DELETE RESTRICT, 
	FOREIGN KEY(product_id) REFERENCES novamart_products (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_reviews_customer',
        'novamart_reviews',
        ['customer_id'],
        unique=False,
    )
    op.create_index(
        'ix_novamart_reviews_product_date',
        'novamart_reviews',
        ['product_id', 'created_at'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_inventory_movements (
	inventory_id VARCHAR(36) NOT NULL, 
	movement_type VARCHAR(48) NOT NULL, 
	quantity INTEGER NOT NULL, 
	reference_type VARCHAR(48) NOT NULL, 
	reference_id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(inventory_id) REFERENCES novamart_inventory (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_inventory_movements_inventory_time',
        'novamart_inventory_movements',
        ['inventory_id', 'created_at'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_order_items (
	order_id VARCHAR(36) NOT NULL, 
	product_id VARCHAR(36) NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit_price NUMERIC(14, 2) NOT NULL, 
	line_total NUMERIC(14, 2) NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_novamart_order_item_quantity_positive CHECK (quantity > 0), 
	CONSTRAINT ck_novamart_order_item_price_nonnegative CHECK (unit_price >= 0), 
	CONSTRAINT ck_novamart_order_item_total_nonnegative CHECK (line_total >= 0), 
	FOREIGN KEY(order_id) REFERENCES novamart_orders (id) ON DELETE RESTRICT, 
	FOREIGN KEY(product_id) REFERENCES novamart_products (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_order_items_order',
        'novamart_order_items',
        ['order_id'],
        unique=False,
    )
    op.create_index(
        'ix_novamart_order_items_product',
        'novamart_order_items',
        ['product_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_payments (
	order_id VARCHAR(36) NOT NULL, 
	payment_method VARCHAR(48) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	amount NUMERIC(14, 2) NOT NULL, 
	paid_at TIMESTAMP WITH TIME ZONE, 
	attempted_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	failure_reason VARCHAR(120), 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_novamart_payment_amount_nonnegative CHECK (amount >= 0), 
	FOREIGN KEY(order_id) REFERENCES novamart_orders (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_payments_attempted',
        'novamart_payments',
        ['attempted_at'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_refunds (
	order_id VARCHAR(36) NOT NULL, 
	customer_id VARCHAR(36) NOT NULL, 
	amount NUMERIC(14, 2) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	reason VARCHAR(160) NOT NULL, 
	processed_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_novamart_refund_amount_nonnegative CHECK (amount >= 0), 
	FOREIGN KEY(order_id) REFERENCES novamart_orders (id) ON DELETE RESTRICT, 
	FOREIGN KEY(customer_id) REFERENCES novamart_customers (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_refunds_order',
        'novamart_refunds',
        ['order_id'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_support_tickets (
	store_id VARCHAR(36) NOT NULL, 
	customer_id VARCHAR(36) NOT NULL, 
	order_id VARCHAR(36) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	priority VARCHAR(32) NOT NULL, 
	subject VARCHAR(240) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	resolved_at TIMESTAMP WITH TIME ZONE, 
	category VARCHAR(80) NOT NULL, 
	product_id VARCHAR(36), 
	satisfaction_rating INTEGER, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_novamart_ticket_satisfaction_range CHECK (satisfaction_rating IS NULL OR (satisfaction_rating >= 1 AND satisfaction_rating <= 5)), 
	FOREIGN KEY(store_id) REFERENCES novamart_stores (id) ON DELETE RESTRICT, 
	FOREIGN KEY(customer_id) REFERENCES novamart_customers (id) ON DELETE RESTRICT, 
	FOREIGN KEY(order_id) REFERENCES novamart_orders (id) ON DELETE RESTRICT, 
	FOREIGN KEY(product_id) REFERENCES novamart_products (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_support_tickets_product',
        'novamart_support_tickets',
        ['product_id'],
        unique=False,
    )
    op.create_index(
        'ix_novamart_support_tickets_store_date',
        'novamart_support_tickets',
        ['store_id', 'created_at'],
        unique=False,
    )
    op.execute("""
CREATE TABLE novamart_ticket_messages (
	ticket_id VARCHAR(36) NOT NULL, 
	sender_type VARCHAR(32) NOT NULL, 
	message TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	id VARCHAR(36) NOT NULL, 
	dataset_version_id UUID NOT NULL, 
	ingestion_batch_id VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ticket_id) REFERENCES novamart_support_tickets (id) ON DELETE RESTRICT, 
	FOREIGN KEY(dataset_version_id) REFERENCES dataset_versions (id) ON DELETE RESTRICT, 
	FOREIGN KEY(ingestion_batch_id) REFERENCES ingestion_batches (batch_id) ON DELETE RESTRICT
)
    """)
    op.create_index(
        'ix_novamart_ticket_messages_ticket_time',
        'novamart_ticket_messages',
        ['ticket_id', 'created_at'],
        unique=False,
    )

def downgrade() -> None:
    op.drop_table('novamart_ticket_messages')
    op.drop_table('novamart_support_tickets')
    op.drop_table('novamart_refunds')
    op.drop_table('novamart_payments')
    op.drop_table('novamart_order_items')
    op.drop_table('novamart_inventory_movements')
    op.drop_table('novamart_reviews')
    op.drop_table('novamart_purchase_order_items')
    op.drop_table('novamart_orders')
    op.drop_table('novamart_inventory')
    op.drop_table('novamart_purchase_orders')
    op.drop_table('novamart_promotions')
    op.drop_table('novamart_products')
    op.drop_table('novamart_experiment_variants')
    op.drop_table('novamart_campaign_metrics')
    op.drop_table('novamart_warehouses')
    op.drop_table('novamart_suppliers')
    op.drop_table('novamart_experiments')
    op.drop_table('novamart_customers')
    op.drop_table('novamart_categories')
    op.drop_table('novamart_campaigns')
    op.drop_table('novamart_stores')
