import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.exceptions import ApiError
from app.core.permissions import require_owner
from app.database.models import User
from app.database.models.security import AuditEvent, RefreshToken


def test_login_refresh_reuse_and_logout(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": " ADMIN@example.test ", "password": "Admin test password"},
            )
            assert login.status_code == 200
            assert login.json()["token_type"] == "bearer"
            original_refresh = client.cookies.get("refresh_token")
            csrf_token = client.cookies.get("csrf_token")
            assert original_refresh
            assert csrf_token
            assert "httponly" in login.headers.get("set-cookie", "").lower()

            me = await client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {login.json()['access_token']}"},
            )
            assert me.status_code == 200
            assert me.json()["email"] == "admin@example.test"

            missing_csrf = await client.post("/api/v1/auth/refresh")
            assert missing_csrf.status_code == 403

            rotated = await client.post(
                "/api/v1/auth/refresh",
                headers={"X-CSRF-Token": csrf_token},
            )
            assert rotated.status_code == 200
            replacement_refresh = client.cookies.get("refresh_token")
            replacement_csrf = client.cookies.get("csrf_token")
            assert replacement_refresh and replacement_refresh != original_refresh
            assert replacement_csrf and replacement_csrf != csrf_token

        replay_client = httpx.AsyncClient(transport=transport, base_url="http://test")
        replay_client.cookies.set("refresh_token", original_refresh, path="/api/v1/auth")
        replay_client.cookies.set("csrf_token", replacement_csrf, path="/api/v1/auth")
        async with replay_client:
            replay = await replay_client.post(
                "/api/v1/auth/refresh",
                headers={"X-CSRF-Token": replacement_csrf},
            )
            assert replay.status_code == 401
            replay_client.cookies.set("refresh_token", replacement_refresh, path="/api/v1/auth")
            replayed_replacement = await replay_client.post(
                "/api/v1/auth/refresh",
                headers={"X-CSRF-Token": replacement_csrf},
            )
            assert replayed_replacement.status_code == 401

    asyncio.run(scenario())


def test_no_public_registration_and_inactive_user_cannot_login(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            registration = await client.post("/api/v1/auth/register", json={})
            assert registration.status_code == 404
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "inactive@example.test", "password": "Inactive test password"},
            )
            assert login.status_code == 401
            assert login.json()["error"]["code"] == "INVALID_CREDENTIALS"

    asyncio.run(scenario())


def test_logout_revokes_refresh_session(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            login = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.test", "password": "Admin test password"},
            )
            old_refresh = client.cookies.get("refresh_token")
            csrf = client.cookies.get("csrf_token")
            logout = await client.post(
                "/api/v1/auth/logout",
                headers={
                    "Authorization": f"Bearer {login.json()['access_token']}",
                    "X-CSRF-Token": csrf or "",
                },
            )
            assert logout.status_code == 204
            assert "refresh_token" not in client.cookies

        refresh_client = httpx.AsyncClient(transport=transport, base_url="http://test")
        refresh_client.cookies.set("refresh_token", old_refresh or "", path="/api/v1/auth")
        refresh_client.cookies.set("csrf_token", csrf or "", path="/api/v1/auth")
        async with refresh_client:
            refresh = await refresh_client.post(
                "/api/v1/auth/refresh",
                headers={"X-CSRF-Token": csrf or ""},
            )
            assert refresh.status_code == 401

    asyncio.run(scenario())


def test_admin_user_management_rbac_and_audit_append_only(auth_context) -> None:
    async def scenario() -> None:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            analyst_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "analyst@example.test", "password": "Analyst test password"},
            )
            analyst_headers = {"Authorization": f"Bearer {analyst_login.json()['access_token']}"}
            denied = await client.get("/api/v1/users", headers=analyst_headers)
            assert denied.status_code == 403

            admin_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.test", "password": "Admin test password"},
            )
            admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
            created = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={
                    "email": "new-ops@example.test",
                    "password": "New ops test password",
                    "display_name": "New Ops",
                    "role": "OPS_MANAGER",
                },
            )
            assert created.status_code == 201
            assert "password" not in created.json()
            new_user_id = created.json()["id"]
            new_user_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "new-ops@example.test", "password": "New ops test password"},
            )
            new_user_headers = {"Authorization": f"Bearer {new_user_login.json()['access_token']}"}

            duplicate = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={
                    "email": "NEW-OPS@example.test",
                    "password": "Another test password",
                    "display_name": "Duplicate",
                    "role": "ANALYST",
                },
            )
            assert duplicate.status_code == 409

            updated = await client.patch(
                f"/api/v1/users/{new_user_id}",
                headers=admin_headers,
                json={"role": "ANALYST", "is_active": False},
            )
            assert updated.status_code == 200
            assert updated.json()["role"] == "ANALYST"
            assert updated.json()["is_active"] is False
            inactive_access = await client.get(
                "/api/v1/auth/me",
                headers=new_user_headers,
            )
            assert inactive_access.status_code == 401

            users = await client.get("/api/v1/users?limit=2&offset=0", headers=admin_headers)
            assert users.status_code == 200
            assert len(users.json()["items"]) == 2
            assert users.json()["next_offset"] == 2

    asyncio.run(scenario())

    session = auth_context.app.state.session_factory()
    try:
        created_user = session.scalar(select(User).where(User.email == "new-ops@example.test"))
        assert created_user is not None
        created_user.is_active = False
        session.commit()
        event_count = len(list(session.scalars(select(AuditEvent))))
        assert event_count >= 2
        event = session.scalar(select(AuditEvent).where(AuditEvent.action == "USER_CREATED"))
        assert event is not None
        assert event.after_data is not None
        assert "password_hash" not in event.after_data
        event_id = event.id

        event.action = "TAMPERED"
        with pytest.raises(SQLAlchemyError):
            session.commit()
        session.rollback()

        with pytest.raises(SQLAlchemyError):
            session.delete(session.get(AuditEvent, event_id))
            session.commit()
        session.rollback()
    finally:
        session.close()


def test_expired_refresh_session_is_rejected(auth_context) -> None:
    async def scenario() -> tuple[str, str]:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@example.test", "password": "Admin test password"},
            )
            return client.cookies["refresh_token"], client.cookies["csrf_token"]

    raw_refresh, csrf_token = asyncio.run(scenario())
    session = auth_context.app.state.session_factory()
    try:
        refresh = session.scalar(select(RefreshToken).where(RefreshToken.token_hash.is_not(None)))
        assert refresh is not None
        refresh.expires_at = datetime.now(UTC) - timedelta(days=1)
        session.commit()
    finally:
        session.close()

    async def try_refresh() -> httpx.Response:
        transport = httpx.ASGITransport(app=auth_context.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            client.cookies.set("refresh_token", raw_refresh, path="/api/v1/auth")
            client.cookies.set("csrf_token", csrf_token, path="/api/v1/auth")
            return await client.post(
                "/api/v1/auth/refresh",
                headers={"X-CSRF-Token": csrf_token},
            )

    response = asyncio.run(try_refresh())
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "EXPIRED_REFRESH_TOKEN"


def test_owner_policy_hides_another_users_private_resource(auth_context) -> None:
    with pytest.raises(ApiError) as error:
        require_owner(auth_context.analyst_id, auth_context.admin_id)
    assert error.value.status_code == 404
