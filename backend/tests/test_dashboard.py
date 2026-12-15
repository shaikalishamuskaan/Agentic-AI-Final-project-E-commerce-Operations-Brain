import asyncio
from pathlib import Path

import httpx

from app.ingestion.novamart_importer import load_novamart_dataset


def test_dashboard_is_authenticated_and_reports_empty_coverage(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            anonymous = await client.get("/api/v1/dashboard/overview")
            assert anonymous.status_code == 401
            assert (await client.get("/api/v1/dashboard/novamart")).status_code == 401

            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "analyst@example.test", "password": "Analyst test password"},
            )
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            response = await client.get("/api/v1/dashboard/overview", headers=headers)
            assert response.status_code == 200
            assert response.json()["data_mode"] == "HISTORICAL"
            assert response.json()["coverage"] == "NO_DATA"
            assert response.json()["sources"] == []
            assert response.json()["business_timezone"] == "Asia/Kolkata"
            novamart = await client.get("/api/v1/dashboard/novamart", headers=headers)
            assert novamart.status_code == 200
            assert novamart.json()["coverage"] == "NO_DATA"

            invalid_period = await client.get(
                "/api/v1/dashboard/overview?start_date=2024-01-01",
                headers=headers,
            )
            assert invalid_period.status_code == 422

    asyncio.run(scenario())


def test_novamart_dashboard_api_reports_normalized_historical_metrics(auth_context) -> None:
    dataset_root = Path(__file__).resolve().parents[2] / "data" / "incoming" / "novamart-v1"
    with auth_context.app.state.session_factory.begin() as session:
        load_novamart_dataset(session, dataset_root)

    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "analyst@example.test", "password": "Analyst test password"},
            )
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            response = await client.get("/api/v1/dashboard/novamart", headers=headers)
        assert response.status_code == 200
        dashboard = response.json()
        assert dashboard["coverage"] == "AVAILABLE"
        assert dashboard["currency"] == "INR"
        assert dashboard["sales"]["paid_orders"] == 114
        assert dashboard["sales"]["net_revenue"] == "187417.60"
        assert dashboard["payments"]["attempts"] == 136

    asyncio.run(scenario())
