"""Login, refresh, logout and current-user endpoints."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.auth.csrf import validate_csrf
from app.auth.dependencies import get_current_user
from app.auth.schemas import CurrentUserResponse, LoginRequest, TokenResponse
from app.auth.service import authenticate, revoke_refresh_token, rotate_refresh_token
from app.config import Settings
from app.core.exceptions import ApiError
from app.database.models import User
from app.database.session import get_session

router = APIRouter(prefix="/auth", tags=["authentication"])
REFRESH_COOKIE_NAME = "refresh_token"
AUTH_COOKIE_PATH = "/api/v1/auth"


def set_auth_cookies(
    response: Response,
    settings: Settings,
    refresh_token: str,
    csrf_token: str,
) -> None:
    common = {
        "max_age": settings.refresh_token_days * 24 * 60 * 60,
        "secure": settings.secure_auth_cookies,
        "samesite": "strict",
        "path": AUTH_COOKIE_PATH,
    }
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        refresh_token,
        httponly=True,
        **common,
    )
    response.set_cookie(
        "csrf_token",
        csrf_token,
        httponly=False,
        **common,
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    for name in (REFRESH_COOKIE_NAME, "csrf_token"):
        response.delete_cookie(
            name,
            path=AUTH_COOKIE_PATH,
            secure=settings.secure_auth_cookies,
            httponly=name == REFRESH_COOKIE_NAME,
            samesite="strict",
        )


def _token_response(response: Response, settings: Settings, issued) -> TokenResponse:
    set_auth_cookies(response, settings, issued.refresh_token, issued.csrf_token)
    return TokenResponse(access_token=issued.access_token, expires_at=issued.access_expires_at)


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> TokenResponse:
    settings: Settings = request.app.state.settings
    issued = authenticate(session, settings, payload.email, payload.password.get_secret_value())
    return _token_response(response, settings, issued)


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> TokenResponse:
    raw_token = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_token:
        raise ApiError(401, "INVALID_REFRESH_TOKEN", "The refresh session is invalid.")
    validate_csrf(request)
    settings: Settings = request.app.state.settings
    issued = rotate_refresh_token(session, settings, raw_token)
    return _token_response(response, settings, issued)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    validate_csrf(request)
    revoke_refresh_token(session, user.id, request.cookies.get(REFRESH_COOKIE_NAME))
    clear_auth_cookies(response, request.app.state.settings)
    response.status_code = 204
    return response


@router.get("/me", response_model=CurrentUserResponse)
def current_user(user: User = Depends(get_current_user)) -> User:
    return user
