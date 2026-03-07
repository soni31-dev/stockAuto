"""Trades endpoint stub."""

from fastapi import APIRouter

router = APIRouter(tags=["trades"])


@router.get("/trades")
async def get_trades():
    """Return trades — stub for future implementation."""
    return {"trades": [], "count": 0}
