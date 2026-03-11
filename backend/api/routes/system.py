"""System status, health check, and global trading control endpoints.

Story 4.8: Emergency Kill Switch (Dashboard & Telegram)
"""

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.core.kill_switch import (
    audit_kill_switch_event,
    get_kill_switch_manager,
    notify_kill_switch_event,
)
from backend.services.order_ws_orchestrator import get_order_ws_orchestrator

router = APIRouter(prefix="/system", tags=["system"])
trading_router = APIRouter(prefix="/trading", tags=["trading"])

_start_time = time.monotonic()


@router.get("/status")
async def get_system_status(
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return system health information including kill switch status."""
    db_status = "connected"
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_status = "disconnected"

    orchestrator = get_order_ws_orchestrator()
    order_ws_health = orchestrator.get_all_health()
    ks_manager = get_kill_switch_manager()

    return {
        "status": "healthy",
        "version": "1.0.0",
        "uptime_seconds": round(time.monotonic() - _start_time, 1),
        "database": db_status,
        "order_websockets": order_ws_health,
        "kill_switch_status": ks_manager.get_status(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/kill-switch")
async def kill_switch(username: str = Depends(get_current_user)):
    """Global kill switch — stops all trading. Backward-compatible endpoint."""
    ks_manager = get_kill_switch_manager()
    result = ks_manager.stop_all()
    await audit_kill_switch_event(result)
    await notify_kill_switch_event(result)
    return _result_to_dict(result)


@trading_router.post("/killall")
async def trading_killall(username: str = Depends(get_current_user)):
    """Global kill switch — stop all trading across all accounts."""
    ks_manager = get_kill_switch_manager()
    result = ks_manager.stop_all()
    await audit_kill_switch_event(result)
    await notify_kill_switch_event(result)
    return _result_to_dict(result)


@trading_router.post("/resumeall")
async def trading_resumeall(username: str = Depends(get_current_user)):
    """Global resume — resume trading for all accounts."""
    ks_manager = get_kill_switch_manager()
    result = ks_manager.resume_all()
    await audit_kill_switch_event(result)
    await notify_kill_switch_event(result)
    return _result_to_dict(result)


def _result_to_dict(result) -> dict:
    """Convert KillSwitchResult to API response dict."""
    return {
        "account_id": result.account_id,
        "action": result.action,
        "scope": result.scope,
        "success": result.success,
        "message": result.message,
        "stopped_accounts": list(result.stopped_accounts),
    }
