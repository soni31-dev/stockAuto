"""Stop-Loss to Breakeven After Partial Exit (Story 10.3).

After a 1R partial exit (Story 10.2), moves the stop-loss to the
entry price (breakeven) so the remaining position has zero risk.

Contains:
- BreakevenConfig: Frozen dataclass for breakeven configuration
- BreakevenResult: Frozen dataclass for breakeven check results
- BreakevenChecker: Engine class that evaluates breakeven conditions
"""

import logging
from dataclasses import dataclass
from decimal import Decimal

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level defaults
# ---------------------------------------------------------------------------

_DEFAULT_BREAKEVEN_ENABLED = True
_DEFAULT_BREAKEVEN_BUFFER_PCT = 0.0

# DB parameter names → class field names
_BREAKEVEN_DB_PARAM_MAP: dict[str, str] = {
    "breakeven_after_partial_enabled": "enabled",
    "breakeven_buffer_pct": "buffer_pct",
}


# ---------------------------------------------------------------------------
# BreakevenConfig
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BreakevenConfig:
    """Immutable configuration for breakeven SL move."""

    enabled: bool = _DEFAULT_BREAKEVEN_ENABLED
    buffer_pct: float = _DEFAULT_BREAKEVEN_BUFFER_PCT

    @classmethod
    def defaults(cls) -> "BreakevenConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "BreakevenConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'breakeven'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load breakeven config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        enabled = _DEFAULT_BREAKEVEN_ENABLED
        buffer_pct = _DEFAULT_BREAKEVEN_BUFFER_PCT

        for row in result:
            field = _BREAKEVEN_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "enabled":
                    enabled = row.parameter_value.lower() in ("true", "1", "yes")
                elif field == "buffer_pct":
                    buffer_pct = float(row.parameter_value)
            except (ValueError, TypeError, AttributeError) as exc:
                logger.warning(
                    "Invalid breakeven config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        return cls(enabled=enabled, buffer_pct=buffer_pct)


# ---------------------------------------------------------------------------
# BreakevenResult
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BreakevenResult:
    """Immutable result from breakeven check."""

    symbol: str
    account_id: str
    should_update: bool
    new_sl_price: Decimal | None
    old_sl_price: Decimal | None
    entry_price: Decimal | None
    direction: str
    update_reason: str
    details: str

    @classmethod
    def no_update(
        cls,
        symbol: str,
        account_id: str,
        reason: str,
        details: str = "",
        old_sl_price: Decimal | None = None,
        entry_price: Decimal | None = None,
        direction: str = "",
    ) -> "BreakevenResult":
        """Factory for no-update result."""
        return cls(
            symbol=symbol,
            account_id=account_id,
            should_update=False,
            new_sl_price=None,
            old_sl_price=old_sl_price,
            entry_price=entry_price,
            direction=direction,
            update_reason=reason,
            details=details,
        )


# ---------------------------------------------------------------------------
# BreakevenChecker
# ---------------------------------------------------------------------------


class BreakevenChecker:
    """Evaluates breakeven SL conditions after partial exit.

    Pure engine: receives position data. Does NOT query the database,
    modify orders, or call broker APIs.
    """

    def __init__(self, config: BreakevenConfig | None = None) -> None:
        self.config = config if config is not None else BreakevenConfig.defaults()

    def check(
        self,
        symbol: str,
        account_id: str,
        entry_price: Decimal | None,
        sl_price: Decimal | None,
        direction: str,
        status: str,
    ) -> BreakevenResult:
        """Check if SL should be moved to breakeven.

        Args:
            symbol: Trading symbol.
            account_id: Account identifier.
            entry_price: Original entry price.
            sl_price: Current stop-loss price.
            direction: "LONG" or "SHORT".
            status: Position status ("OPEN", "PARTIAL_EXIT", "CLOSED").

        Returns:
            BreakevenResult with should_update=True if SL should move.
        """
        # Guard: disabled
        if not self.config.enabled:
            return BreakevenResult.no_update(
                symbol, account_id, "BREAKEVEN_DISABLED",
                entry_price=entry_price if isinstance(entry_price, Decimal) else None,
                old_sl_price=sl_price if isinstance(sl_price, Decimal) else None,
                direction=direction if direction in ("LONG", "SHORT") else "",
            )

        # Guard: not a partial exit
        if status != "PARTIAL_EXIT":
            return BreakevenResult.no_update(
                symbol, account_id, "NO_PARTIAL_EXIT",
                entry_price=entry_price if isinstance(entry_price, Decimal) else None,
                old_sl_price=sl_price if isinstance(sl_price, Decimal) else None,
                direction=direction if direction in ("LONG", "SHORT") else "",
            )

        # Guard: invalid inputs (None or zero entry)
        if entry_price is not None and Decimal(str(entry_price)) == 0:
            logger.warning(
                "Breakeven check zero entry_price for %s", symbol,
            )
            return BreakevenResult.no_update(
                symbol, account_id, "INVALID_INPUT",
                entry_price=Decimal("0"),
                old_sl_price=sl_price,
                direction=direction,
            )

        if entry_price is None or sl_price is None:
            logger.warning(
                "Breakeven check invalid input for %s: entry=%s sl=%s",
                symbol, entry_price, sl_price,
            )
            return BreakevenResult.no_update(
                symbol, account_id, "INVALID_INPUT",
            )

        if direction not in ("LONG", "SHORT"):
            logger.warning(
                "Breakeven check invalid direction for %s: %s",
                symbol, direction,
            )
            return BreakevenResult.no_update(
                symbol, account_id, "INVALID_INPUT",
            )

        entry = Decimal(str(entry_price))
        sl = Decimal(str(sl_price))
        buffer = Decimal(str(self.config.buffer_pct))

        # Calculate breakeven SL with optional buffer
        if direction == "LONG":
            new_sl = entry + (entry * buffer)
        else:  # SHORT
            new_sl = entry - (entry * buffer)

        # Direction guard: never move SL backwards
        if direction == "LONG" and sl >= new_sl:
            return BreakevenResult.no_update(
                symbol, account_id, "SL_ALREADY_PAST_BREAKEVEN",
                details=f"LONG: current SL {sl} >= breakeven {new_sl}",
                old_sl_price=sl, entry_price=entry, direction=direction,
            )

        if direction == "SHORT" and sl <= new_sl:
            return BreakevenResult.no_update(
                symbol, account_id, "SL_ALREADY_PAST_BREAKEVEN",
                details=f"SHORT: current SL {sl} <= breakeven {new_sl}",
                old_sl_price=sl, entry_price=entry, direction=direction,
            )

        # Success: move SL to breakeven after 1R partial exit
        details = (
            f"SL moved to breakeven after 1R partial exit: {sl} → {new_sl} "
            f"(entry={entry}, buffer={self.config.buffer_pct})"
        )
        logger.info(
            "Breakeven SL update: symbol=%s account=%s old_sl=%s new_sl=%s",
            symbol, account_id, sl, new_sl,
        )

        return BreakevenResult(
            symbol=symbol,
            account_id=account_id,
            should_update=True,
            new_sl_price=new_sl,
            old_sl_price=sl,
            entry_price=entry,
            direction=direction,
            update_reason="BREAKEVEN_MOVE",
            details=details,
        )
