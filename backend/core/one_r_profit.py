"""1R Profit Detection and Partial Exit (Story 10.2).

Detects when unrealized profit reaches 1R (Risk = |Entry - StopLoss|)
and signals a partial exit of 50% (configurable) of the position.

This is a SEPARATE mechanism from the 6-priority exit framework in
exit_manager.py. The exit framework handles full position exits; this
module handles partial exits.

Contains:
- OneRProfitConfig: Frozen dataclass for 1R profit configuration
- OneRProfitResult: Frozen dataclass for 1R profit check results
- OneRProfitChecker: Engine class that evaluates 1R profit conditions
"""

import logging
import math
from dataclasses import dataclass
from decimal import Decimal

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level defaults
# ---------------------------------------------------------------------------

_DEFAULT_ONE_R_ENABLED = True
_DEFAULT_ONE_R_TARGET_R = 1.0
_DEFAULT_ONE_R_PARTIAL_EXIT_PCT = 50.0

# DB parameter names → class field names
_ONE_R_PROFIT_DB_PARAM_MAP: dict[str, str] = {
    "one_r_profit_enabled": "enabled",
    "one_r_profit_target_r": "target_r",
    "one_r_partial_exit_pct": "partial_exit_pct",
}


# ---------------------------------------------------------------------------
# OneRProfitConfig
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OneRProfitConfig:
    """Immutable configuration for 1R profit detection."""

    enabled: bool = _DEFAULT_ONE_R_ENABLED
    target_r: float = _DEFAULT_ONE_R_TARGET_R
    partial_exit_pct: float = _DEFAULT_ONE_R_PARTIAL_EXIT_PCT

    @classmethod
    def defaults(cls) -> "OneRProfitConfig":
        return cls()

    @classmethod
    def from_database(cls, session, account_id: str | None = None) -> "OneRProfitConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'one_r_profit'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load 1R config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        enabled = _DEFAULT_ONE_R_ENABLED
        target_r = _DEFAULT_ONE_R_TARGET_R
        partial_exit_pct = _DEFAULT_ONE_R_PARTIAL_EXIT_PCT

        for row in result:
            field = _ONE_R_PROFIT_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "enabled":
                    enabled = row.parameter_value.lower() in ("true", "1", "yes")
                elif field == "target_r":
                    target_r = float(row.parameter_value)
                elif field == "partial_exit_pct":
                    partial_exit_pct = float(row.parameter_value)
            except (ValueError, TypeError, AttributeError) as exc:
                logger.warning(
                    "Invalid 1R config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        # Per-account overrides
        if account_id is not None:
            try:
                account_rows = session.execute(
                    text(
                        "SELECT config_key, config_value "
                        "FROM account_config WHERE account_id = :aid"
                    ),
                    {"aid": account_id},
                ).fetchall()
                for arow in account_rows:
                    field = _ONE_R_PROFIT_DB_PARAM_MAP.get(arow.config_key)
                    try:
                        if field == "enabled":
                            enabled = arow.config_value.lower() in ("true", "1", "yes")
                        elif field == "target_r":
                            target_r = float(arow.config_value)
                        elif field == "partial_exit_pct":
                            partial_exit_pct = float(arow.config_value)
                    except (ValueError, TypeError, AttributeError) as exc:
                        logger.warning(
                            "Invalid account config override for %s: %s",
                            arow.config_key, exc,
                        )
            except Exception:
                logger.warning("Failed to load account overrides for %s", account_id)

        return cls(
            enabled=enabled,
            target_r=target_r,
            partial_exit_pct=partial_exit_pct,
        )


# ---------------------------------------------------------------------------
# OneRProfitResult
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OneRProfitResult:
    """Immutable result from 1R profit check."""

    symbol: str
    account_id: str
    should_exit: bool
    exit_quantity: int
    remaining_quantity: int
    exit_price: Decimal | None
    r_multiple: Decimal
    unrealized_pnl: Decimal
    details: str

    @classmethod
    def no_exit(cls, symbol: str, account_id: str, details: str = "") -> "OneRProfitResult":
        """Factory for no-exit result."""
        return cls(
            symbol=symbol,
            account_id=account_id,
            should_exit=False,
            exit_quantity=0,
            remaining_quantity=0,
            exit_price=None,
            r_multiple=Decimal("0"),
            unrealized_pnl=Decimal("0"),
            details=details,
        )


# ---------------------------------------------------------------------------
# OneRProfitChecker
# ---------------------------------------------------------------------------


class OneRProfitChecker:
    """Evaluates 1R profit conditions for partial exit.

    Pure engine: receives position and current price. Does NOT query the
    database or place orders.
    """

    def __init__(self, config: OneRProfitConfig | None = None) -> None:
        self.config = config if config is not None else OneRProfitConfig.defaults()

    def check(self, position, current_price: Decimal) -> OneRProfitResult:
        """Check if position has reached 1R profit for partial exit.

        Args:
            position: Object with symbol, account_id, direction, entry_price,
                      sl_price, quantity, status, partial_exit_qty fields.
            current_price: Current market price as Decimal.

        Returns:
            OneRProfitResult with should_exit=True if 1R reached.
        """
        symbol = position.symbol
        account_id = position.account_id

        # Guard: disabled
        if not self.config.enabled:
            return OneRProfitResult.no_exit(symbol, account_id, "disabled")

        # Guard: position not OPEN
        if position.status != "OPEN":
            return OneRProfitResult.no_exit(symbol, account_id, "position_not_open")

        # Guard: already had partial exit (backup for OPEN positions with recorded partial)
        if getattr(position, "partial_exit_qty", None) is not None:
            return OneRProfitResult.no_exit(symbol, account_id, "already_partial_exited")

        # Guard: missing sl_price
        if position.sl_price is None:
            return OneRProfitResult.no_exit(symbol, account_id, "no_sl_price")

        # Guard: missing entry_price
        if position.entry_price is None:
            return OneRProfitResult.no_exit(symbol, account_id, "no_entry_price")

        entry_price = Decimal(str(position.entry_price))
        sl_price = Decimal(str(position.sl_price))
        sl_distance = abs(entry_price - sl_price)

        # Guard: zero sl_distance
        if sl_distance == 0:
            return OneRProfitResult.no_exit(symbol, account_id, "zero_sl_distance")

        # Calculate unrealized PnL
        if position.direction == "LONG":
            unrealized_pnl = current_price - entry_price
        else:  # SHORT
            unrealized_pnl = entry_price - current_price

        r_multiple = unrealized_pnl / sl_distance

        # Check if R-multiple threshold reached
        if r_multiple >= Decimal(str(self.config.target_r)):
            exit_quantity = math.floor(position.quantity * self.config.partial_exit_pct / 100)

            # Guard: can't exit zero shares
            if exit_quantity == 0:
                return OneRProfitResult.no_exit(
                    symbol, account_id, "exit_quantity_zero",
                )

            remaining_quantity = position.quantity - exit_quantity
            details = (
                f"1R profit reached: price={current_price}, entry={entry_price}, "
                f"R={r_multiple}, exit_qty={exit_quantity}/{position.quantity}"
            )
            return OneRProfitResult(
                symbol=symbol,
                account_id=account_id,
                should_exit=True,
                exit_quantity=exit_quantity,
                remaining_quantity=remaining_quantity,
                exit_price=current_price,
                r_multiple=r_multiple,
                unrealized_pnl=unrealized_pnl,
                details=details,
            )

        return OneRProfitResult(
            symbol=symbol,
            account_id=account_id,
            should_exit=False,
            exit_quantity=0,
            remaining_quantity=0,
            exit_price=None,
            r_multiple=r_multiple,
            unrealized_pnl=unrealized_pnl,
            details="",
        )

    def check_account(
        self,
        account_id: str,
        positions: list,
        current_prices: dict[str, Decimal],
    ) -> list[OneRProfitResult]:
        """Check all positions for an account.

        Filters positions by account_id, then checks each with its
        current price from the prices dict.
        """
        results = []
        for pos in positions:
            if pos.account_id != account_id:
                continue
            price = current_prices.get(pos.symbol)
            if price is None:
                results.append(OneRProfitResult.no_exit(
                    pos.symbol, pos.account_id, "no_current_price",
                ))
                continue
            results.append(self.check(pos, price))
        return results
