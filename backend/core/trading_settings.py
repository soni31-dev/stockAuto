"""User-editable money and risk limits: one profile per account and mode.

Pure: no I/O. Storage is backend/services/trading_account.py.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from decimal import Decimal, InvalidOperation

PAPER, LIVE = "PAPER", "LIVE"
MODES = (PAPER, LIVE)

DEFAULT_CONFIDENCE_THRESHOLD = 70

LABELS = {
    "total_capital": "Total capital",
    "max_capital_per_trade": "Max capital per trade",
    "min_trade_value": "Minimum trade value",
    "daily_loss_limit": "Daily loss limit",
    "max_risk_per_trade": "Max risk per trade",
    "max_open_positions": "Max open positions",
    "max_trades_per_day": "Max trades per day",
    "min_net_profit": "Minimum net profit per trade",
    "min_net_rr": "Minimum reward:risk",
    "confidence_threshold": "Confidence threshold",
    "partial_exit_1r": "Partial exit at 1R",
    "target_r": "Target (R)",
    "trailing_enabled": "Trail the stop after 1R",
}
_INTEGERS = {"max_open_positions", "max_trades_per_day", "confidence_threshold"}
_MAX_VALUE = Decimal("1000000000")  # Rs 100 crore: well inside the columns
_MAX_RR = Decimal("100")


@dataclass(frozen=True)
class TradingSettings:
    total_capital: Decimal
    max_capital_per_trade: Decimal
    min_trade_value: Decimal
    daily_loss_limit: Decimal
    max_risk_per_trade: Decimal
    max_open_positions: int
    max_trades_per_day: int
    min_net_profit: Decimal
    min_net_rr: Decimal
    confidence_threshold: int = DEFAULT_CONFIDENCE_THRESHOLD
    # Sell half at 1R and run the rest to the target, or run it all.
    partial_exit_1r: bool = False
    # The whole position exits at this multiple of the entry-to-stop distance.
    target_r: Decimal = Decimal("2")
    # Once 1R up, the stop follows the previous candle.
    trailing_enabled: bool = True


FLAG_NAMES = ("partial_exit_1r", "trailing_enabled")
_FLAG_DEFAULTS = {"partial_exit_1r": False, "trailing_enabled": True}
# Numbers that have a default; the rest must be entered.
_OPTIONAL = {"target_r": Decimal("2")}
FIELD_NAMES = tuple(f.name for f in fields(TradingSettings)
                    if f.name not in FLAG_NAMES and f.name not in _OPTIONAL)
NUMBER_NAMES = FIELD_NAMES + tuple(_OPTIONAL)
ALL_NAMES = NUMBER_NAMES + FLAG_NAMES
DEFAULTED_NAMES = tuple(_OPTIONAL) + tuple(_FLAG_DEFAULTS)
_FLAG_VALUES = {"true": True, "false": False}


class InvalidSettings(ValueError):
    """``errors`` maps field name to a message for the user."""

    def __init__(self, errors: dict[str, str]):
        self.errors = errors
        super().__init__("; ".join(errors.values()))


def _rupees(value: Decimal) -> str:
    return f"₹{value:,.2f}".removesuffix(".00")


def parse_settings(values: dict, available_funds: Decimal | None = None) -> TradingSettings:
    """Validate raw values. Raises InvalidSettings listing every problem.

    ``available_funds`` caps total capital; pass it for the LIVE profile.
    """
    errors: dict[str, str] = {}
    parsed: dict = {}

    for name in NUMBER_NAMES:
        label = LABELS[name]
        try:
            raw = values.get(name, _OPTIONAL[name]) if name in _OPTIONAL else values[name]
            value = Decimal(str(raw).strip())
        except (KeyError, InvalidOperation):
            errors[name] = f"{label} is required and must be a number"
            continue
        if not value.is_finite():
            errors[name] = f"{label} must be a number"
        elif name == "confidence_threshold":
            if not 0 <= value <= 100:
                errors[name] = f"{label} must be between 0 and 100"
        elif value <= 0:
            errors[name] = f"{label} must be greater than 0"
        elif value > (_MAX_RR if name in ("min_net_rr", "target_r") else _MAX_VALUE):
            errors[name] = f"{label} is too large"
        if name in errors:
            continue

        if name in _INTEGERS:
            if value != value.to_integral_value():
                errors[name] = f"{label} must be a whole number"
            else:
                parsed[name] = int(value)
        elif value != round(value, 2):
            errors[name] = f"{label} can have at most 2 decimal places"
        else:
            parsed[name] = round(value, 2)  # "35000" and "35000.00" read the same

    for name in FLAG_NAMES:
        value = _FLAG_VALUES.get(str(values.get(name, _FLAG_DEFAULTS[name])).strip().lower())
        if value is None:
            errors[name] = f"{LABELS[name]} must be on or off"
        else:
            parsed[name] = value

    def check(field: str, other: str, ok, words: str) -> None:
        if field in parsed and other in parsed and not ok(parsed[field], parsed[other]):
            errors[field] = (
                f"{LABELS[field]} ({_rupees(parsed[field])}) must be {words} "
                f"{LABELS[other].lower()} ({_rupees(parsed[other])})"
            )

    at_most = lambda a, b: a <= b  # noqa: E731
    check("max_capital_per_trade", "total_capital", at_most, "no more than")
    check("min_trade_value", "max_capital_per_trade", at_most, "no more than")
    check("daily_loss_limit", "total_capital", lambda a, b: a < b, "less than")
    check("max_risk_per_trade", "daily_loss_limit", at_most, "no more than")

    if available_funds is not None and parsed.get("total_capital", 0) > available_funds:
        errors["total_capital"] = (
            f"Total capital ({_rupees(parsed['total_capital'])}) is more than the funds "
            f"available in FYERS ({_rupees(available_funds)})"
        )

    if errors:
        raise InvalidSettings(errors)
    return TradingSettings(**parsed)
