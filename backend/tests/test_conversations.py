import asyncio

import httpx


def test_conversations_are_private_and_messages_create_durable_investigations(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            admin_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.test", "password": "Admin test password"},
            )
            admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
            created = await client.post(
                "/api/v1/conversations",
                headers=admin_headers,
                json={"title": "Sales review"},
            )
            assert created.status_code == 201
            conversation_id = created.json()["id"]

            saved = await client.post(
                f"/api/v1/conversations/{conversation_id}/messages",
                headers=admin_headers,
                json={"content": "Why did sales change?", "data_mode": "HISTORICAL"},
            )
            assert saved.status_code == 202
            metadata = saved.json()["metadata"]
            assert metadata["investigation_workflow"] == "QUEUED"
            investigation_id = metadata["investigation_id"]
            investigation = await client.get(
                f"/api/v1/investigations/{investigation_id}",
                headers=admin_headers,
            )
            assert investigation.status_code == 200
            assert investigation.json()["status"] == "QUEUED"
            assert investigation.json()["workflow_id"] == (
                f"business-investigation:{investigation_id}"
            )

            history = await client.get(
                f"/api/v1/conversations/{conversation_id}/messages",
                headers=admin_headers,
            )
            assert history.status_code == 200
            assert len(history.json()["items"]) == 1
            assert history.json()["investigation_workflow"] == "DURABLE_TEMPORAL"
            assert history.json()["items"][0]["metadata"]["investigation_id"] == investigation_id

            invalid_mode = await client.post(
                f"/api/v1/conversations/{conversation_id}/messages",
                headers=admin_headers,
                json={"content": "Compare simulation", "data_mode": "SIMULATED"},
            )
            assert invalid_mode.status_code == 422

            analyst_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "analyst@example.test", "password": "Analyst test password"},
            )
            analyst_headers = {"Authorization": f"Bearer {analyst_login.json()['access_token']}"}
            denied = await client.get(
                f"/api/v1/conversations/{conversation_id}",
                headers=analyst_headers,
            )
            assert denied.status_code == 404

    asyncio.run(scenario())
