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


def record_closed_trade_costs(position) -> None:
    """Fill in a closed trade's ``charges`` and ``net_pnl``.

    Hooked to every save of a paper or live position, so no closing path can
    forget it.
    """
    if position.status != "CLOSED" or position.exit_price is None or position.pnl is None:
        return
    charges = intraday_costs(
        position.entry_price, position.exit_price, position.quantity, position.direction
    ).charges
    position.charges = float(charges)
    position.net_pnl = float(D(str(position.pnl)) - charges)
