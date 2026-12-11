"""Round prices to a tradable NSE tick.

An order at a price off the tick is rejected. That matters most for the
protective stop: a rejected stop makes the executor emergency-exit the entry.

NSE ticks are price-banded and set from a month-end close, so near a band
edge the live price alone can't tell which applies. Every coarser tick is a
multiple of the finer ones, so this errs coarse (15% early) and never goes
below ₹0.05 — the result is valid under either band.
"""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

# (price from which the tick applies, tick)
_BANDS = (
    (Decimal("20000"), Decimal("5")),
    (Decimal("10000"), Decimal("1")),
    (Decimal("5000"), Decimal("0.50")),
    (Decimal("1000"), Decimal("0.10")),
)
_MIN_TICK = Decimal("0.05")
_EDGE_MARGIN = Decimal("0.85")


def tick_for(price) -> Decimal:
    p = Decimal(str(price))
    for start, tick in _BANDS:
        if p >= start * _EDGE_MARGIN:
            return tick
    return _MIN_TICK


def _round(price, mode) -> Decimal:
    p = Decimal(str(price))
    tick = tick_for(p)
    return (p / tick).quantize(Decimal("1"), rounding=mode) * tick


def round_to_tick(price) -> Decimal:
    """Nearest valid price."""
    return _round(price, ROUND_HALF_UP)


def round_stop(price, direction: str) -> Decimal:
    """Valid stop-loss price, rounded away from the market (never tighter)."""
    mode = ROUND_FLOOR if direction.upper() == "LONG" else ROUND_CEILING
    return _round(price, mode)
