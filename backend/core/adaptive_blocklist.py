"""Adaptive pattern blocklist — auto-disable losing patterns.

Computes rolling win rate per (pattern, timeframe) from paper_positions and
blocks patterns whose recent performance is poor. Periodic probes reactivate
blocked patterns so an improving regime is not missed forever.

Decision rule (per pattern+timeframe):
  - Look at the last `lookback_trades` CLOSED paper trades.
  - If sample >= `min_sample`, compute win_rate = wins / total.
  - If win_rate < `min_winrate_pct`, block for `cooldown_days` trading days.
  - After cooldown, allow ONE probe trade. If probe wins, reactivate fully.
    If it loses, extend cooldown.

Pure decision logic — caller passes in stats; this module does no DB I/O.
A separate fetch helper is provided for the SQLAlchemy session, but the
core BlocklistEngine is unit-testable without a database.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class BlocklistConfig:
    """Configuration for adaptive blocklist.

    Defaults tuned to catch severely-broken patterns early without blocking
    winners on the Apr-2026 backtest data:
      - min_sample=4: fire after just 4 trades (catches Morning Star 15M's 0/4)
      - min_winrate_pct=20: only block patterns losing 4+ out of 5 trades
      - lookback_trades=20: rolling window for win-rate calc
      - cooldown_days=5: probe block again after 5 days
    """

    enabled: bool = True
    lookback_trades: int = 20
    min_sample: int = 4
    min_winrate_pct: float = 20.0
    cooldown_days: int = 5

    @classmethod
    def defaults(cls) -> "BlocklistConfig":
        return cls()


@dataclass(frozen=True)
class PatternStats:
    """Rolling stats for a single (pattern, timeframe) pair."""

    pattern_name: str
    timeframe: str
    total_trades: int
    wins: int
    losses: int
    last_trade_at: datetime | None
    win_rate_pct: float


@dataclass(frozen=True)
class BlocklistDecision:
    """Decision for a single (pattern, timeframe) pair."""

    pattern_name: str
    timeframe: str
    blocked: bool
    reason: str
    win_rate_pct: float
    sample_size: int
    cooldown_until: date | None = None


class BlocklistEngine:
    """Decides whether a pattern should be blocked based on recent stats.

    Stateless — caller provides stats; engine returns a decision.
    """

    def __init__(self, config: BlocklistConfig | None = None) -> None:
        self.config = config if config is not None else BlocklistConfig.defaults()

    def evaluate(
        self,
        stats: PatternStats,
        now: datetime | None = None,
    ) -> BlocklistDecision:
        """Return a BlocklistDecision for one (pattern, timeframe) stats row."""
        if not self.config.enabled:
            return BlocklistDecision(
                pattern_name=stats.pattern_name,
                timeframe=stats.timeframe,
                blocked=False,
                reason="DISABLED",
                win_rate_pct=stats.win_rate_pct,
                sample_size=stats.total_trades,
            )

        # Insufficient sample → always allow
        if stats.total_trades < self.config.min_sample:
            return BlocklistDecision(
                pattern_name=stats.pattern_name,
                timeframe=stats.timeframe,
                blocked=False,
                reason="INSUFFICIENT_SAMPLE",
                win_rate_pct=stats.win_rate_pct,
                sample_size=stats.total_trades,
            )

        # Above threshold → allow
        if stats.win_rate_pct >= self.config.min_winrate_pct:
            return BlocklistDecision(
                pattern_name=stats.pattern_name,
                timeframe=stats.timeframe,
                blocked=False,
                reason="WIN_RATE_OK",
                win_rate_pct=stats.win_rate_pct,
                sample_size=stats.total_trades,
            )

        # Below threshold → block, with probe-after-cooldown semantics.
        # Probe: if last trade is older than cooldown, allow one trade through.
        now_dt = now if now is not None else datetime.now(IST)
        cooldown_until: date | None = None
        if stats.last_trade_at is not None:
            elapsed = now_dt - stats.last_trade_at
            cooldown_until = (
                stats.last_trade_at + timedelta(days=self.config.cooldown_days)
            ).date()
            if elapsed >= timedelta(days=self.config.cooldown_days):
                # Probe window — allow one trade
                return BlocklistDecision(
                    pattern_name=stats.pattern_name,
                    timeframe=stats.timeframe,
                    blocked=False,
                    reason="PROBE_AFTER_COOLDOWN",
                    win_rate_pct=stats.win_rate_pct,
                    sample_size=stats.total_trades,
                    cooldown_until=cooldown_until,
                )

        return BlocklistDecision(
            pattern_name=stats.pattern_name,
            timeframe=stats.timeframe,
            blocked=True,
            reason=f"WIN_RATE_BELOW_THRESHOLD ({stats.win_rate_pct:.1f}% < {self.config.min_winrate_pct:.1f}%)",
            win_rate_pct=stats.win_rate_pct,
            sample_size=stats.total_trades,
            cooldown_until=cooldown_until,
        )

    def evaluate_batch(
        self,
        all_stats: Iterable[PatternStats],
        now: datetime | None = None,
    ) -> dict[tuple[str, str], BlocklistDecision]:
        """Evaluate many stats rows; return dict keyed by (pattern, timeframe)."""
        decisions: dict[tuple[str, str], BlocklistDecision] = {}
        for s in all_stats:
            decisions[(s.pattern_name, s.timeframe)] = self.evaluate(s, now=now)
        return decisions


# ---------------------------------------------------------------------------
# DB helper — fetch rolling stats from paper_positions
# ---------------------------------------------------------------------------


_SUFFIX = r"\s*\([^)]+\)\s*$"       # "Hammer (15M)" is the Hammer pattern


async def fetch_pattern_history(
    session, config: BlocklistConfig, before: datetime | None = None,
) -> list[tuple]:
    """The last ``lookback_trades`` closed paper trades of every (pattern,
    timeframe), as (pattern, timeframe, pnl, exit_time). ``before`` leaves out
    what was closed from then on, for a replay of the past."""
    from sqlalchemy import text

    earlier = "AND exit_time < :before" if before else ""
    query = text(f"""
        WITH ranked AS (
            SELECT
                regexp_replace(pattern_name, '\\s*\\([^)]+\\)\\s*$', '') AS base_pattern,
                timeframe,
                pnl,
                exit_time,
                ROW_NUMBER() OVER (
                    PARTITION BY
                        regexp_replace(pattern_name, '\\s*\\([^)]+\\)\\s*$', ''),
                        timeframe
                    ORDER BY exit_time DESC NULLS LAST
                ) AS rn
            FROM paper_positions
            WHERE status = 'CLOSED'
              AND pnl IS NOT NULL
              AND pattern_name IS NOT NULL
              {earlier}
        )
        SELECT base_pattern, timeframe, pnl, exit_time FROM ranked WHERE rn <= :lookback
    """)
    params = {"lookback": config.lookback_trades}
    if before:
        params["before"] = before
    return [tuple(row) for row in (await session.execute(query, params)).fetchall()]


def pattern_stats(history: Iterable[tuple], config: BlocklistConfig) -> list[PatternStats]:
    """Rolling stats per (pattern, timeframe) from closed trades as
    ``fetch_pattern_history`` gives them."""
    trades: dict[tuple[str, str], list] = {}
    for name, timeframe, pnl, at in history:
        trades.setdefault((re.sub(_SUFFIX, "", name), timeframe), []).append((at, pnl))

    stats: list[PatternStats] = []
    oldest = datetime.min.replace(tzinfo=IST)
    for (name, timeframe), rows in trades.items():
        rows.sort(key=lambda r: r[0] or oldest, reverse=True)
        last = rows[:config.lookback_trades]
        wins = sum(1 for _, pnl in last if pnl > 0)
        stats.append(PatternStats(
            pattern_name=name,
            timeframe=timeframe,
            total_trades=len(last),
            wins=wins,
            losses=len(last) - wins,
            last_trade_at=last[0][0],
            win_rate_pct=wins / len(last) * 100.0,
        ))
    return stats


def is_pattern_blocked(
    decisions: dict[tuple[str, str], BlocklistDecision],
    pattern_name: str,
    timeframe: str,
) -> tuple[bool, str]:
    """Convenience lookup. Returns (blocked, reason)."""
    base = re.sub(_SUFFIX, "", pattern_name).strip()
    decision = decisions.get((base, timeframe))
    if decision is None:
        return (False, "NO_HISTORY")
    return (decision.blocked, decision.reason)
