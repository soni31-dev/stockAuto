"""Equity-intraday trading costs, for net P&L.

All rates come from settings (CHARGE_* / PAPER_SLIPPAGE_PCT, see
backend/core/config.py). All money is Decimal.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from backend.core.config import Settings, get_settings

D = Decimal


@dataclass(frozen=True)
class TradeCosts:
    charges: Decimal
    slippage: Decimal

    @property
    def total(self) -> Decimal:
        return self.charges + self.slippage


def intraday_costs(
    entry_price, exit_price, quantity: int, direction: str,
    rates: Settings | None = None,
) -> TradeCosts:
    """Round-trip cost of a closed intraday trade."""
    return costs_with_exits(entry_price, [(exit_price, quantity)], direction, rates)


def costs_with_exits(
    entry_price, exits: list[tuple], direction: str, rates: Settings | None = None,
) -> TradeCosts:
    """Cost of one entry order and one exit order per (price, quantity)."""
    r = rates or get_settings()
    entry = D(str(entry_price)) * sum(q for _, q in exits)
    exit_orders = [D(str(price)) * q for price, q in exits]
    exit_ = sum(exit_orders)
    buy, sell = (entry, exit_) if direction.upper() == "LONG" else (exit_, entry)
    turnover = buy + sell

    brokerage = sum(
        min(r.charge_brokerage_flat, order * r.charge_brokerage_pct)
        for order in (entry, *exit_orders)
    )
    exchange = turnover * r.charge_exchange_txn_pct
    charges = (
        brokerage
        + exchange
        + sell * r.charge_stt_sell_pct
        + turnover * r.charge_sebi_pct
        + buy * r.charge_stamp_buy_pct
        + (brokerage + exchange) * r.charge_gst_pct
    )
    paise = D("0.01")
    return TradeCosts(
        charges=charges.quantize(paise, ROUND_HALF_UP),
        slippage=(turnover * r.paper_slippage_pct).quantize(paise, ROUND_HALF_UP),
    )


def trade_charges(row, exit_price) -> Decimal:
    """A paper or live trade's charges, if what is open goes at ``exit_price``.

    Priced per executed order, like the trade filter. Orders that closed part
    of the trade earlier are in ``exit_fills`` (live) or ``earlier_exits``
    (paper, where they have their own row and their share isn't counted twice).
    """
    entry, direction = row.entry_price, row.direction
    fills = _orders(getattr(row, "exit_fills", None))
    if fills:
        remaining = [] if row.status == "CLOSED" else [(exit_price, row.quantity)]
        return costs_with_exits(entry, fills + remaining, direction).charges
    earlier = _orders(getattr(row, "earlier_exits", None))
    charges = costs_with_exits(
        entry, earlier + [(exit_price, row.quantity)], direction).charges
    return charges - sum(
        (intraday_costs(entry, p, q, direction).charges for p, q in earlier), D(0))


def _orders(value) -> list[tuple]:
    return [(price, int(q)) for price, q in value] if isinstance(value, list) else []


def record_closed_trade_costs(position) -> None:
    """Fill in a closed trade's ``charges`` and ``net_pnl``.

    Hooked to every save of a paper or live position, so no closing path can
    forget it.
    """
    if position.status != "CLOSED" or position.exit_price is None or position.pnl is None:
        return
    charges = trade_charges(position, position.exit_price)
    position.charges = float(charges)
    position.net_pnl = float(D(str(position.pnl)) - charges)
