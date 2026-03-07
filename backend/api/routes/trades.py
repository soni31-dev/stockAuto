"""Trades endpoint stub."""

from fastapi import APIRouter, Depends

from backend.api.dependencies import get_current_user

router = APIRouter(tags=["trades"])


@router.get("/trades")
async def get_trades(username: str = Depends(get_current_user)):
    """Return trades — stub for future implementation."""
    return {"trades": [], "count": 0}
