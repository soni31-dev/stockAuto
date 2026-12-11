"""Indian intraday-equity trading costs, for net P&L.

Rates are FYERS/NSE equity-intraday rates; adjust ChargeRates when they
change. All money is Decimal.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

D = Decimal


@dataclass(frozen=True)
class ChargeRates:
    brokerage_flat: Decimal = D("20")          # per order, or ...
    brokerage_pct: Decimal = D("0.0003")       # ... 0.03%, whichever is lower
    stt_sell: Decimal = D("0.00025")
    exchange_txn: Decimal = D("0.0000297")
    sebi: Decimal = D("0.000001")
    stamp_buy: Decimal = D("0.00003")
    gst: Decimal = D("0.18")                   # on brokerage + exchange + SEBI
    slippage_per_side: Decimal = D("0.0005")   # 0.05%: paper fills are at LTP


@dataclass(frozen=True)
class TradeCosts:
    charges: Decimal
    slippage: Decimal

    @property
    def total(self) -> Decimal:
        return self.charges + self.slippage


def intraday_costs(
    entry_price, exit_price, quantity: int, direction: str,
    rates: ChargeRates = ChargeRates(),
) -> TradeCosts:
    """Round-trip cost of a closed intraday trade."""
    entry = D(str(entry_price)) * quantity
    exit_ = D(str(exit_price)) * quantity
    buy, sell = (entry, exit_) if direction.upper() == "LONG" else (exit_, entry)
    turnover = buy + sell

    brokerage = sum(
        min(rates.brokerage_flat, leg * rates.brokerage_pct) for leg in (buy, sell)
    )
    exchange = turnover * rates.exchange_txn
    sebi = turnover * rates.sebi
    charges = (
        brokerage + exchange + sebi
        + sell * rates.stt_sell + buy * rates.stamp_buy
        + (brokerage + exchange + sebi) * rates.gst
    )
    paise = D("0.01")
    return TradeCosts(
        charges=charges.quantize(paise, ROUND_HALF_UP),
        slippage=(turnover * rates.slippage_per_side).quantize(paise, ROUND_HALF_UP),
    )
