"""Authentication endpoint for JWT token generation."""

import logging

from fastapi import APIRouter, HTTPException
from passlib.context import CryptContext
from pydantic import BaseModel

from backend.api.auth import create_access_token
from backend.core.config import get_settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["auth"])

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Dummy hash for constant-time comparison when username is wrong
_DUMMY_HASH = pwd_context.hash("dummy")


class LoginRequest(BaseModel):
    """Login credentials."""

    username: str
    password: str


@router.post("/auth/token")
async def login(credentials: LoginRequest):
    """Authenticate and return a JWT access token."""
    settings = get_settings()

    # Always run bcrypt verify to prevent timing side-channel
    valid_hash = (
        settings.admin_password_hash
        if credentials.username == settings.admin_username
        else _DUMMY_HASH
    )
    password_valid = pwd_context.verify(credentials.password, valid_hash)

    if credentials.username != settings.admin_username or not password_valid:
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(data={"sub": credentials.username})
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.jwt_expiration_hours * 3600,
    }
