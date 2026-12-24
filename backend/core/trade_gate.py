"""Size a candidate trade and decide whether it is worth taking.

Pure: no I/O. Applies an account's TradingSettings to its current state. A
trade is judged on what it earns and loses AFTER charges.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from backend.core.charges import costs_with_exits, intraday_costs
from backend.core.trading_settings import TradingSettings

D = Decimal

# Which group of rules rejected a trade; these are the funnel stages.
LIMITS, CHARGES, LOSS_LIMIT = "limits", "charges", "loss_limit"


@dataclass(frozen=True)
class AccountState:
    """Where an account stands today, in one mode."""

    net_pnl: Decimal = D(0)          # realized + unrealized, after charges
    gross_pnl: Decimal = D(0)
    charges: Decimal = D(0)
    open_positions: int = 0
    trades_today: int = 0
    capital_used: Decimal = D(0)
    halted: bool = False             # stopped for the day
    halt_reason: str | None = None
    pnl_known: bool = True           # False: some open position has no price
    # ...but each of those is stopped for the day and counted at its stop-loss.
    pnl_assumed: bool = False


@dataclass(frozen=True)
class TradePlan:
    quantity: int
    entry: Decimal
    stop: Decimal
    target: Decimal
    charges: Decimal      # all orders, if the target is hit
    net_profit: Decimal   # if the target is hit
    net_loss: Decimal     # if the stop is hit (positive)
    net_rr: Decimal


@dataclass(frozen=True)
class Skip:
    stage: str
    code: str
    reason: str


def _rs(value: Decimal) -> str:
    return f"₹{value:,.2f}".removesuffix(".00")


def target_price(direction: str, entry, stop, target_r=TradingSettings.target_r) -> Decimal:
    entry, stop = D(str(entry)), D(str(stop))
    reward = abs(entry - stop) * D(str(target_r))
    return entry + reward if direction.upper() == "LONG" else entry - reward


def net_pnl(direction: str, entry, exit_price, quantity: int) -> tuple[Decimal, Decimal, Decimal]:
    """(gross, charges, net) of a round trip."""
    sign = 1 if direction.upper() == "LONG" else -1
    gross = (D(str(exit_price)) - D(str(entry))) * quantity * sign
    charges = intraday_costs(entry, exit_price, quantity, direction).charges
    return gross, charges, gross - charges


def outcome_at_target(
    direction: str, entry, stop, quantity: int, partial_exit: bool,
    target_r=TradingSettings.target_r,
) -> tuple[Decimal, Decimal, Decimal]:
    """(gross, charges, net) if the trade works out.

    Whole position at the target; with ``partial_exit``, half at 1R and the
    rest at the target, which is three orders. One share can't be split.
    """
    entry, stop = D(str(entry)), D(str(stop))
    long = direction.upper() == "LONG"
    one_r = entry + abs(entry - stop) * (1 if long else -1)
    # A target at or before 1R is reached before there is anything to halve at.
    half = quantity // 2 if partial_exit and target_r > 1 else 0
    exits = [(price, q) for price, q in (
        (one_r, half), (target_price(direction, entry, stop, target_r), quantity - half)) if q]
    gross = sum((price - entry) * q for price, q in exits) * (1 if long else -1)
    charges = costs_with_exits(entry, exits, direction).charges
    return gross, charges, gross - charges


HALT_REASONS = {
    "DAILY_LOSS_LIMIT": "loss limit hit",
    "QUOTE_OUTAGE": "live prices were unavailable",
}


def over_loss_limit(state: AccountState, settings: TradingSettings) -> bool:
    """The day's loss limit is reached: stop, and close everything."""
    return state.net_pnl <= -settings.daily_loss_limit


def plan_trade(
    settings: TradingSettings, state: AccountState, *,
    direction: str, entry, stop, confidence: float,
    size_multiplier: float = 1.0,
) -> TradePlan | Skip:
    """The trade to place, sized to the account's limits, or why not to."""
    entry, stop = D(str(entry)), D(str(stop))

    # --- Account limits ---
    if state.halted:
        return Skip(LIMITS, "halted", "trading stopped for today: "
                    + HALT_REASONS.get(state.halt_reason, "loss limit hit"))
    if not (state.pnl_known or state.pnl_assumed):
        return Skip(LIMITS, "pnl_unknown", "today's P&L can't be worked out (no live prices)")
    if confidence < settings.confidence_threshold:
        return Skip(LIMITS, "confidence",
                    f"confidence {confidence:g} < {settings.confidence_threshold}")
    if state.open_positions >= settings.max_open_positions:
        return Skip(LIMITS, "max_positions",
                    f"{state.open_positions} positions open, max {settings.max_open_positions}")
    if state.trades_today >= settings.max_trades_per_day:
        return Skip(LIMITS, "max_trades",
                    f"{state.trades_today} trades today, max {settings.max_trades_per_day}")
    if entry <= 0 or (entry <= stop if direction.upper() == "LONG" else entry >= stop):
        return Skip(LIMITS, "stop_passed", f"price {entry} is already past the stop {stop}")

    # --- Size: as large as capital allows, then down until the risk fits ---
    available = settings.total_capital - state.capital_used
    budget = min(settings.max_capital_per_trade, available) * D(str(size_multiplier))
    affordable = int(budget / entry) if budget > 0 else 0

    def loss_at_stop(quantity: int) -> Decimal:
        return -net_pnl(direction, entry, stop, quantity)[2]

    # loss_at_stop grows with quantity, so binary search the largest that fits.
    low, high = 0, affordable
    while low < high:
        mid = (low + high + 1) // 2
        if loss_at_stop(mid) <= settings.max_risk_per_trade:
            low = mid
        else:
            high = mid - 1
    quantity = low

    value = quantity * entry
    if value < settings.min_trade_value:
        if affordable * entry < settings.min_trade_value:
            return Skip(LIMITS, "too_small",
                        f"trade value {_rs(affordable * entry)} < min "
                        f"{_rs(settings.min_trade_value)} (capital left {_rs(max(available, D(0)))})")
        needed = -(-settings.min_trade_value // entry)
        return Skip(CHARGES, "risk",
                    f"net loss {_rs(loss_at_stop(int(needed)))} at the stop > max risk "
                    f"{_rs(settings.max_risk_per_trade)}, even at the minimum trade value")

    # --- Worth it after charges? ---
    target = target_price(direction, entry, stop, settings.target_r)
    _, charges, profit = outcome_at_target(
        direction, entry, stop, quantity, settings.partial_exit_1r, settings.target_r)
    loss = loss_at_stop(quantity)
    rr = (profit / loss).quantize(D("0.01")) if loss > 0 else D(0)

    if profit < settings.min_net_profit:
        return Skip(CHARGES, "net_profit",
                    f"net profit {_rs(profit)} after {_rs(charges)} charges < min "
                    f"{_rs(settings.min_net_profit)}")
    if profit < settings.min_net_rr * loss:
        return Skip(CHARGES, "net_rr",
                    f"net reward:risk {rr} after {_rs(charges)} charges < min {settings.min_net_rr}")

    # --- Would losing this one break the daily limit? ---
    if state.net_pnl - loss <= -settings.daily_loss_limit:
        return Skip(LOSS_LIMIT, "loss_limit",
                    f"losing {_rs(loss)} on top of today's {_rs(state.net_pnl)} would hit the "
                    f"{_rs(settings.daily_loss_limit)} daily loss limit")

    return TradePlan(quantity, entry, stop, target, charges, profit, loss, rr)
