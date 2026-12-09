import asyncio

import httpx


def test_dashboard_is_authenticated_and_reports_empty_coverage(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            anonymous = await client.get("/api/v1/dashboard/overview")
            assert anonymous.status_code == 401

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

            invalid_period = await client.get(
                "/api/v1/dashboard/overview?start_date=2024-01-01",
                headers=headers,
            )
            assert invalid_period.status_code == 422

    asyncio.run(scenario())
