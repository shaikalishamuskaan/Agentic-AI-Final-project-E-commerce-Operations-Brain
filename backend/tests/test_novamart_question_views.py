import asyncio
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import distinct, func, select

from app.agents.contracts import InvestigationDomain, InvestigationRequest
from app.agents.graph import _domain_operation
from app.agents.novamart_tools import novamart_findings
from app.agents.planner import build_investigation_plan
from app.agents.tools import sales_findings
from app.analytics.novamart import get_novamart_analytics
from app.analytics.provenance import DataMode
from app.config import Settings
from app.database.models import (
    NovaMartCategory,
    NovaMartOrder,
    NovaMartOrderItem,
    NovaMartPayment,
    NovaMartProduct,
    NovaMartRefund,
)
from app.ingestion.novamart_importer import load_novamart_dataset

DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "incoming" / "novamart-v1"
PERIOD_START = date(2026, 9, 2)
PERIOD_END = date(2026, 12, 1)


def test_sales_questions_route_to_distinct_intents(auth_context) -> None:
    questions = {
        "Summarize my sales": "SALES_SUMMARY",
        "What are the total sales?": "TOTAL_SALES",
        "What are the categories in sales?": "CATEGORY_ANALYSIS",
        "What are top products?": "PRODUCT_RANKING",
        "Which products sold the highest quantities?": "PRODUCT_RANKING",
        "Which month had the highest delivered sales?": "SALES_TREND",
        "What is total revenue year wise?": "SALES_TREND",
        "How did delivered sales change between September and October?": "SALES_TREND",
        "How much was refunded?": "REFUND_ANALYSIS",
        "Which products have the highest refund amounts?": "REFUND_ANALYSIS",
        "Why did sales drop?": "CROSS_DOMAIN_ROOT_CAUSE",
        "Did campaign interruption affect sales performance?": "CROSS_DOMAIN_ROOT_CAUSE",
    }
    with auth_context.app.state.session_factory() as session:
        for question, expected in questions.items():
            plan = build_investigation_plan(
                session,
                InvestigationRequest(question=question),
                Settings(_env_file=None, app_env="test"),
            )
            assert plan.intent.value == expected, question
            assert InvestigationDomain.SALES in plan.selected_domains, question


def test_question_views_match_independent_sql_and_emit_requested_details(auth_context) -> None:
    with auth_context.app.state.session_factory.begin() as session:
        load_novamart_dataset(session, DATA_ROOT)

    with auth_context.app.state.session_factory() as session:
        report = get_novamart_analytics(session, PERIOD_START, PERIOD_END)
        allocated_lines = (
            select(
                NovaMartOrderItem.order_id.label("order_id"),
                NovaMartOrderItem.product_id.label("product_id"),
                NovaMartOrderItem.line_total.label("line_total"),
                NovaMartOrderItem.quantity.label("quantity"),
                NovaMartOrder.total_amount.label("order_total"),
                func.sum(NovaMartOrderItem.line_total)
                .over(partition_by=NovaMartOrder.id)
                .label("order_line_total"),
            )
            .join(NovaMartOrder, NovaMartOrder.id == NovaMartOrderItem.order_id)
            .where(NovaMartOrder.status == "delivered")
            .cte("allocated_lines")
        )
        discounted_line_amount = func.round(
            allocated_lines.c.line_total
            * allocated_lines.c.order_total
            / allocated_lines.c.order_line_total,
            2,
        )
        delivered_category_sql = session.execute(
            select(
                NovaMartCategory.name,
                func.sum(discounted_line_amount),
                func.count(distinct(NovaMartOrder.id)),
            )
            .join(NovaMartProduct, NovaMartProduct.category_id == NovaMartCategory.id)
            .join(allocated_lines, allocated_lines.c.product_id == NovaMartProduct.id)
            .join(NovaMartOrder, NovaMartOrder.id == allocated_lines.c.order_id)
            .group_by(NovaMartCategory.name)
            .order_by(func.sum(discounted_line_amount).desc(), NovaMartCategory.name)
        ).all()
        assert [row["category"] for row in report["sales"]["delivered_revenue_by_category"]] == [
            row[0] for row in delivered_category_sql
        ]
        assert [
            Decimal(row["revenue"]) for row in report["sales"]["delivered_revenue_by_category"]
        ] == [Decimal(row[1]) for row in delivered_category_sql]

        product_quantity_sql = session.execute(
            select(NovaMartProduct.id, func.sum(NovaMartOrderItem.quantity))
            .join(NovaMartOrderItem, NovaMartOrderItem.product_id == NovaMartProduct.id)
            .join(NovaMartOrder, NovaMartOrder.id == NovaMartOrderItem.order_id)
            .where(NovaMartOrder.status == "delivered")
            .group_by(NovaMartProduct.id)
        ).all()
        quantity_by_product = {row[0]: int(row[1]) for row in product_quantity_sql}
        product_rows = report["sales"]["delivered_revenue_by_product"]
        assert all(
            quantity_by_product[row["product_id"]] == row["quantity"] for row in product_rows
        )
        product_sales_sql = session.execute(
            select(
                NovaMartProduct.id,
                func.sum(discounted_line_amount),
                func.sum(allocated_lines.c.quantity),
                func.count(distinct(NovaMartOrder.id)),
            )
            .join(allocated_lines, allocated_lines.c.product_id == NovaMartProduct.id)
            .join(NovaMartOrder, NovaMartOrder.id == allocated_lines.c.order_id)
            .group_by(NovaMartProduct.id)
            .order_by(func.sum(discounted_line_amount).desc(), NovaMartProduct.id)
        ).all()
        product_sales = report["sales"]["delivered_revenue_by_product"]
        assert [row["product_id"] for row in product_sales] == [row[0] for row in product_sales_sql]
        assert [Decimal(row["revenue"]) for row in product_sales] == [
            Decimal(row[1]) for row in product_sales_sql
        ]

        monthly_sales_sql = session.execute(
            select(
                func.strftime("%Y-%m", NovaMartOrder.ordered_at),
                func.sum(discounted_line_amount),
                func.count(distinct(NovaMartOrder.id)),
            )
            .join(allocated_lines, allocated_lines.c.order_id == NovaMartOrder.id)
            .where(NovaMartOrder.status == "delivered")
            .group_by(func.strftime("%Y-%m", NovaMartOrder.ordered_at))
            .order_by(func.strftime("%Y-%m", NovaMartOrder.ordered_at))
        ).all()
        assert [row["month"] for row in report["sales"]["delivered_revenue_by_month"]] == [
            row[0] for row in monthly_sales_sql
        ]
        assert [
            Decimal(row["revenue"]) for row in report["sales"]["delivered_revenue_by_month"]
        ] == [Decimal(row[1]) for row in monthly_sales_sql]
        yearly_sales_sql = session.execute(
            select(
                func.strftime("%Y", NovaMartOrder.ordered_at),
                func.sum(discounted_line_amount),
                func.count(distinct(NovaMartOrder.id)),
            )
            .join(allocated_lines, allocated_lines.c.order_id == NovaMartOrder.id)
            .where(NovaMartOrder.status == "delivered")
            .group_by(func.strftime("%Y", NovaMartOrder.ordered_at))
            .order_by(func.strftime("%Y", NovaMartOrder.ordered_at))
        ).all()
        assert [row["year"] for row in report["sales"]["delivered_revenue_by_year"]] == [
            row[0] for row in yearly_sales_sql
        ]
        assert [
            Decimal(row["revenue"]) for row in report["sales"]["delivered_revenue_by_year"]
        ] == [Decimal(row[1]) for row in yearly_sales_sql]

        paid_sales_sql = session.scalar(
            select(func.sum(NovaMartPayment.amount)).where(NovaMartPayment.status == "successful")
        )
        refund_sql = session.scalar(
            select(func.sum(NovaMartRefund.amount)).where(NovaMartRefund.status == "successful")
        )
        delivered_orders_sql = session.scalar(
            select(func.count(NovaMartOrder.id)).where(NovaMartOrder.status == "delivered")
        )
        delivered_total_sql = session.scalar(
            select(func.sum(NovaMartOrder.total_amount)).where(NovaMartOrder.status == "delivered")
        )
        assert Decimal(report["sales"]["gross_revenue"]) == Decimal(paid_sales_sql)
        assert Decimal(report["sales"]["successful_refunds"]) == Decimal(refund_sql)
        assert report["sales"]["delivered_orders"] == delivered_orders_sql
        assert Decimal(report["sales"]["delivered_item_sales"]) == Decimal(delivered_total_sql)
        one_item_orders = (
            select(NovaMartOrderItem.order_id)
            .group_by(NovaMartOrderItem.order_id)
            .having(func.count(NovaMartOrderItem.id) == 1)
        )
        refund_products_sql = session.execute(
            select(
                NovaMartOrderItem.product_id,
                func.sum(NovaMartRefund.amount),
                func.count(NovaMartRefund.id),
            )
            .join(NovaMartRefund, NovaMartRefund.order_id == NovaMartOrderItem.order_id)
            .where(
                NovaMartRefund.status == "successful",
                NovaMartOrderItem.order_id.in_(one_item_orders),
            )
            .group_by(NovaMartOrderItem.product_id)
            .order_by(func.sum(NovaMartRefund.amount).desc(), NovaMartOrderItem.product_id)
        ).all()
        refund_products = report["sales"]["refunds_by_product"]
        assert [row["product_id"] for row in refund_products] == [
            row[0] for row in refund_products_sql
        ]
        assert [Decimal(row["refund_amount"]) for row in refund_products] == [
            Decimal(row[1]) for row in refund_products_sql
        ]

        questions = (
            "What are the categories in sales?",
            "Summarize my sales",
            "What are top products?",
            "How did delivered sales change in the available data "
            "and which categories contributed most?",
            "What are the total sales?",
            "Which month had the highest delivered sales?",
            "What is total revenue year wise?",
            "How did delivered sales change between September and October?",
            "Which category contributes the most to delivered sales?",
            "How much was refunded?",
            "Which products have the highest refund amounts?",
            "Which products sold the highest quantities?",
        )
        for question in questions:
            finding = novamart_findings(
                session,
                InvestigationRequest(
                    question=question,
                    start_date=PERIOD_START,
                    end_date_exclusive=PERIOD_END,
                ),
                InvestigationDomain.SALES,
            )[0]
            assert finding.evidence
            assert finding.statement
            assert (
                "sales" in finding.statement.casefold() or "refund" in finding.statement.casefold()
            )
            if "categories" in question:
                assert "delivered_category_sales" in {
                    metric.metric_name for metric in finding.metrics
                }
            if "top products" in question:
                assert "delivered_product_sales" in {
                    metric.metric_name for metric in finding.metrics
                }
            if "change" in question:
                names = {metric.metric_name for metric in finding.metrics}
                assert "delivered_monthly_sales" in names
                if "categories" in question:
                    assert "delivered_category_sales" in names
            if "year wise" in question:
                assert "delivered_yearly_sales" in {
                    metric.metric_name for metric in finding.metrics
                }
            if "refund" in question:
                assert "refund" in finding.statement.casefold()


def test_all_ten_business_questions_through_authenticated_api(auth_context) -> None:
    with auth_context.app.state.session_factory.begin() as session:
        load_novamart_dataset(session, DATA_ROOT)

    questions = (
        ("What are the categories in sales?", "delivered_category_sales"),
        ("What are the top five products by delivered sales?", "delivered_product_sales"),
        ("Summarize my sales", "average_paid_order_value"),
        ("What are the total sales?", "gross_revenue"),
        ("Which month had the highest delivered sales?", "delivered_monthly_sales"),
        ("What is total revenue year wise?", "delivered_yearly_sales"),
        (
            "How did delivered sales change between September and October?",
            "delivered_monthly_sales",
        ),
        ("Which category contributes the most to delivered sales?", "delivered_category_sales"),
        ("How much was refunded?", "successful_refunds"),
        ("Which products have the highest refund amounts?", "refund_amount"),
        ("Which products sold the highest quantities?", "delivered_product_sales"),
    )

    async def run_questions() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "analyst@example.test", "password": "Analyst test password"},
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            for question, expected_metric in questions:
                response = await client.post(
                    "/api/v1/investigations/analyze",
                    headers=headers,
                    json={"question": question},
                )
                assert response.status_code == 200, (question, response.text)
                report = response.json()
                sales = [item for item in report["findings"] if item["domain"] == "SALES"]
                assert sales, question
                metrics = {metric["metric_name"] for item in sales for metric in item["metrics"]}
                assert expected_metric in metrics, (question, metrics)

    asyncio.run(run_questions())


def test_sales_modes_keep_novamart_historical_and_simulation_separate(auth_context) -> None:
    with auth_context.app.state.session_factory.begin() as session:
        load_novamart_dataset(session, DATA_ROOT)
    operation = _domain_operation(InvestigationDomain.SALES, sales_findings)
    run_id = uuid4()

    with auth_context.app.state.session_factory() as session:
        simulated = operation(
            session,
            InvestigationRequest(
                question="Summarize my sales",
                data_mode=DataMode.SIMULATED,
                simulation_run_id=run_id,
                start_date=PERIOD_START,
                end_date_exclusive=PERIOD_END,
            ),
        )
        assert len(simulated) == 1
        assert simulated[0].classification.value == "UNKNOWN"
        assert simulated[0].record_origins == ["SIMULATED"]
        assert "no simulated sales events" in simulated[0].statement.casefold()
        assert "historical novamart orders were not used" in simulated[0].statement.casefold()

        combined = operation(
            session,
            InvestigationRequest(
                question="Summarize my sales",
                data_mode=DataMode.COMBINED,
                simulation_run_id=run_id,
                start_date=PERIOD_START,
                end_date_exclusive=PERIOD_END,
            ),
        )
        assert len(combined) == 2
        assert combined[0].record_origins == ["HISTORICAL"]
        assert combined[0].evidence[0].source_dataset == "novamart-synthetic-v1"
        assert combined[1].record_origins == ["SIMULATED"]
        assert combined[1].classification.value == "UNKNOWN"
