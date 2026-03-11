"""Per-account authentication endpoints for multi-account FYERS trading."""

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.models.account import Account
from backend.services.account_auth_manager import get_account_auth_manager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["account-auth"])


class AuthCallbackPayload(BaseModel):
    """Payload for OAuth callback with auth code."""

    auth_code: str = Field(..., min_length=1)


async def _get_account_or_404(
    account_id: str, db: AsyncSession
) -> Account:
    """Load account by ID or raise 404."""
    result = await db.execute(
        select(Account).where(Account.id == account_id)
    )
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@router.post("/accounts/{account_id}/auth/connect")
async def connect_account(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Initiate auth for an account. Auto-authenticates with refresh token or returns auth_url."""
    account = await _get_account_or_404(account_id, db)

    mgr = get_account_auth_manager()
    auth_result = await mgr.authenticate_account(account_id, db)

    if auth_result.success:
        return {"status": "connected", "account_name": account.account_name}

    if auth_result.auth_url:
        return {"status": "requires_auth", "auth_url": auth_result.auth_url}

    raise HTTPException(
        status_code=400, detail=auth_result.error_message or "Authentication failed"
    )


@router.post("/accounts/{account_id}/auth/callback")
async def auth_callback(
    account_id: str,
    payload: AuthCallbackPayload,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Complete OAuth flow with auth code from browser redirect."""
    account = await _get_account_or_404(account_id, db)

    mgr = get_account_auth_manager()
    auth_result = await mgr.authenticate_with_auth_code(
        account_id, payload.auth_code, db
    )

    if auth_result.success:
        return {"status": "connected", "account_name": account.account_name}

    raise HTTPException(
        status_code=400, detail=auth_result.error_message or "Authentication failed"
    )


@router.post("/accounts/{account_id}/auth/disconnect")
async def disconnect_account(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Disconnect account and clear stored tokens."""
    account = await _get_account_or_404(account_id, db)

    mgr = get_account_auth_manager()
    await mgr.disconnect_account(account_id, db)

    return {"status": "disconnected", "account_name": account.account_name}


@router.get("/accounts/{account_id}/auth/status")
async def auth_status(
    account_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get current auth status for an account."""
    account = await _get_account_or_404(account_id, db)

    mgr = get_account_auth_manager()
    is_token_valid = mgr.is_authenticated(account_id)

    return {
        "account_id": account_id,
        "account_name": account.account_name,
        "auth_status": account.auth_status,
        "is_token_valid": is_token_valid,
        "has_refresh_token": bool(account.refresh_token_encrypted),
    }


@router.post("/auth/connect-all")
async def connect_all_accounts(
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Authenticate all active accounts in parallel (startup flow)."""
    mgr = get_account_auth_manager()
    results = await mgr.authenticate_all_active(db)

    account_results = []
    for account_id, auth_result in results.items():
        account_results.append(
            {
                "account_id": account_id,
                "status": "connected" if auth_result.success else "error",
                "error_message": auth_result.error_message if not auth_result.success else None,
            }
        )

    connected = sum(1 for r in account_results if r["status"] == "connected")
    return {
        "results": account_results,
        "total": len(account_results),
        "connected": connected,
        "failed": len(account_results) - connected,
    }
