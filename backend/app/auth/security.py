"""Password hashing, opaque refresh tokens and signed access JWTs."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import bcrypt
import jwt
from pydantic import SecretStr

from app.config import Settings

MAX_BCRYPT_PASSWORD_BYTES = 72


class TokenConfigurationError(RuntimeError):
    """Raised when a usable server-side signing secret is not configured."""


def password_bytes(password: str) -> bytes:
    encoded = password.encode("utf-8")
    if not encoded or len(encoded) > MAX_BCRYPT_PASSWORD_BYTES:
        raise ValueError("Password must be between 1 and 72 UTF-8 bytes.")
    return encoded


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password_bytes(password), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password_bytes(password), password_hash.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        return False


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def require_signing_key(settings: Settings) -> str:
    secret: SecretStr | None = settings.jwt_signing_key
    if secret is None or len(secret.get_secret_value().encode("utf-8")) < 32:
        raise TokenConfigurationError("JWT signing key is not configured.")
    return secret.get_secret_value()


def create_access_token(user_id: UUID, role: str, settings: Settings) -> tuple[str, datetime]:
    key = require_signing_key(settings)
    issued_at = datetime.now(UTC)
    expires_at = issued_at + timedelta(minutes=settings.access_token_minutes)
    claims = {
        "sub": str(user_id),
        "jti": str(uuid4()),
        "type": "access",
        "role": role,
        "iat": issued_at,
        "exp": expires_at,
    }
    token = jwt.encode(claims, key, algorithm=settings.jwt_algorithm)
    return token, expires_at


def decode_access_token(token: str, settings: Settings) -> dict[str, object] | None:
    try:
        return jwt.decode(
            token,
            require_signing_key(settings),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "jti", "type", "role", "iat", "exp"]},
        )
    except (TokenConfigurationError, jwt.InvalidTokenError, TypeError, ValueError):
        return None
