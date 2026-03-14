"""Deployment phase API endpoints.

Story 17.3: Gradual Capital Deployment (20%->40%->70%->100%)
"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.core.capital_deployment import (
    advance_phase,
    get_deployment_status,
    revert_phase,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deployment", tags=["deployment"])


@router.get("/{account_id}/status")
async def deployment_status(
    account_id: int,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get current deployment phase status for an account."""
    status = await get_deployment_status(db, account_id)
    return status.to_dict()


@router.post("/{account_id}/advance")
async def advance_deployment(
    account_id: int,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Advance account to next deployment phase (requires manual approval)."""
    try:
        status = await advance_phase(db, account_id, approved_by=username)
        return {
            "message": f"Account {account_id} advanced to Phase {status.current_phase}",
            "status": status.to_dict(),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{account_id}/revert")
async def revert_deployment(
    account_id: int,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Revert account to previous deployment phase."""
    status = await revert_phase(db, account_id, reason=f"manual_revert_by_{username}")
    return {
        "message": f"Account {account_id} reverted to Phase {status.current_phase}",
        "status": status.to_dict(),
    }
