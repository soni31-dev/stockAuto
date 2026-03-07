"""Positions endpoint stub."""

from fastapi import APIRouter

router = APIRouter(tags=["positions"])


@router.get("/positions")
async def get_positions():
    """Return positions — stub for future implementation."""
    return {"positions": [], "count": 0}
