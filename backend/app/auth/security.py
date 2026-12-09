"""Password hashing, opaque refresh tokens and signed access JWTs."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import bcrypt
import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey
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
    private_pem, public_pem = (
        private_key.get_secret_value().replace("\\n", "\n"),
        public_key.get_secret_value().replace("\\n", "\n"),
    )
    try:
        parsed_private = serialization.load_pem_private_key(private_pem.encode(), password=None)
        parsed_public = serialization.load_pem_public_key(public_pem.encode())
    except (TypeError, ValueError, UnsupportedAlgorithm) as error:
        raise TokenConfigurationError("JWT keys must be valid unencrypted PEM keys.") from error
    if not isinstance(parsed_private, RSAPrivateKey) or not isinstance(parsed_public, RSAPublicKey):
        raise TokenConfigurationError("JWT keys must use RSA for RS256.")
    actual_public_pem = parsed_private.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    configured_public_pem = parsed_public.public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    if actual_public_pem != configured_public_pem:
        raise TokenConfigurationError("JWT private and public keys do not match.")
    return private_pem, public_pem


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
