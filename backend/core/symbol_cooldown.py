"""Per-symbol loss cooldown.

After a single trade loses more than `loss_r_threshold` R-multiples or more
than `loss_pct_threshold` of capital, the symbol is locked for
`cooldown_days` trading days. This prevents repeat entries into a name that
just produced a tail-loss event.

Trading days = days where the equities market was open. For simplicity here
we count calendar days; the IST schedule already excludes weekends because
the orchestrator only fires market-hours jobs. Holidays are accepted as
slightly conservative (the cooldown can extend by 1 day across a holiday).

Pure decision logic; DB helper at the bottom.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class SymbolCooldownConfig:
    """Configuration for per-symbol loss cooldown."""

    enabled: bool = True
    loss_r_threshold: float = 1.5            # > 1.5R loss triggers cooldown
    loss_pct_of_capital: float = 0.01        # OR > 1% of capital
    cooldown_days: int = 3

    @classmethod
    def defaults(cls) -> "SymbolCooldownConfig":
        return cls()


@dataclass(frozen=True)
class CooldownDecision:
    """Decision for a single symbol."""

    symbol: str
    blocked: bool
    reason: str
    last_loss_pnl: float | None = None
    last_loss_r: float | None = None
    cooldown_until: datetime | None = None


def _normalize_symbol(symbol: str) -> str:
    """Lowercase and strip exchange suffix for matching.

    'NSE:RELIANCE-EQ' → 'reliance'
    """
    s = symbol.upper()
    s = re.sub(r"^[A-Z]+:", "", s)         # strip exchange
    s = re.sub(r"-EQ$", "", s)             # strip -EQ suffix
    return s.strip().lower()


def evaluate_cooldown(
    symbol: str,
    last_big_loss_pnl: float | None,
    last_big_loss_r: float | None,
    last_loss_at: datetime | None,
    capital: float,
    config: SymbolCooldownConfig | None = None,
    now: datetime | None = None,
) -> CooldownDecision:
    """Decide whether a symbol is in cooldown.

    Args:
        last_big_loss_pnl: Most recent loss P&L (negative number) or None.
        last_big_loss_r: That loss in R-multiples (positive number) or None.
        last_loss_at: When that loss occurred.
        capital: Account capital (for pct threshold).
    """
    cfg = config if config is not None else SymbolCooldownConfig.defaults()
    now_dt = now if now is not None else datetime.now(IST)

    if not cfg.enabled:
        return CooldownDecision(symbol=symbol, blocked=False, reason="DISABLED")

    if last_loss_at is None or last_big_loss_pnl is None:
        return CooldownDecision(symbol=symbol, blocked=False, reason="NO_LOSS_HISTORY")

    # Determine if the prior loss was big enough to trigger cooldown
    triggers_r = last_big_loss_r is not None and last_big_loss_r >= cfg.loss_r_threshold
    pct_of_capital = (
        abs(last_big_loss_pnl) / capital
        if capital and capital > 0 else 0.0
    )
    triggers_pct = pct_of_capital >= cfg.loss_pct_of_capital

    if not (triggers_r or triggers_pct):
        return CooldownDecision(
            symbol=symbol,
            blocked=False,
            reason="LOSS_BELOW_THRESHOLD",
            last_loss_pnl=last_big_loss_pnl,
            last_loss_r=last_big_loss_r,
        )

    cooldown_until = last_loss_at + timedelta(days=cfg.cooldown_days)
    if now_dt >= cooldown_until:
        return CooldownDecision(
            symbol=symbol,
            blocked=False,
            reason="COOLDOWN_EXPIRED",
            last_loss_pnl=last_big_loss_pnl,
            last_loss_r=last_big_loss_r,
            cooldown_until=cooldown_until,
        )

    reason_parts = []
    if triggers_r:
        reason_parts.append(f"loss={last_big_loss_r:.2f}R")
    if triggers_pct:
        reason_parts.append(f"loss={pct_of_capital*100:.2f}% of capital")
    reason = "SYMBOL_COOLDOWN: " + ", ".join(reason_parts)

    return CooldownDecision(
        symbol=symbol,
        blocked=True,
        reason=reason,
        last_loss_pnl=last_big_loss_pnl,
        last_loss_r=last_big_loss_r,
        cooldown_until=cooldown_until,
    )


# ---------------------------------------------------------------------------
# DB helper — fetch most recent big loss per symbol
# ---------------------------------------------------------------------------


async def fetch_last_big_loss(
    session,
    symbol: str,
    config: SymbolCooldownConfig,
    capital: float,
) -> tuple[float | None, float | None, datetime | None]:
    """Find the most recent qualifying loss for a symbol from paper_positions.

    Returns (loss_pnl, loss_r, occurred_at) or (None, None, None) if no
    qualifying loss exists in the cooldown window.
    """
    from sqlalchemy import text

    # Look back enough days to capture any active cooldown
    lookback_days = max(config.cooldown_days * 2, 7)

    result = await session.execute(
        text("""
            SELECT pnl, entry_price, stop_loss, exit_time
            FROM paper_positions
            WHERE status = 'CLOSED'
              AND symbol = :symbol
              AND pnl IS NOT NULL AND pnl < 0
              AND exit_time > now() - make_interval(days => :lookback)
            ORDER BY exit_time DESC
            LIMIT 5
        """),
        {"symbol": symbol, "lookback": lookback_days},
    )
    return pick_big_loss(result.fetchall(), config, capital)


def pick_big_loss(
    rows: list, config: SymbolCooldownConfig, capital: float,
) -> tuple[float | None, float | None, datetime | None]:
    """The big loss among a symbol's recent losing trades, newest first."""
    if not rows:
        return (None, None, None)

    # Find the most recent loss that qualifies as "big"
    for r in rows:
        pnl = float(r.pnl or 0)
        if pnl >= 0:
            continue
        sl_distance = abs(float(r.entry_price or 0) - float(r.stop_loss or 0))
        # R-multiple per share = |pnl| / quantity / sl_distance ; we only have
        # aggregate pnl so we approximate using pct_of_capital as the dominant
        # gate. Provide an R proxy: if entry_price > 0 and sl_distance > 0,
        # compute R = |pnl_per_share| / sl_distance using pnl / quantity.
        # (Quantity isn't selected; the pct-of-capital gate is the primary trigger.)
        loss_r: float | None = None
        if sl_distance > 0 and capital > 0:
            # Conservative R approximation: |pnl| / (capital * 1% per R)
            risk_amount_1r = capital * 0.01
            if risk_amount_1r > 0:
                loss_r = abs(pnl) / risk_amount_1r

        triggers_r = (
            loss_r is not None and loss_r >= config.loss_r_threshold
        )
        triggers_pct = (
            capital > 0
            and abs(pnl) / capital >= config.loss_pct_of_capital
        )
        if triggers_r or triggers_pct:
            return (pnl, loss_r, r.exit_time)

    return (None, None, None)
