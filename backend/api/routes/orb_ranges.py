"""ORB range dashboard API endpoint — Story 11.1.

GET /orb-ranges returns ORB range data for a given date.
"""

import logging
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.services.orb_range_service import ORBRangeService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/orb-ranges", tags=["orb"])

_service = ORBRangeService()


@router.get("")
async def get_orb_ranges(
    date_param: Optional[date] = Query(None, alias="date"),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get ORB ranges for a given date (defaults to today)."""
    target_date = date_param or date.today()
    ranges = await _service.get_all_ranges(db, target_date)
    return [
        {
            "symbol": r.symbol,
            "trade_date": str(r.trade_date),
            "orb_high": float(r.orb_high),
            "orb_low": float(r.orb_low),
            "range_pct": float(r.range_pct),
            "breakout_high_level": float(r.breakout_high_level),
            "breakout_low_level": float(r.breakout_low_level),
            "is_valid": r.is_valid,
            "capture_start": r.capture_start.isoformat() if r.capture_start else None,
            "capture_end": r.capture_end.isoformat() if r.capture_end else None,
        }
        for r in ranges
    ]
