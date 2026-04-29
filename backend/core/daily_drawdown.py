"""Daily drawdown circuit breaker.

If realised + open paper P&L hits `daily_loss_pct` of starting capital,
new entries are blocked for the rest of the day. Existing positions are
left to be managed by exit_manager (the goal is to stop new bleeding,
not to liquidate).

State is in-memory + DB-backed (today's status is queryable from
paper_positions; nothing else needs to be persisted because the trigger
re-evaluates each scan).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class DrawdownConfig:
    """Configuration for daily drawdown circuit breaker.

    Defaults tightened to -1.0% based on backtest analysis: closest day to
    triggering in 14 days was Apr 20 at -0.61%. The 1.5% threshold gave too
    much rope; 1.0% still leaves a 39bp margin while catching tail-risk days
    earlier.
    """

    enabled: bool = True
    daily_loss_pct: float = 0.010            # 1.0% of capital — tightened
    daily_warning_pct: float = 0.007         # 0.7% triggers warning

    @classmethod
    def defaults(cls) -> "DrawdownConfig":
        return cls()


@dataclass(frozen=True)
class DrawdownDecision:
    """Result of drawdown evaluation."""

    blocked: bool
    warning: bool
    reason: str
    daily_pnl: float
    capital: float
    loss_pct: float
    threshold_pct: float


def evaluate_drawdown(
    daily_pnl: float,
    capital: float,
    config: DrawdownConfig | None = None,
) -> DrawdownDecision:
    """Pure decision: block new entries if daily loss exceeds threshold.

    daily_pnl is realized + unrealized P&L for today (negative when in loss).
    """
    cfg = config if config is not None else DrawdownConfig.defaults()

    if not cfg.enabled or capital <= 0:
        return DrawdownDecision(
            blocked=False, warning=False, reason="DISABLED_OR_NO_CAPITAL",
            daily_pnl=daily_pnl, capital=capital, loss_pct=0.0,
            threshold_pct=cfg.daily_loss_pct,
        )

    if daily_pnl >= 0:
        return DrawdownDecision(
            blocked=False, warning=False, reason="POSITIVE_PNL",
            daily_pnl=daily_pnl, capital=capital, loss_pct=0.0,
            threshold_pct=cfg.daily_loss_pct,
        )

    loss_pct = abs(daily_pnl) / capital

    if loss_pct >= cfg.daily_loss_pct:
        return DrawdownDecision(
            blocked=True, warning=True,
            reason=f"DAILY_DRAWDOWN_LIMIT: loss {loss_pct*100:.2f}% >= {cfg.daily_loss_pct*100:.2f}%",
            daily_pnl=daily_pnl, capital=capital, loss_pct=loss_pct,
            threshold_pct=cfg.daily_loss_pct,
        )

    if loss_pct >= cfg.daily_warning_pct:
        return DrawdownDecision(
            blocked=False, warning=True,
            reason=f"DAILY_DRAWDOWN_WARNING: loss {loss_pct*100:.2f}%",
            daily_pnl=daily_pnl, capital=capital, loss_pct=loss_pct,
            threshold_pct=cfg.daily_loss_pct,
        )

    return DrawdownDecision(
        blocked=False, warning=False, reason="WITHIN_LIMIT",
        daily_pnl=daily_pnl, capital=capital, loss_pct=loss_pct,
        threshold_pct=cfg.daily_loss_pct,
    )


# ---------------------------------------------------------------------------
# DB helper — compute today's combined P&L
# ---------------------------------------------------------------------------


async def fetch_today_pnl(session, account_id: int | None = None) -> float:
    """Compute today's realized + unrealized paper P&L (IST day boundary).

    Realized: sum(pnl) for trades CLOSED today.
    Unrealized: sum(pnl) for OPEN trades (live mark via current_price).
    """
    from sqlalchemy import text

    today_ist = datetime.now(IST).date()
    params: dict = {"today": today_ist}
    account_clause = ""
    if account_id is not None:
        account_clause = "AND account_id = :account_id"
        params["account_id"] = account_id

    realized_result = await session.execute(
        text(f"""
            SELECT COALESCE(SUM(pnl), 0) AS realized
            FROM paper_positions
            WHERE status = 'CLOSED'
              AND (exit_time AT TIME ZONE 'Asia/Kolkata')::date = :today
              {account_clause}
        """),
        params,
    )
    realized = float(realized_result.scalar() or 0)

    unrealized_result = await session.execute(
        text(f"""
            SELECT COALESCE(SUM(pnl), 0) AS unrealized
            FROM paper_positions
            WHERE status = 'OPEN'
              {account_clause}
        """),
        params,
    )
    unrealized = float(unrealized_result.scalar() or 0)

    return realized + unrealized
