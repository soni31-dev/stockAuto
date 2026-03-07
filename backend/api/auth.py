"""JWT token creation and verification utilities."""

import logging
from datetime import datetime, timedelta, timezone

import jwt

from backend.core.config import get_settings

logger = logging.getLogger(__name__)


def create_access_token(data: dict) -> str:
    """Generate a JWT access token with expiration."""
    settings = get_settings()
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(hours=settings.jwt_expiration_hours)
    to_encode.update({
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    })
    return jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def verify_token(token: str) -> str:
    """Decode and verify a JWT token. Returns the username (sub claim).

    Raises jwt.ExpiredSignatureError for expired tokens.
    Raises jwt.InvalidTokenError for other invalid tokens.
    """
    settings = get_settings()
    payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    username: str = payload.get("sub")
    if username is None:
        raise jwt.InvalidTokenError("Token missing 'sub' claim")
    return username
