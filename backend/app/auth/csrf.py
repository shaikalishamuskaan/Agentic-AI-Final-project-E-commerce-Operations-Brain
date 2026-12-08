"""Double-submit CSRF protection for cookie-based refresh and logout routes."""

import secrets

from fastapi import Request

from app.core.exceptions import ApiError

CSRF_COOKIE_NAME = "csrf_token"
CSRF_HEADER_NAME = "x-csrf-token"


def validate_csrf(request: Request) -> None:
    cookie = request.cookies.get(CSRF_COOKIE_NAME)
    header = request.headers.get(CSRF_HEADER_NAME)
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise ApiError(403, "CSRF_VALIDATION_FAILED", "The CSRF token is missing or invalid.")
