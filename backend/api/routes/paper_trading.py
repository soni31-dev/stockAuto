"""Paper trading API endpoints.

Story 17.1 & 17.2: Paper Trading Mode and Performance Tracking
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.core.performance_tracker import evaluate_success_criteria
from backend.models.paper_position import PaperPosition
from backend.services.paper_trading import (
    get_open_paper_positions,
    get_paper_trading_summary,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/paper-trading", tags=["paper-trading"])


@router.get("/positions")
async def list_paper_positions(
    account_id: Optional[int] = Query(None),
    status: str = Query("OPEN"),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List paper trading positions."""
    conditions = []
    if status:
        conditions.append(PaperPosition.status == status)
    if account_id is not None:
        conditions.append(PaperPosition.account_id == account_id)

    result = await db.execute(
        select(PaperPosition)
        .where(and_(*conditions) if conditions else True)
        .order_by(PaperPosition.created_at.desc())
        .limit(100)
    )
    positions = result.scalars().all()

    return {
        "positions": [
            {
                "id": p.id,
                "account_id": p.account_id,
                "symbol": p.symbol,
                "timeframe": p.timeframe,
                "direction": p.direction,
                "quantity": p.quantity,
                "entry_price": p.entry_price,
                "current_price": p.current_price,
                "stop_loss": p.stop_loss,
                "status": p.status,
                "pnl": p.pnl,
                "pnl_percent": p.pnl_percent,
                "pattern_name": p.pattern_name,
                "confidence_score": p.confidence_score,
                "slippage_applied": p.slippage_applied,
                "entry_time": p.entry_time.isoformat() if p.entry_time else None,
                "exit_time": p.exit_time.isoformat() if p.exit_time else None,
                "exit_reason": p.exit_reason,
            }
            for p in positions
        ],
        "count": len(positions),
    }


@router.get("/summary")
async def paper_trading_summary(
    account_id: Optional[int] = Query(None),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get paper trading P&L summary."""
    return await get_paper_trading_summary(db, account_id=account_id)


@router.get("/success-criteria")
async def success_criteria_report(
    account_id: Optional[int] = Query(None),
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Evaluate paper trading performance against 5 success criteria.

    Story 17.2: Performance Tracking Against 5 Success Criteria
    """
    conditions = [PaperPosition.status == "CLOSED"]
    if account_id is not None:
        conditions.append(PaperPosition.account_id == account_id)

    result = await db.execute(
        select(PaperPosition).where(and_(*conditions))
        .order_by(PaperPosition.entry_time)
    )
    closed_positions = result.scalars().all()

    trades = [
        {
            "pnl": p.pnl or 0,
            "entry_time": p.entry_time,
            "entry_price": p.entry_price,
            "stop_loss": p.stop_loss,
            "quantity": p.quantity,
        }
        for p in closed_positions
    ]

    report = evaluate_success_criteria(trades, account_id=account_id)
    return report.to_dict()
