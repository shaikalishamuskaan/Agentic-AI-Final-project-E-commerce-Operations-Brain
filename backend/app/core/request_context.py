"""Request correlation ID context and ASGI middleware."""

import logging
from contextvars import ContextVar, Token
from time import perf_counter
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id_context: ContextVar[str] = ContextVar("request_id", default="-")
user_id_context: ContextVar[str | None] = ContextVar("user_id", default=None)
logger = logging.getLogger("app.http")


def current_request_id() -> str:
    return request_id_context.get()


def current_user_id() -> str | None:
    return user_id_context.get()


class RequestContextMiddleware:
    """Assign each HTTP request a server-generated ID and log a safe summary."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = str(uuid4())
        token: Token[str] = request_id_context.set(request_id)
        user_token: Token[str | None] = user_id_context.set(None)
        status_code = 500
        started = perf_counter()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            logger.info(
                "http_request_completed",
                extra={
                    "http_method": scope.get("method", ""),
                    "http_path": scope.get("path", ""),
                    "http_status": status_code,
                    "duration_ms": round((perf_counter() - started) * 1000, 2),
                    "user_id": current_user_id(),
                },
            )
            request_id_context.reset(token)
            user_id_context.reset(user_token)
