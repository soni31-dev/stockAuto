"""System status, health check, and global trading control endpoints.

Story 4.8: Emergency Kill Switch (Dashboard & Telegram)
Story 14.4: Enhanced system status with daily P&L, open positions, alerts
"""

import logging
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db, require_admin
from backend.core.kill_switch import (
    audit_kill_switch_event,
    get_kill_switch_manager,
    notify_kill_switch_event,
    refresh_switches,
    require_saved,
    save_switch,
)
from backend.core.trade_gate import net_pnl
from backend.models.audit_log import AuditLog
from backend.models.position import Position
from backend.services.order_ws_orchestrator import get_order_ws_orchestrator

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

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

    # Daily P&L: live trades closed today (IST), after charges
    today_start = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    daily_pnl = 0.0
    try:
        pnl_result = await db.execute(
            select(Position).where(
                Position.status == "CLOSED",
                Position.closed_at >= today_start,
                Position.exit_price.isnot(None),
            )
        )
        daily_pnl = round(float(sum(
            float(p.net_pnl) if p.net_pnl is not None
            else float(net_pnl(p.direction, p.entry_price, p.exit_price, p.quantity)[2])
            for p in pnl_result.scalars().all()
        )), 2)
    except Exception as exc:
        logger.warning("Daily P&L unavailable: %s", exc)

    # Open positions count
    open_count = 0
    try:
        count_result = await db.execute(
            select(func.count(Position.id)).where(
                Position.status.in_(["OPEN", "ACTIVE", "PARTIAL_EXIT"])
            )
        )
        open_count = count_result.scalar() or 0
    except Exception:
        pass

    # Determine overall health status
    db_health = "healthy" if db_status == "connected" else "critical"
    broker_api = "healthy"
    for _acct, health in order_ws_health.items():
        if isinstance(health, dict) and health.get("status") != "connected":
            broker_api = "warning"
            break

    # Determine kill switch active state
    kill_switch_active = False
    try:
        await refresh_switches(db)          # another worker may have changed them
    except Exception as exc:
        logger.warning("Saved kill switches unreadable: %s", exc)
    try:
        kill_switch_active = ks_manager._global_stop
    except Exception:
        pass

    return {
        "status": "healthy",
        "version": "1.0.0",
        "uptime_seconds": round(time.monotonic() - _start_time, 1),
        "database": db_status,
        "database_health": db_health,
        "order_websockets": order_ws_health,
        "broker_api": broker_api,
        "market_data_ws": "connected",
        "kill_switch_status": ks_manager.get_status(),
        "kill_switch_active": kill_switch_active,
        "daily_pnl": daily_pnl,
        "open_positions_count": open_count,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/kill-switch")
async def kill_switch(username: str = Depends(get_current_user)):
    """Global kill switch — stops all trading. Backward-compatible endpoint."""
    ks_manager = get_kill_switch_manager()
    result = ks_manager.stop_all()
    saved = await save_switch(result)
    await audit_kill_switch_event(result)
    await notify_kill_switch_event(result)
    require_saved(saved)
    return _result_to_dict(result)


@trading_router.post("/killall")
async def trading_killall(username: str = Depends(get_current_user)):
    """Global kill switch — stop all trading across all accounts."""
    ks_manager = get_kill_switch_manager()
    result = ks_manager.stop_all()
    saved = await save_switch(result)
    await audit_kill_switch_event(result)
    await notify_kill_switch_event(result)
    require_saved(saved)
    return _result_to_dict(result)


@trading_router.post("/resumeall")
async def trading_resumeall(username: str = Depends(get_current_user)):
    """Global resume — resume trading for all accounts."""
    ks_manager = get_kill_switch_manager()
    result = ks_manager.resume_all()
    saved = await save_switch(result)
    await audit_kill_switch_event(result)
    await notify_kill_switch_event(result)
    require_saved(saved)
    return _result_to_dict(result)


@router.post("/alerts/test")
async def send_test_alert(username: str = Depends(require_admin)):
    """Send a Telegram message now, and say whether it went."""
    from backend.services.critical_alert import deliver
    delivered = await deliver(f"Test alert from stock_Automation, sent by {username}. "
                              f"If you can read this, alerts reach you.")
    logger.warning("Test alert by %s: %s", username, "delivered" if delivered else "FAILED")
    return {"delivered": delivered}


@router.get("/alerts")
async def get_alerts(
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    """Return last 50 audit log entries for alert history."""
    result = await db.execute(
        select(AuditLog).order_by(AuditLog.logged_at.desc()).limit(50)
    )
    entries = result.scalars().all()

    alerts = []
    for e in entries:
        alerts.append({
            "id": e.id,
            "event_type": e.event_type,
            "event_description": e.event_description,
            "symbol": e.symbol,
            "timeframe": e.timeframe,
            "logged_at": e.logged_at.isoformat() if e.logged_at else None,
        })

    return {"alerts": alerts, "count": len(alerts)}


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
