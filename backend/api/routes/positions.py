"""Positions endpoint stub."""

from fastapi import APIRouter, Depends

from backend.api.dependencies import get_current_user

router = APIRouter(tags=["positions"])


@router.get("/positions")
async def get_positions(username: str = Depends(get_current_user)):
    """Return positions — stub for future implementation."""
    return {"positions": [], "count": 0}
