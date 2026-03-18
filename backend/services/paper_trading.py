"""Paper trading service with realistic fills and slippage simulation.

Story 17.1: Paper Trading Mode with Realistic Fills and Slippage
"""

import asyncio
import logging
import random
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.paper_position import PaperPosition

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

# Slippage configuration
SLIPPAGE_LIQUID = 0.0005     # 0.05% for liquid stocks
SLIPPAGE_ILLIQUID = 0.0015   # 0.15% for illiquid stocks
LIQUID_VOLUME_THRESHOLD = 500000  # Average daily volume threshold

# Fill latency range (milliseconds)
MIN_LATENCY_MS = 500
MAX_LATENCY_MS = 2000


def calculate_slippage(
    price: float,
    direction: str,
    is_liquid: bool = True,
) -> tuple[float, float]:
    """Calculate fill price with realistic slippage.

    Args:
        price: Original order price.
        direction: 'LONG' or 'SHORT'.
        is_liquid: Whether the stock is liquid (affects slippage %).

    Returns:
        Tuple of (fill_price, slippage_amount).
    """
    slippage_pct = SLIPPAGE_LIQUID if is_liquid else SLIPPAGE_ILLIQUID

    # Randomize within the slippage range
    actual_slippage = random.uniform(0, slippage_pct)

    # For LONG entries, slippage increases price; for exits, decreases
    if direction == "LONG":
        fill_price = price * (1 + actual_slippage)
    else:
        fill_price = price * (1 - actual_slippage)

    slippage_amount = abs(fill_price - price)
    return round(fill_price, 2), round(slippage_amount, 2)


def simulate_fill_latency() -> int:
    """Simulate realistic fill latency in milliseconds."""
    return random.randint(MIN_LATENCY_MS, MAX_LATENCY_MS)


async def open_paper_position(
    db: AsyncSession,
    account_id: int,
    symbol: str,
    timeframe: str,
    direction: str,
    quantity: int,
    price: float,
    stop_loss: float | None = None,
    target_price: float | None = None,
    confidence_score: float | None = None,
    pattern_name: str | None = None,
    is_liquid: bool = True,
    simulate_latency: bool = True,
) -> PaperPosition:
    """Open a new paper trading position with simulated fill.

    The fill price includes realistic slippage and latency simulation.
    Set simulate_latency=False for API/test contexts to avoid blocking.
    """
    # Simulate fill latency (skippable for API calls)
    latency_ms = simulate_fill_latency()
    if simulate_latency:
        await asyncio.sleep(latency_ms / 1000.0)

    # Calculate fill with slippage
    fill_price, slippage = calculate_slippage(price, direction, is_liquid)

    position = PaperPosition(
        account_id=account_id,
        symbol=symbol,
        timeframe=timeframe,
        direction=direction,
        quantity=quantity,
        entry_price=fill_price,
        current_price=fill_price,
        stop_loss=stop_loss,
        target_price=target_price,
        confidence_score=confidence_score,
        pattern_name=pattern_name,
        status="OPEN",
        slippage_applied=slippage,
        fill_latency_ms=latency_ms,
    )
    db.add(position)
    await db.commit()
    await db.refresh(position)

    logger.info(
        "Paper position opened: %s %s %d @ %.2f (slippage: %.2f, latency: %dms) account=%d",
        direction, symbol, quantity, fill_price, slippage, latency_ms, account_id,
    )
    return position


async def close_paper_position(
    db: AsyncSession,
    position_id: int,
    exit_price: float,
    exit_reason: str = "manual",
    is_liquid: bool = True,
    simulate_latency: bool = True,
) -> PaperPosition | None:
    """Close a paper position with simulated exit fill."""
    result = await db.execute(
        select(PaperPosition).where(
            and_(PaperPosition.id == position_id, PaperPosition.status == "OPEN")
        )
    )
    position = result.scalar_one_or_none()
    if not position:
        return None

    # Simulate exit fill (skippable for API calls)
    latency_ms = simulate_fill_latency()
    if simulate_latency:
        await asyncio.sleep(latency_ms / 1000.0)

    # For exits, slippage works against us
    exit_direction = "SHORT" if position.direction == "LONG" else "LONG"
    fill_price, slippage = calculate_slippage(exit_price, exit_direction, is_liquid)

    # Calculate P&L
    if position.direction == "LONG":
        pnl = (fill_price - position.entry_price) * position.quantity
    else:
        pnl = (position.entry_price - fill_price) * position.quantity

    pnl_pct = (pnl / (position.entry_price * position.quantity)) * 100

    position.status = "CLOSED"
    position.exit_price = fill_price
    position.exit_time = datetime.now(IST)
    position.exit_reason = exit_reason
    position.pnl = round(pnl, 2)
    position.pnl_percent = round(pnl_pct, 4)
    position.slippage_applied = position.slippage_applied + slippage

    await db.commit()
    await db.refresh(position)

    logger.info(
        "Paper position closed: %s P&L=%.2f (%.2f%%) reason=%s account=%d",
        position.symbol, pnl, pnl_pct, exit_reason, position.account_id,
    )
    return position


async def get_open_paper_positions(
    db: AsyncSession,
    account_id: int | None = None,
) -> list[PaperPosition]:
    """Get all open paper positions, optionally filtered by account."""
    conditions = [PaperPosition.status == "OPEN"]
    if account_id is not None:
        conditions.append(PaperPosition.account_id == account_id)

    result = await db.execute(
        select(PaperPosition)
        .where(and_(*conditions))
        .order_by(PaperPosition.entry_time.desc())
    )
    return list(result.scalars().all())


async def get_paper_trading_summary(
    db: AsyncSession,
    account_id: int | None = None,
) -> dict[str, Any]:
    """Get paper trading P&L summary."""
    conditions = [PaperPosition.status == "CLOSED"]
    if account_id is not None:
        conditions.append(PaperPosition.account_id == account_id)

    result = await db.execute(
        select(PaperPosition).where(and_(*conditions))
    )
    closed = list(result.scalars().all())

    if not closed:
        return {
            "total_trades": 0,
            "winning_trades": 0,
            "losing_trades": 0,
            "total_pnl": 0.0,
            "win_rate": 0.0,
            "avg_pnl": 0.0,
        }

    wins = [p for p in closed if (p.pnl or 0) > 0]
    total_pnl = sum(p.pnl or 0 for p in closed)

    return {
        "total_trades": len(closed),
        "winning_trades": len(wins),
        "losing_trades": len(closed) - len(wins),
        "total_pnl": round(total_pnl, 2),
        "win_rate": round(len(wins) / len(closed) * 100, 2),
        "avg_pnl": round(total_pnl / len(closed), 2),
    }
