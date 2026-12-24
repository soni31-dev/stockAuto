"""The one exit decision for an open position, paper or live.

Pure: no I/O. Callers gather the facts, ask ``decide_exit`` and carry the
answer out their own way (simulated fill, or orders at FYERS).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from backend.core.tick_size import round_stop

STOP_LOSS, PARTIAL_1R = "STOP_LOSS", "PARTIAL_1R"


@dataclass(frozen=True)
class ExitDecision:
    reason: str | None = None       # None: nothing is exited
    price: float = 0.0              # where an exit is expected to fill
    quantity: int = 0               # shares to exit
    new_stop: float | None = None   # tighten the stop to this
    trail_from: list | None = None  # the candle a trailing new_stop came from
    r: float = 0.0                  # profit now, in units of the risk taken


def target_reason(target_r) -> str:
    return f"TARGET_{float(target_r):g}R"


def trail_level(symbol: str, direction: str, stop: float, candle: list) -> float | None:
    """The stop behind ``candle`` (its low for a long, high for a short), if tighter."""
    long = direction.upper() == "LONG"
    level = float(round_stop(symbol, candle[3] if long else candle[2], direction))
    return level if (level > float(stop) if long else level < float(stop)) else None


def decide_exit(
    *, symbol: str, direction: str, entry: float, stop: float, risk: float,
    target_r: float, price: float, quantity: int,
    partial_exit: bool, partial_done: bool, trailing: bool,
    candles: Callable[[], list],
) -> ExitDecision:
    """What to do with a position at ``price``.

    ``risk`` is the entry-to-stop distance fixed at entry (1R); the stop trails
    but R does not. In order: stop, target, half at 1R, trailing.
    ``candles`` gives today's 5-minute rows, the last one still forming. It is
    asked only when trailing needs them: no data call delays an exit.
    """
    long = direction.upper() == "LONG"
    entry, stop, price = float(entry), float(stop), float(price)
    risk = float(risk) if risk and float(risk) > 0 else entry * 0.003
    r = (price - entry if long else entry - price) / risk

    if price <= stop if long else price >= stop:
        return ExitDecision(STOP_LOSS, stop, quantity, r=r)
    if r >= float(target_r) - 1e-9:
        return ExitDecision(target_reason(target_r), price, quantity, r=r)
    if partial_exit and not partial_done and r >= 1.0 - 1e-9 and quantity > 1:
        # The rest moves to breakeven (live rounds it to a tick when it places it).
        return ExitDecision(PARTIAL_1R, price, quantity // 2, new_stop=entry, r=r)

    if trailing and r >= 1.0 - 1e-9:
        rows = candles()
        if len(rows) >= 2:
            level = trail_level(symbol, direction, stop, rows[-2])
            if level is not None:
                return ExitDecision(new_stop=level, trail_from=rows[-2], r=r)

    return ExitDecision(r=r)
