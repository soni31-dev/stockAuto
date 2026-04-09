"""API routes for daily watchlist, FII/DII data, market regime,
notification config, and trading schedule."""

import logging
from fastapi import APIRouter, Depends

from backend.api.dependencies import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(tags=["watchlist"])


@router.get("/watchlist")
async def get_daily_watchlist(user=Depends(get_current_user)):
    """Get today's daily watchlist from stock selection."""
    # Will be populated when stock selection runs at 9:10 AM
    return {"watchlist": [], "generated_at": None, "total": 0}


@router.get("/fii-dii")
async def get_fii_dii_data(user=Depends(get_current_user)):
    """Get latest FII/DII institutional flow data and bias."""
    return {
        "latest": None,
        "bias": "NEUTRAL",
        "last_updated": None,
    }


@router.get("/market-regime")
async def get_market_regime(user=Depends(get_current_user)):
    """Get current market regime classification."""
    return {
        "regime": "NEUTRAL",
        "adx_value": None,
        "vwap_consistency": None,
        "atr_value": None,
        "ema_direction": "NEUTRAL",
        "is_confirmed": False,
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
