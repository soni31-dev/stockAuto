"""Smart time-stop — momentum-confirmed dead trade exit.

Replaces the dumb max-candle exit (Priority 6) with a tighter check:
exit a position before it drifts to AUTO_SQUAREOFF if all of the following
are true after `min_candles_open` candles:

  1. Position has been open >= `min_candles_open`.
  2. Current P&L is between -0.5R and +0.5R (no decisive move).
  3. Momentum has flipped against the position direction:
       - LONG: RSI gradient < 0 AND MACD histogram < 0
       - SHORT: RSI gradient > 0 AND MACD histogram > 0

This is intended to convert AUTO_SQUAREOFF "drift" exits into smaller,
controlled losses or breakevens.

Pure decision logic.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class SmartTimeStopConfig:
    """Configuration for smart time-stop."""

    enabled: bool = True
    min_candles_open: int = 2
    pnl_band_r: float = 0.5             # exit if -0.5R <= R <= +0.5R

    @classmethod
    def defaults(cls) -> "SmartTimeStopConfig":
        return cls()


@dataclass(frozen=True)
class SmartTimeStopDecision:
    """Decision returned by smart time-stop evaluator."""

    should_exit: bool
    reason: str
    r_multiple: float | None
    rsi_gradient: float | None
    macd_histogram: float | None


def evaluate_smart_time_stop(
    direction: str,
    entry_price: float,
    current_price: float,
    sl_distance: float,
    candles_open: int,
    rsi_gradient: float | None,
    macd_histogram: float | None,
    config: SmartTimeStopConfig | None = None,
) -> SmartTimeStopDecision:
    """Decide if smart time-stop should fire.

    Args:
        direction: "LONG" or "SHORT".
        entry_price, current_price: prices.
        sl_distance: |entry - SL| at trade open (1R per share).
        candles_open: how many full candles have elapsed since entry.
        rsi_gradient: latest RSI(t) - RSI(t-1). Positive = rising RSI.
        macd_histogram: latest MACD histogram. Positive = bullish momentum.
    """
    cfg = config if config is not None else SmartTimeStopConfig.defaults()

    if not cfg.enabled:
        return SmartTimeStopDecision(False, "DISABLED", None, rsi_gradient, macd_histogram)

    if candles_open < cfg.min_candles_open:
        return SmartTimeStopDecision(
            False, f"WITHIN_GRACE_CANDLES ({candles_open}/{cfg.min_candles_open})",
            None, rsi_gradient, macd_histogram,
        )

    if sl_distance <= 0:
        return SmartTimeStopDecision(
            False, "INVALID_SL_DISTANCE", None, rsi_gradient, macd_histogram,
        )

    if rsi_gradient is None or macd_histogram is None:
        return SmartTimeStopDecision(
            False, "INSUFFICIENT_INDICATORS", None, rsi_gradient, macd_histogram,
        )

    direction_u = direction.upper()
    if direction_u == "LONG":
        pnl_per_share = current_price - entry_price
    elif direction_u == "SHORT":
        pnl_per_share = entry_price - current_price
    else:
        return SmartTimeStopDecision(
            False, "INVALID_DIRECTION", None, rsi_gradient, macd_histogram,
        )

    r_multiple = pnl_per_share / sl_distance

    # Must be in the indecisive band
    if r_multiple > cfg.pnl_band_r:
        return SmartTimeStopDecision(
            False, f"OUTSIDE_BAND_PROFIT (R={r_multiple:.2f})",
            r_multiple, rsi_gradient, macd_histogram,
        )
    if r_multiple < -cfg.pnl_band_r:
        return SmartTimeStopDecision(
            False, f"OUTSIDE_BAND_LOSS (R={r_multiple:.2f})",
            r_multiple, rsi_gradient, macd_histogram,
        )

    # Momentum must flip against the direction
    if direction_u == "LONG":
        flipped = (rsi_gradient < 0) and (macd_histogram < 0)
    else:
        flipped = (rsi_gradient > 0) and (macd_histogram > 0)

    if not flipped:
        return SmartTimeStopDecision(
            False,
            f"MOMENTUM_INTACT (rsi_grad={rsi_gradient:.3f}, macd_hist={macd_histogram:.3f})",
            r_multiple, rsi_gradient, macd_histogram,
        )

    return SmartTimeStopDecision(
        True,
        f"SMART_TIME_STOP: drifting at R={r_multiple:.2f}, momentum flipped",
        r_multiple, rsi_gradient, macd_histogram,
    )
