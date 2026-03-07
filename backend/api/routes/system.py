"""System status and health check endpoints."""

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db

router = APIRouter(prefix="/system", tags=["system"])

_start_time = time.monotonic()


@router.get("/status")
async def get_system_status(
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return system health information."""
    db_status = "connected"
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_status = "disconnected"

    return {
        "status": "healthy",
        "version": "1.0.0",
        "uptime_seconds": round(time.monotonic() - _start_time, 1),
        "database": db_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/kill-switch", status_code=501)
async def kill_switch(username: str = Depends(get_current_user)):
    """Kill switch stub — not yet implemented."""
    return {"detail": "Kill switch not implemented", "error_code": "NOT_IMPLEMENTED"}
