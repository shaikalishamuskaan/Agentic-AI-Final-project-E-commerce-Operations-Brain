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
    """Raised when usable JWT private and public keys are not configured."""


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


def require_jwt_keys(settings: Settings) -> tuple[str, str]:
    private_key: SecretStr | None = settings.jwt_private_key
    public_key: SecretStr | None = settings.jwt_public_key
    if private_key is None or public_key is None:
        raise TokenConfigurationError("JWT private and public keys are not configured.")
    return (
        private_key.get_secret_value().replace("\\n", "\n"),
        public_key.get_secret_value().replace("\\n", "\n"),
    )


def create_access_token(user_id: UUID, role: str, settings: Settings) -> tuple[str, datetime]:
    private_key, _ = require_jwt_keys(settings)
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
    token = jwt.encode(claims, private_key, algorithm="RS256")
    return token, expires_at


def decode_access_token(token: str, settings: Settings) -> dict[str, object] | None:
    try:
        return jwt.decode(
            token,
            require_jwt_keys(settings)[1],
            algorithms=["RS256"],
            options={"require": ["sub", "jti", "type", "role", "iat", "exp"]},
        )
    except (TokenConfigurationError, jwt.InvalidTokenError, TypeError, ValueError):
        return None
