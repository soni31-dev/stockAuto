"""Backtest performance metrics calculator.

Story 15.3: Performance Metrics and Per-Pattern Analysis
Computes overall, per-pattern, and per-timeframe statistics from backtest trades.
"""

import logging
import math
from collections import defaultdict
from typing import Any

logger = logging.getLogger(__name__)


def calculate_sharpe_ratio(
    pnl_values: list[float], risk_free_rate: float = 0.06, trading_days: int = 252
) -> float:
    """Calculate annualized Sharpe ratio from daily P&L values.

    Args:
        pnl_values: List of per-trade P&L values.
        risk_free_rate: Annual risk-free rate (default 6% for India).
        trading_days: Trading days per year.

    Returns:
        Annualized Sharpe ratio.
    """
    if len(pnl_values) < 2:
        return 0.0

    avg_return = sum(pnl_values) / len(pnl_values)
    variance = sum((r - avg_return) ** 2 for r in pnl_values) / (len(pnl_values) - 1)
    std_dev = math.sqrt(variance) if variance > 0 else 0.0

    if std_dev == 0:
        return 0.0

    daily_rf = risk_free_rate / trading_days
    sharpe = (avg_return - daily_rf) / std_dev
    return round(sharpe * math.sqrt(trading_days), 2)


def calculate_max_consecutive(wins_losses: list[bool]) -> tuple[int, int]:
    """Calculate max consecutive wins and max consecutive losses.

    Args:
        wins_losses: List of booleans (True=win, False=loss).

    Returns:
        Tuple of (max_consecutive_wins, max_consecutive_losses).
    """
    if not wins_losses:
        return 0, 0

    max_wins = max_losses = 0
    current_wins = current_losses = 0

    for is_win in wins_losses:
        if is_win:
            current_wins += 1
            current_losses = 0
            max_wins = max(max_wins, current_wins)
        else:
            current_losses += 1
            current_wins = 0
            max_losses = max(max_losses, current_losses)

    return max_wins, max_losses


def calculate_max_drawdown(equity_curve: list[dict[str, Any]]) -> float:
    """Calculate maximum drawdown percentage from equity curve."""
    if not equity_curve:
        return 0.0

    peak = equity_curve[0].get("equity", 0)
    max_dd = 0.0

    for point in equity_curve:
        equity = point.get("equity", 0)
        if equity > peak:
            peak = equity
        if peak > 0:
            dd = (peak - equity) / peak * 100
            max_dd = max(max_dd, dd)

    return round(max_dd, 2)


def _group_stats(trades: list[dict], group_key: str) -> dict[str, dict[str, Any]]:
    """Compute stats grouped by a trade field."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for t in trades:
        key = t.get(group_key, "unknown")
        groups[key].append(t)

    result = {}
    for key, group_trades in sorted(groups.items()):
        wins = [t for t in group_trades if t.get("pnl", 0) > 0]
        total_pnl = sum(t.get("pnl", 0) for t in group_trades)
        result[key] = {
            "trade_count": len(group_trades),
            "win_count": len(wins),
            "loss_count": len(group_trades) - len(wins),
            "win_rate": round(len(wins) / len(group_trades) * 100, 2) if group_trades else 0,
            "total_pnl": round(total_pnl, 2),
            "avg_pnl": round(total_pnl / len(group_trades), 2) if group_trades else 0,
        }
    return result


def compute_backtest_metrics(
    trades: list[dict[str, Any]],
    equity_curve: list[dict[str, Any]] | None = None,
    initial_capital: float = 100000.0,
) -> dict[str, Any]:
    """Compute comprehensive backtest performance metrics.

    Args:
        trades: List of closed trade dicts from BacktestEngine.
        equity_curve: List of equity curve points.
        initial_capital: Starting capital.

    Returns:
        Complete metrics dict with overall, per-pattern, and per-timeframe stats.
    """
    if not trades:
        return {
            "overall": {
                "total_trades": 0,
                "winning_trades": 0,
                "losing_trades": 0,
                "win_rate": 0.0,
                "total_pnl": 0.0,
                "avg_pnl_per_trade": 0.0,
                "max_drawdown": 0.0,
                "sharpe_ratio": 0.0,
                "max_consecutive_wins": 0,
                "max_consecutive_losses": 0,
                "profit_factor": 0.0,
                "initial_capital": initial_capital,
                "final_capital": initial_capital,
                "return_pct": 0.0,
            },
            "per_pattern": {},
            "per_timeframe": {},
            "equity_curve": equity_curve or [],
        }

    # Overall metrics
    pnl_values = [t.get("pnl", 0) for t in trades]
    wins = [t for t in trades if t.get("pnl", 0) > 0]
    losses = [t for t in trades if t.get("pnl", 0) <= 0]
    total_pnl = sum(pnl_values)
    final_capital = initial_capital + total_pnl

    gross_profit = sum(t["pnl"] for t in wins) if wins else 0
    gross_loss = abs(sum(t["pnl"] for t in losses)) if losses else 0

    win_loss_sequence = [t.get("pnl", 0) > 0 for t in trades]
    max_cons_wins, max_cons_losses = calculate_max_consecutive(win_loss_sequence)

    max_dd = calculate_max_drawdown(equity_curve) if equity_curve else 0.0

    overall = {
        "total_trades": len(trades),
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "win_rate": round(len(wins) / len(trades) * 100, 2),
        "total_pnl": round(total_pnl, 2),
        "avg_pnl_per_trade": round(total_pnl / len(trades), 2),
        "max_drawdown": max_dd,
        "sharpe_ratio": calculate_sharpe_ratio(pnl_values),
        "max_consecutive_wins": max_cons_wins,
        "max_consecutive_losses": max_cons_losses,
        "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss > 0 else float("inf"),
        "initial_capital": initial_capital,
        "final_capital": round(final_capital, 2),
        "return_pct": round((final_capital - initial_capital) / initial_capital * 100, 2),
    }

    # Per-pattern and per-timeframe stats
    per_pattern = _group_stats(trades, "pattern_name")
    per_timeframe = _group_stats(trades, "timeframe")

    metrics = {
        "overall": overall,
        "per_pattern": per_pattern,
        "per_timeframe": per_timeframe,
        "equity_curve": equity_curve or [],
    }

    logger.info(
        "Metrics computed: %d trades, %.1f%% win rate, P&L=%.2f, Sharpe=%.2f",
        overall["total_trades"], overall["win_rate"],
        overall["total_pnl"], overall["sharpe_ratio"],
    )
    return metrics
