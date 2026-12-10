"""API routes for daily watchlist, FII/DII data, market regime,
notification config, and trading schedule."""

import logging
from fastapi import APIRouter, Depends

from backend.api.dependencies import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(tags=["watchlist"])


@router.get("/watchlist")
async def get_daily_watchlist(user=Depends(get_current_user)):
    """Get today's daily watchlist from DB."""
    try:
        from sqlalchemy import text
        from backend.database import get_async_session
        db_session = get_async_session()
        async with db_session as session:
            result = await session.execute(text(
                "SELECT * FROM daily_watchlist WHERE selection_date = CURRENT_DATE ORDER BY rank"
            ))
            rows = result.mappings().all()
            return {
                "watchlist": [dict(r) for r in rows],
                "generated_at": str(rows[0].get("selection_date", "")) if rows else None,
                "total": len(rows),
            }
    except Exception as e:
        logger.warning("Failed to fetch daily watchlist from DB: %s", e)
    return {"watchlist": [], "generated_at": None, "total": 0}


_refresh_task = None


@router.post("/watchlist/refresh", status_code=202)
async def refresh_daily_watchlist(user=Depends(get_current_user)):
    """Re-run today's stock selection (the 9:10 job) on demand.

    Selection makes ~50 FYERS history calls and, within the account's API
    budget, takes 1-2 minutes — longer than the proxy timeout — so it runs in
    the background. Poll GET /watchlist for the result.
    """
    import asyncio
    from backend.api.routes.paper_trading import _execute_stock_selection

    global _refresh_task
    if _refresh_task is not None and not _refresh_task.done():
        return {"status": "already_running"}

    async def _run():
        try:
            await _execute_stock_selection()
        except Exception:
            logger.exception("Manual watchlist refresh failed")

    _refresh_task = asyncio.create_task(_run())
    logger.info("Manual watchlist refresh started by %s", user)
    return {"status": "started"}


@router.get("/fii-dii")
async def get_fii_dii_data(user=Depends(get_current_user)):
    """Get latest FII/DII data from DB."""
    try:
        from sqlalchemy import text
        from backend.database import get_async_session
        db_session = get_async_session()
        async with db_session as session:
            result = await session.execute(text(
                "SELECT * FROM fii_dii_data ORDER BY data_date DESC LIMIT 1"
            ))
            row = result.mappings().first()
            if row:
                return {
                    "latest": dict(row),
                    "bias": "NEUTRAL",
                    "last_updated": str(row.get("fetched_at") or row.get("data_date", "")),
                }
    except Exception as e:
        logger.warning("Failed to fetch FII/DII data from DB: %s", e)
    return {"latest": None, "bias": "NEUTRAL", "last_updated": None}


@router.get("/market-regime")
async def get_market_regime(user=Depends(get_current_user)):
    """Get current market regime from latest DB entry."""
    try:
        from sqlalchemy import text
        from backend.database import get_async_session
        db_session = get_async_session()
        async with db_session as session:
            result = await session.execute(text(
                "SELECT * FROM market_regime_log ORDER BY logged_at DESC LIMIT 1"
            ))
            row = result.mappings().first()
            if row:
                return {
                    "regime": row.get("regime", "NEUTRAL"),
                    "adx_value": row.get("adx_value"),
                    "vwap_consistency": row.get("vwap_consistency_pct"),
                    "atr_value": row.get("atr_value"),
                    "ema_direction": "NEUTRAL",
                    "is_confirmed": True,
                    "last_updated": str(row.get("logged_at", "")),
                }
    except Exception as e:
        logger.warning("Failed to fetch market regime from DB: %s", e)
    return {
        "regime": "NEUTRAL", "adx_value": None, "vwap_consistency": None,
        "atr_value": None, "ema_direction": "NEUTRAL", "is_confirmed": False,
        "last_updated": None,
    }


@router.get("/notifications/config")
async def get_notification_config(user=Depends(get_current_user)):
    """Get notification channel configuration."""
    return {
        "telegram_configured": False,
        "discord_configured": False,
        "telegram_chat_id": None,
        "discord_webhook_url": None,
    }


@router.get("/trading-schedule")
async def get_trading_schedule(user=Depends(get_current_user)):
    """Get current trading schedule configuration."""
    return {
        "market_open": "09:15",
        "market_close": "15:30",
        "new_trade_cutoff": "15:00",
        "auto_square_off": "15:20",
        "stock_selection": "09:10",
        "fii_dii_scrape": "19:00",
        "regime_check_interval_minutes": 15,
    }
