"""Round prices to a tradable tick.

An order at a price off the tick is rejected. That matters most for the
protective stop: a rejected stop makes the executor emergency-exit the entry.

Ticks come from the FYERS symbol master, loaded at startup and every morning
(backend/services/symbol_master.py). A symbol that isn't there falls back to
the NSE price tiers, with a warning.
"""

from __future__ import annotations

import logging
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

logger = logging.getLogger(__name__)

# NSE price tiers, fallback only: (tick applies up to this price, tick)
_TIERS = (
    (Decimal("1000"), Decimal("0.05")),
    (Decimal("5000"), Decimal("0.10")),
    (Decimal("10000"), Decimal("0.50")),
    (Decimal("20000"), Decimal("1")),
)
_BELOW_250 = Decimal("0.01")
_ABOVE_TIERS = Decimal("5")

_ticks: dict[str, Decimal] = {}
_warned: set[str] = set()


def set_ticks(ticks: dict[str, Decimal]) -> None:
    """Replace the loaded tick sizes ({"NSE:SBIN-EQ": Decimal("0.1"), ...})."""
    global _ticks
    _ticks = dict(ticks)
    _warned.clear()


def _tier_tick(price: Decimal) -> Decimal:
    if price < 250:
        return _BELOW_250
    for up_to, tick in _TIERS:
        if price <= up_to:
            return tick
    return _ABOVE_TIERS


def tick_for(symbol: str, price) -> Decimal:
    tick = _ticks.get(symbol)
    if tick is not None:
        return tick
    tick = _tier_tick(Decimal(str(price)))
    if symbol not in _warned:  # once per symbol per load, not every scan
        _warned.add(symbol)
        logger.warning(
            "Tick size for %s not in the FYERS symbol master (%s) — using NSE tier %s",
            symbol, f"{len(_ticks)} symbols loaded" if _ticks else "not loaded", tick,
        )
    return tick


def _round(symbol: str, price, mode) -> Decimal:
    p = Decimal(str(price))
    tick = tick_for(symbol, p)
    return (p / tick).quantize(Decimal("1"), rounding=mode) * tick


def round_to_tick(symbol: str, price) -> Decimal:
    """Nearest valid price."""
    return _round(symbol, price, ROUND_HALF_UP)


def round_stop(symbol: str, price, direction: str) -> Decimal:
    """Valid stop-loss price, rounded away from the market (never tighter)."""
    mode = ROUND_FLOOR if direction.upper() == "LONG" else ROUND_CEILING
    return _round(symbol, price, mode)
