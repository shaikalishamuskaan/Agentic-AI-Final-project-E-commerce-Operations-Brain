from sqlalchemy import Numeric, String

from app.database.base import Base
from app.database.models import novamart


def test_normalized_novamart_schema_covers_every_source_table() -> None:
    tables = {
        name.removeprefix("novamart_")
        for name in Base.metadata.tables
        if name.startswith("novamart_")
    }
    assert tables == {
        "stores",
        "categories",
        "products",
        "customers",
        "orders",
        "order_items",
        "payments",
        "refunds",
        "warehouses",
        "inventory",
        "inventory_movements",
        "suppliers",
        "purchase_orders",
        "purchase_order_items",
        "campaigns",
        "campaign_metrics",
        "promotions",
        "experiments",
        "experiment_variants",
        "support_tickets",
        "ticket_messages",
        "reviews",
    }


def test_novamart_source_ids_and_provenance_are_preserved() -> None:
    for name, table in Base.metadata.tables.items():
        if not name.startswith("novamart_"):
            continue
        assert isinstance(table.c.id.type, String)
        assert table.c.id.type.length == 36
        assert table.c.dataset_version_id.foreign_keys
        assert table.c.ingestion_batch_id.foreign_keys


def test_novamart_money_uses_fixed_precision_decimal_columns() -> None:
    money_columns = (
        (novamart.NovaMartOrder, "total_amount"),
        (novamart.NovaMartOrder, "discount_amount"),
        (novamart.NovaMartOrderItem, "unit_price"),
        (novamart.NovaMartOrderItem, "line_total"),
        (novamart.NovaMartPayment, "amount"),
        (novamart.NovaMartRefund, "amount"),
        (novamart.NovaMartCampaignMetric, "spend"),
        (novamart.NovaMartCampaignMetric, "attributed_revenue"),
        (novamart.NovaMartPurchaseOrderItem, "unit_cost"),
    )
    for model, column_name in money_columns:
        column = model.__table__.c[column_name]
        assert isinstance(column.type, Numeric)
        assert column.type.scale == 2


def test_novamart_foreign_keys_cover_core_operational_relationships() -> None:
    expected = {
        "novamart_products": {"novamart_categories.id", "novamart_stores.id"},
        "novamart_orders": {
            "novamart_customers.id",
            "novamart_promotions.id",
            "novamart_campaigns.id",
        },
        "novamart_inventory": {"novamart_products.id", "novamart_warehouses.id"},
        "novamart_purchase_orders": {"novamart_suppliers.id", "novamart_stores.id"},
        "novamart_support_tickets": {
            "novamart_customers.id",
            "novamart_orders.id",
            "novamart_products.id",
        },
    }
    for table_name, targets in expected.items():
        actual = {
            next(iter(fk.column.table.name + "." + fk.column.name for fk in column.foreign_keys))
            for column in Base.metadata.tables[table_name].columns
            if column.foreign_keys
        }
        assert targets <= actual
