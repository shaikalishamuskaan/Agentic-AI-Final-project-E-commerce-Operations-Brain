from datetime import date
from decimal import Decimal
from pathlib import Path

from conftest import session_for

from app.analytics.novamart import get_novamart_analytics
from app.ingestion.novamart_importer import load_novamart_dataset

DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "incoming" / "novamart-v1"


def test_novamart_analytics_match_independent_dataset_aggregates(auth_context) -> None:
    session = session_for(auth_context)
    try:
        load_novamart_dataset(session, DATA_ROOT)
        report = get_novamart_analytics(session)
        assert report["currency"] == "INR"
        assert report["business_timezone"] == "Asia/Kolkata"
        assert report["sales"]["total_orders"] == 120
        assert report["sales"]["paid_orders"] == 114
        assert Decimal(report["sales"]["gross_revenue"]) == Decimal("208763.80")
        assert Decimal(report["sales"]["successful_refunds"]) == Decimal("21346.20")
        assert Decimal(report["sales"]["net_revenue"]) == Decimal("187417.60")
        assert Decimal(report["sales"]["average_paid_order_value"]) == Decimal("1831.26")
        assert sum(
            (Decimal(item["revenue"]) for item in report["sales"]["paid_revenue_by_category"]),
            Decimal(0),
        ) == Decimal("208763.80")
        assert report["customer_experience"]["tickets"] == 18
        assert report["customer_experience"]["reviews"] == 30
        assert report["customer_experience"]["average_rating"] == 4.1
        assert report["experiments"]["outcome_metrics_available"] is False
        assert "does not prove" in report["marketing"]["limitation"]
    finally:
        session.rollback()
        session.close()


def test_novamart_analytics_use_half_open_india_business_date_bounds(auth_context) -> None:
    session = session_for(auth_context)
    try:
        load_novamart_dataset(session, DATA_ROOT)
        report = get_novamart_analytics(session, date(2026, 11, 5), date(2026, 11, 13))
        assert report["period_start"] == "2026-11-05"
        assert report["period_end_exclusive"] == "2026-11-13"
        assert report["payments"]["attempts"] == 14
        assert report["payments"]["failed_attempts"] == 7
        assert report["payments"]["failure_rate"] == "50.00"
    finally:
        session.rollback()
        session.close()


def test_novamart_analytics_returns_clear_no_data_shape(auth_context) -> None:
    session = session_for(auth_context)
    try:
        report = get_novamart_analytics(session)
        assert report["coverage"] == "NO_DATA"
        assert report["record_count"] == 0
    finally:
        session.close()
