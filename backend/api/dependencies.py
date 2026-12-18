"""FastAPI dependency injection providers."""

import logging

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.api.auth import verify_token
from backend.core.config import get_settings
from backend.database import get_async_session

logger = logging.getLogger(__name__)

security = HTTPBearer()


async def get_db():
    """Yield an AsyncSession for route handlers via Depends(get_db)."""
    session = get_async_session()
    try:
        yield session
    finally:
        await session.close()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> str:
    """Validate JWT token and return the username."""
    try:
        return verify_token(credentials.credentials)
    except jwt.ExpiredSignatureError:
        logger.warning("Authentication failed: expired token")
        raise HTTPException(
            status_code=401,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        logger.warning("Authentication failed: invalid token")
        raise HTTPException(
            status_code=401,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def require_admin(username: str = Depends(get_current_user)) -> str:
    """Only the configured admin user may call the route (403 otherwise)."""
    if username != get_settings().admin_username:
        logger.warning("Admin-only action refused for user %s", username)
        raise HTTPException(status_code=403, detail="Admin permission required")
    return username
