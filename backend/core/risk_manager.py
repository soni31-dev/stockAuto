"""Risk management: position sizing with 1% risk per trade, daily loss limits.

Provides per-account position sizing using the formula:
  quantity = int((capital * risk_per_trade_pct) / sl_distance)

Integrates with ConfidenceResult.position_size_modifier and
enforces allocation limits, position limits, SL distance validation,
and daily loss limit enforcement (3% max by default).
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from backend.core.confidence_engine import ConfidenceResult

logger = logging.getLogger(__name__)

# Module-level defaults (stored as decimal fractions in code)
# DB seeds store as percentages: 1.0 = 1%, 20.0 = 20%
DEFAULT_RISK_PER_TRADE_PCT = 0.01        # DB: 1.0
DEFAULT_MAX_SYMBOL_ALLOCATION_PCT = 0.20  # DB: 20.0
DEFAULT_MAX_OPEN_POSITIONS = 3
DEFAULT_MAX_QUANTITY_SANITY = 10000
DEFAULT_CAPITAL_REFRESH_TIME = "09:10"
DEFAULT_SL_MIN_DISTANCE_PCT = 0.005      # DB: 0.5
DEFAULT_SL_MAX_DISTANCE_PCT = 0.05       # DB: 5.0
DEFAULT_DAILY_LOSS_LIMIT_PCT = 0.03      # DB: 3.0
DEFAULT_DAILY_LOSS_ALERT_THRESHOLD_PCT = 0.02  # DB: 2.0
DEFAULT_SL_ATR_MULTIPLIER_5M = 1.5
DEFAULT_SL_ATR_MULTIPLIER_15M = 1.5
DEFAULT_SL_ATR_MULTIPLIER_1H = 2.0
DEFAULT_TRAILING_SL_ACTIVATION_R = 1.0
DEFAULT_TRAILING_SL_LOCK_PCT = 0.80
DEFAULT_TRAILING_SL_MODIFICATION_THRESHOLD_PCT = 0.003
DEFAULT_TRAILING_SL_TIGHTEN_R = 2.0
DEFAULT_TRAILING_SL_TIGHTEN_LOCK_PCT = 0.90
DEFAULT_NEW_TRADE_CUTOFF_TIME = "15:00"
DEFAULT_AUTO_SQUAREOFF_TIME = "15:20"
DEFAULT_AUTO_SQUAREOFF_WARNING_MINUTES = 10

# Block reason constants
BLOCK_SL_TOO_TIGHT = "SL_DISTANCE_TOO_TIGHT"
BLOCK_SL_TOO_WIDE = "SL_DISTANCE_TOO_WIDE"
BLOCK_POSITION_SIZE_ZERO = "POSITION_SIZE_ZERO_SL_TOO_WIDE"
BLOCK_POSITION_SIZE_EXCESSIVE = "POSITION_SIZE_EXCESSIVE"
BLOCK_MAX_ALLOCATION = "MAX_SYMBOL_ALLOCATION_REACHED"
BLOCK_MAX_POSITIONS = "MAX_OPEN_POSITIONS_REACHED"
BLOCK_CAPITAL_UNAVAILABLE = "CAPITAL_UNAVAILABLE"
BLOCK_CONFIDENCE_BLOCKED = "CONFIDENCE_BLOCKED"
BLOCK_DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT_EXCEEDED"
BLOCK_SL_CALCULATION_FAILED = "SL_CALCULATION_FAILED"
BLOCK_EVENT_POSITION_SIZE_ZERO = "EVENT_POSITION_SIZE_ZERO"
BLOCK_EVENT_SIZE_BELOW_MINIMUM = "EVENT_SIZE_BELOW_MINIMUM"
DAILY_LOSS_WARNING = "DAILY_LOSS_WARNING"

# DB parameter name → (field_name, is_percentage)
# Percentage fields are divided by 100 when converting from DB format.
# capital_refresh_time is excluded: scheduler config, not a risk parameter.
_DB_PARAM_MAP: dict[str, tuple[str, bool]] = {
    "risk_per_trade_pct": ("risk_per_trade_pct", True),
    "max_symbol_allocation_pct": ("max_symbol_allocation_pct", True),
    "max_open_positions": ("max_open_positions", False),
    "sl_min_distance_pct": ("sl_min_distance_pct", True),
    "sl_max_distance_pct": ("sl_max_distance_pct", True),
    "max_quantity_sanity": ("max_quantity_sanity", False),
    "daily_loss_limit_pct": ("daily_loss_limit_pct", True),
    "daily_loss_alert_threshold_pct": ("daily_loss_alert_threshold_pct", True),
    "sl_atr_multiplier_5m": ("sl_atr_multiplier_5m", False),
    "sl_atr_multiplier_15m": ("sl_atr_multiplier_15m", False),
    "sl_atr_multiplier_1h": ("sl_atr_multiplier_1h", False),
    "trailing_sl_activation_r": ("trailing_sl_activation_r", False),
    "trailing_sl_lock_pct": ("trailing_sl_lock_pct", False),
    "trailing_sl_modification_threshold_pct": ("trailing_sl_modification_threshold_pct", False),
    "trailing_sl_tighten_r": ("trailing_sl_tighten_r", False),
    "trailing_sl_tighten_lock_pct": ("trailing_sl_tighten_lock_pct", False),
    "new_trade_cutoff_time": ("new_trade_cutoff_time", False),
    "auto_squareoff_time": ("auto_squareoff_time", False),
    "auto_squareoff_warning_minutes": ("auto_squareoff_warning_minutes", False),
}


@dataclass(frozen=True)
class RiskConfig:
    """Immutable per-account risk configuration.

    Percentages stored as decimal fractions (0.01 = 1%).
    """

    risk_per_trade_pct: float = DEFAULT_RISK_PER_TRADE_PCT
    max_symbol_allocation_pct: float = DEFAULT_MAX_SYMBOL_ALLOCATION_PCT
    max_open_positions: int = DEFAULT_MAX_OPEN_POSITIONS
    max_quantity_sanity: int = DEFAULT_MAX_QUANTITY_SANITY
    capital_refresh_time: str = DEFAULT_CAPITAL_REFRESH_TIME
    sl_min_distance_pct: float = DEFAULT_SL_MIN_DISTANCE_PCT
    sl_max_distance_pct: float = DEFAULT_SL_MAX_DISTANCE_PCT
    daily_loss_limit_pct: float = DEFAULT_DAILY_LOSS_LIMIT_PCT
    daily_loss_alert_threshold_pct: float = DEFAULT_DAILY_LOSS_ALERT_THRESHOLD_PCT
    sl_atr_multiplier_5m: float = DEFAULT_SL_ATR_MULTIPLIER_5M
    sl_atr_multiplier_15m: float = DEFAULT_SL_ATR_MULTIPLIER_15M
    sl_atr_multiplier_1h: float = DEFAULT_SL_ATR_MULTIPLIER_1H
    trailing_sl_activation_r: float = DEFAULT_TRAILING_SL_ACTIVATION_R
    trailing_sl_lock_pct: float = DEFAULT_TRAILING_SL_LOCK_PCT
    trailing_sl_modification_threshold_pct: float = DEFAULT_TRAILING_SL_MODIFICATION_THRESHOLD_PCT
    trailing_sl_tighten_r: float = DEFAULT_TRAILING_SL_TIGHTEN_R
    trailing_sl_tighten_lock_pct: float = DEFAULT_TRAILING_SL_TIGHTEN_LOCK_PCT
    new_trade_cutoff_time: str = DEFAULT_NEW_TRADE_CUTOFF_TIME
    auto_squareoff_time: str = DEFAULT_AUTO_SQUAREOFF_TIME
    auto_squareoff_warning_minutes: int = DEFAULT_AUTO_SQUAREOFF_WARNING_MINUTES

    @classmethod
    def defaults(cls) -> "RiskConfig":
        """Return default configuration."""
        return cls()

    @classmethod
    def from_dict(cls, params: dict[str, str]) -> "RiskConfig":
        """Build RiskConfig from parameter name→value dict.

        DB stores percentages (1.0 = 1%); converts to decimal (0.01).
        Falls back to defaults for missing or invalid values.
        """
        kwargs: dict[str, object] = {}

        for db_name, (field_name, is_pct) in _DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is None:
                continue
            try:
                if field_name in ("new_trade_cutoff_time", "auto_squareoff_time"):
                    kwargs[field_name] = raw
                elif field_name in ("max_open_positions", "max_quantity_sanity", "auto_squareoff_warning_minutes"):
                    kwargs[field_name] = int(raw)
                elif is_pct:
                    kwargs[field_name] = float(raw) / 100.0
                else:
                    kwargs[field_name] = float(raw)
            except (ValueError, TypeError):
                logger.warning(
                    "Invalid value for %s: %r, using default", db_name, raw
                )

        return cls(**kwargs)

    @classmethod
    def from_database(cls, account_id: str, session) -> "RiskConfig":
        """Load risk config from DB with per-account overrides.

        Checks account_config first, falls back to system_config.
        Consistent with ConfidenceConfig.from_database() sync pattern.
        """
        from sqlalchemy import text

        try:
            # Get account-specific overrides
            account_result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM account_config WHERE account_id = :account_id"
                ),
                {"account_id": account_id},
            ).fetchall()
            account_overrides = {
                r.parameter_name: r.parameter_value for r in account_result
            }

            # Get system defaults for risk and per_account categories
            system_result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config "
                    "WHERE category IN ('risk', 'per_account')"
                )
            ).fetchall()
            system_defaults = {
                r.parameter_name: r.parameter_value for r in system_result
            }

            # Merge: account overrides take precedence over system defaults
            params: dict[str, str] = {}
            for db_name in _DB_PARAM_MAP:
                value = account_overrides.get(db_name)
                if value is None:
                    value = system_defaults.get(db_name)
                if value is not None:
                    params[db_name] = value

            return cls.from_dict(params)
        except Exception:
            logger.warning("Failed to load risk config from DB, using defaults")
            return cls.defaults()


@dataclass(frozen=True)
class PositionSizeResult:
    """Result of position sizing calculation."""

    symbol: str = ""
    account_id: str = ""
    quantity: int = 0
    entry_price: Decimal = Decimal("0")
    sl_price: Decimal = Decimal("0")
    sl_distance: Decimal = Decimal("0")
    risk_amount: Decimal = Decimal("0")
    position_value: Decimal = Decimal("0")
    position_size_modifier: float = 1.0
    trade_allowed: bool = True
    block_reason: str = ""
    capital_used: Decimal = Decimal("0")
    event_position_size_multiplier: float | None = None


@dataclass(frozen=True)
class DailyLossResult:
    """Result of daily loss limit check."""

    account_id: str = ""
    daily_pnl: Decimal = Decimal("0")
    starting_capital: Decimal = Decimal("0")
    loss_pct: float = 0.0
    limit_pct: float = DEFAULT_DAILY_LOSS_LIMIT_PCT
    trade_allowed: bool = True
    block_reason: str = ""
    warning_issued: bool = False


@dataclass(frozen=True)
class OpenPositionsResult:
    """Result of max open positions limit check."""

    account_id: str = ""
    allowed: bool = True
    current_open_count: int = 0
    max_allowed: int = DEFAULT_MAX_OPEN_POSITIONS
    block_reason: str = ""


@dataclass(frozen=True)
class StopLossResult:
    """Result of stop-loss price calculation."""

    symbol: str = ""
    account_id: str = ""
    entry_price: Decimal = Decimal("0")
    sl_price: Decimal = Decimal("0")
    sl_distance: Decimal = Decimal("0")
    sl_distance_pct: float = 0.0
    direction: str = ""
    timeframe: str = ""
    sl_method: str = ""
    atr_value: Decimal = Decimal("0")
    atr_multiplier: float = 0.0
    valid: bool = True
    block_reason: str = ""


@dataclass(frozen=True)
class TrailingStopResult:
    """Result of trailing stop-loss evaluation."""

    symbol: str = ""
    account_id: str = ""
    entry_price: Decimal = Decimal("0")
    current_price: Decimal = Decimal("0")
    direction: str = ""
    current_sl: Decimal = Decimal("0")
    new_sl: Decimal = Decimal("0")
    peak_profit: Decimal = Decimal("0")
    unrealized_pnl: Decimal = Decimal("0")
    r_multiple: Decimal = Decimal("0")
    activation_r: float = DEFAULT_TRAILING_SL_ACTIVATION_R
    lock_pct: float = DEFAULT_TRAILING_SL_LOCK_PCT
    should_update: bool = False
    update_reason: str = ""


@dataclass(frozen=True)
class TimeBasedExitResult:
    """Result of time-based exit evaluation."""

    current_time_ist: str = ""
    cutoff_time: str = ""
    squareoff_time: str = ""
    warning_minutes: int = DEFAULT_AUTO_SQUAREOFF_WARNING_MINUTES
    should_block_new_trades: bool = False
    should_warn: bool = False
    should_squareoff: bool = False
    block_reason: str = ""
    minutes_to_squareoff: int = 0


@dataclass(frozen=True)
class SymbolAllocationResult:
    """Result of per-stock allocation limit check."""

    symbol: str = ""
    account_id: str = ""
    allowed: bool = True
    original_quantity: int = 0
    adjusted_quantity: int = 0
    new_position_value: Decimal = Decimal("0")
    current_exposure: Decimal = Decimal("0")
    total_exposure: Decimal = Decimal("0")
    max_allowed_exposure: Decimal = Decimal("0")
    capital: Decimal = Decimal("0")
    allocation_pct: float = 0.0
    limit_pct: float = DEFAULT_MAX_SYMBOL_ALLOCATION_PCT
    sized_down: bool = False
    block_reason: str = ""


class DailyPnLTracker:
    """In-memory per-account daily P&L tracking.

    Tracks cumulative realized P&L per account per day.
    Halts trading when daily loss exceeds configured limit.
    Issues warning when loss reaches alert threshold.
    """

    def __init__(self) -> None:
        self._daily_pnl: dict[str, Decimal] = {}
        self._starting_capital: dict[str, Decimal] = {}
        self._halted_accounts: set[str] = set()
        self._warning_sent: set[str] = set()

    def set_starting_capital(self, account_id: str, capital: Decimal) -> None:
        """Set starting capital for an account (called at daily reset)."""
        self._starting_capital[account_id] = capital

    def record_trade_pnl(
        self, account_id: str, pnl: Decimal, config: RiskConfig
    ) -> DailyLossResult:
        """Record realized P&L for a closed trade and evaluate limits."""
        self._daily_pnl[account_id] = (
            self._daily_pnl.get(account_id, Decimal("0")) + pnl
        )
        return self._evaluate(account_id, config)

    def check_daily_loss(
        self, account_id: str, config: RiskConfig
    ) -> DailyLossResult:
        """Check current daily loss status without recording P&L."""
        return self._evaluate(account_id, config)

    def is_account_halted(self, account_id: str) -> bool:
        """Return True if account has been halted for the day."""
        return account_id in self._halted_accounts

    def get_daily_pnl(self, account_id: str) -> Decimal:
        """Return cumulative daily P&L for an account."""
        return self._daily_pnl.get(account_id, Decimal("0"))

    def reset_daily(self) -> None:
        """Clear all P&L, halts, and warnings for new trading day."""
        self._daily_pnl.clear()
        self._halted_accounts.clear()
        self._warning_sent.clear()

    def get_all_account_status(self) -> dict[str, dict]:
        """Return dashboard-ready status for all tracked accounts."""
        all_accounts = set(self._starting_capital) | set(self._daily_pnl)
        status: dict[str, dict] = {}
        for acct in sorted(all_accounts):
            daily_pnl = self._daily_pnl.get(acct, Decimal("0"))
            starting_capital = self._starting_capital.get(acct, Decimal("0"))
            if starting_capital > 0 and daily_pnl < 0:
                loss_pct = float(abs(daily_pnl) / starting_capital)
            else:
                loss_pct = 0.0
            status[acct] = {
                "halted": acct in self._halted_accounts,
                "daily_pnl": daily_pnl,
                "starting_capital": starting_capital,
                "loss_pct": loss_pct,
                "warning_sent": acct in self._warning_sent,
            }
        return status

    def _evaluate(self, account_id: str, config: RiskConfig) -> DailyLossResult:
        """Evaluate daily loss status for an account."""
        starting_capital = self._starting_capital.get(account_id)
        if starting_capital is None or starting_capital <= 0:
            return DailyLossResult(
                account_id=account_id,
                trade_allowed=False,
                block_reason=BLOCK_CAPITAL_UNAVAILABLE,
            )

        daily_pnl = self._daily_pnl.get(account_id, Decimal("0"))

        # Already halted — persists for the day regardless of subsequent P&L
        if account_id in self._halted_accounts:
            loss_pct = float(abs(daily_pnl) / starting_capital) if daily_pnl < 0 else 0.0
            return DailyLossResult(
                account_id=account_id,
                daily_pnl=daily_pnl,
                starting_capital=starting_capital,
                loss_pct=loss_pct,
                limit_pct=config.daily_loss_limit_pct,
                trade_allowed=False,
                block_reason=BLOCK_DAILY_LOSS_LIMIT,
            )

        # Positive P&L → no warning, no halt
        if daily_pnl >= 0:
            return DailyLossResult(
                account_id=account_id,
                daily_pnl=daily_pnl,
                starting_capital=starting_capital,
                loss_pct=0.0,
                limit_pct=config.daily_loss_limit_pct,
                trade_allowed=True,
            )

        loss_ratio = abs(daily_pnl) / starting_capital
        loss_pct = float(loss_ratio)
        limit_decimal = Decimal(str(config.daily_loss_limit_pct))
        alert_decimal = Decimal(str(config.daily_loss_alert_threshold_pct))

        # Check loss limit (>= means at or beyond limit)
        if loss_ratio >= limit_decimal:
            self._halted_accounts.add(account_id)
            return DailyLossResult(
                account_id=account_id,
                daily_pnl=daily_pnl,
                starting_capital=starting_capital,
                loss_pct=loss_pct,
                limit_pct=config.daily_loss_limit_pct,
                trade_allowed=False,
                block_reason=BLOCK_DAILY_LOSS_LIMIT,
            )

        # Check warning threshold (sent once per account per day)
        warning_issued = False
        if (
            loss_ratio >= alert_decimal
            and account_id not in self._warning_sent
        ):
            self._warning_sent.add(account_id)
            warning_issued = True

        return DailyLossResult(
            account_id=account_id,
            daily_pnl=daily_pnl,
            starting_capital=starting_capital,
            loss_pct=loss_pct,
            limit_pct=config.daily_loss_limit_pct,
            trade_allowed=True,
            warning_issued=warning_issued,
        )


class RiskManager:
    """Position sizing and risk limit validation.

    Per-account risk evaluation using 1% risk-per-trade formula:
      quantity = int((capital * risk_per_trade_pct) / abs(entry - sl))
    """

    def __init__(self, config: RiskConfig | None = None) -> None:
        self.config = config if config is not None else RiskConfig.defaults()
        self._capital_cache: dict[str, Decimal] = {}
        self.daily_pnl_tracker = DailyPnLTracker()

    def calculate_position_size(
        self,
        account_id: str,
        symbol: str,
        entry_price: Decimal,
        sl_price: Decimal,
        capital: Decimal,
        confidence_result: ConfidenceResult,
        event_position_size_multiplier: float | None = None,
    ) -> PositionSizeResult:
        """Calculate position size based on 1% risk rule.

        Formula: quantity = int((capital * risk_per_trade_pct) / sl_distance)
        Then applies confidence position_size_modifier.
        If event_position_size_multiplier is provided, further reduces quantity.
        """
        # Validate capital is positive
        if capital <= 0:
            return PositionSizeResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                sl_price=sl_price,
                trade_allowed=False,
                block_reason=BLOCK_CAPITAL_UNAVAILABLE,
                capital_used=capital,
                event_position_size_multiplier=event_position_size_multiplier,
            )

        # Check if confidence blocks the trade
        if not confidence_result.trade_allowed:
            return PositionSizeResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                sl_price=sl_price,
                trade_allowed=False,
                block_reason=BLOCK_CONFIDENCE_BLOCKED,
                position_size_modifier=confidence_result.position_size_modifier,
                capital_used=capital,
                event_position_size_multiplier=event_position_size_multiplier,
            )

        sl_distance = abs(entry_price - sl_price)

        # Zero SL distance → cannot calculate
        if sl_distance == 0:
            return PositionSizeResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                sl_price=sl_price,
                sl_distance=sl_distance,
                trade_allowed=False,
                block_reason=BLOCK_POSITION_SIZE_ZERO,
                capital_used=capital,
            )

        # Validate SL distance bounds
        min_sl = entry_price * Decimal(str(self.config.sl_min_distance_pct))
        max_sl = entry_price * Decimal(str(self.config.sl_max_distance_pct))

        if sl_distance < min_sl:
            return PositionSizeResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                sl_price=sl_price,
                sl_distance=sl_distance,
                trade_allowed=False,
                block_reason=BLOCK_SL_TOO_TIGHT,
                capital_used=capital,
            )

        if sl_distance > max_sl:
            return PositionSizeResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                sl_price=sl_price,
                sl_distance=sl_distance,
                trade_allowed=False,
                block_reason=BLOCK_SL_TOO_WIDE,
                capital_used=capital,
            )

        # Calculate risk amount and base quantity
        risk_amount = capital * Decimal(str(self.config.risk_per_trade_pct))
        base_quantity = int(risk_amount / sl_distance)

        # Apply confidence modifier (round DOWN)
        modifier = confidence_result.position_size_modifier
        quantity = int(base_quantity * modifier)

        # Apply event-based position size multiplier (Story 5.3)
        if event_position_size_multiplier is not None:
            if event_position_size_multiplier < 0.0 or event_position_size_multiplier > 1.0:
                logger.warning(
                    "event_position_size_multiplier %.4f out of range [0.0, 1.0] for %s, clamping",
                    event_position_size_multiplier, symbol,
                )
                event_position_size_multiplier = max(0.0, min(1.0, event_position_size_multiplier))
            if event_position_size_multiplier == 0.0:
                logger.info(
                    "Trade blocked for %s: %s (event multiplier=0.0)",
                    symbol, BLOCK_EVENT_POSITION_SIZE_ZERO,
                )
                return PositionSizeResult(
                    symbol=symbol,
                    account_id=account_id,
                    entry_price=entry_price,
                    sl_price=sl_price,
                    sl_distance=sl_distance,
                    risk_amount=risk_amount,
                    trade_allowed=False,
                    block_reason=BLOCK_EVENT_POSITION_SIZE_ZERO,
                    position_size_modifier=modifier,
                    capital_used=capital,
                    event_position_size_multiplier=event_position_size_multiplier,
                )
            quantity = int(quantity * event_position_size_multiplier)
            if quantity < 1:
                logger.info(
                    "Trade blocked for %s: %s (qty after event reduction < 1)",
                    symbol, BLOCK_EVENT_SIZE_BELOW_MINIMUM,
                )
                return PositionSizeResult(
                    symbol=symbol,
                    account_id=account_id,
                    entry_price=entry_price,
                    sl_price=sl_price,
                    sl_distance=sl_distance,
                    risk_amount=risk_amount,
                    trade_allowed=False,
                    block_reason=BLOCK_EVENT_SIZE_BELOW_MINIMUM,
                    position_size_modifier=modifier,
                    capital_used=capital,
                    event_position_size_multiplier=event_position_size_multiplier,
                )

        # Sanity check: quantity too small
        if quantity < 1:
            return PositionSizeResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                sl_price=sl_price,
                sl_distance=sl_distance,
                risk_amount=risk_amount,
                trade_allowed=False,
                block_reason=BLOCK_POSITION_SIZE_ZERO,
                position_size_modifier=modifier,
                capital_used=capital,
                event_position_size_multiplier=event_position_size_multiplier,
            )

        # Sanity check: quantity too large
        if quantity > self.config.max_quantity_sanity:
            return PositionSizeResult(
                symbol=symbol,
                account_id=account_id,
                quantity=quantity,
                entry_price=entry_price,
                sl_price=sl_price,
                sl_distance=sl_distance,
                risk_amount=risk_amount,
                trade_allowed=False,
                block_reason=BLOCK_POSITION_SIZE_EXCESSIVE,
                position_size_modifier=modifier,
                capital_used=capital,
                event_position_size_multiplier=event_position_size_multiplier,
            )

        position_value = entry_price * Decimal(quantity)

        return PositionSizeResult(
            symbol=symbol,
            account_id=account_id,
            quantity=quantity,
            entry_price=entry_price,
            sl_price=sl_price,
            sl_distance=sl_distance,
            risk_amount=risk_amount,
            position_value=position_value,
            position_size_modifier=modifier,
            trade_allowed=True,
            block_reason="",
            capital_used=capital,
            event_position_size_multiplier=event_position_size_multiplier,
        )

    def check_symbol_allocation(
        self,
        symbol: str = "",
        account_id: str = "",
        entry_price: Decimal = Decimal("0"),
        original_quantity: int = 0,
        current_exposure: Decimal = Decimal("0"),
        capital: Decimal = Decimal("0"),
        config: RiskConfig | None = None,
    ) -> SymbolAllocationResult:
        """Check if adding new position would exceed per-stock allocation limit.

        If full quantity exceeds limit, attempts to size down. If even 1 share
        exceeds remaining room, blocks the trade entirely.

        Args:
            config: Optional per-account RiskConfig override. If None, uses self.config.
        """
        effective_config = config if config is not None else self.config
        limit_pct = effective_config.max_symbol_allocation_pct

        # Zero or negative capital → block
        if capital <= 0:
            return SymbolAllocationResult(
                symbol=symbol,
                account_id=account_id,
                allowed=False,
                original_quantity=original_quantity,
                adjusted_quantity=0,
                current_exposure=current_exposure,
                capital=capital,
                limit_pct=limit_pct,
                block_reason=BLOCK_CAPITAL_UNAVAILABLE,
            )

        # Zero or negative entry price → block
        if entry_price <= 0:
            return SymbolAllocationResult(
                symbol=symbol,
                account_id=account_id,
                allowed=False,
                original_quantity=original_quantity,
                adjusted_quantity=0,
                current_exposure=current_exposure,
                capital=capital,
                limit_pct=limit_pct,
                block_reason=BLOCK_MAX_ALLOCATION,
            )

        # Zero quantity → block
        if original_quantity <= 0:
            return SymbolAllocationResult(
                symbol=symbol,
                account_id=account_id,
                allowed=False,
                original_quantity=original_quantity,
                adjusted_quantity=0,
                current_exposure=current_exposure,
                capital=capital,
                limit_pct=limit_pct,
                block_reason=BLOCK_MAX_ALLOCATION,
            )

        # Clamp negative current_exposure to zero (defensive)
        if current_exposure < 0:
            current_exposure = Decimal("0")

        max_allowed = capital * Decimal(str(limit_pct))
        new_position_value = entry_price * Decimal(original_quantity)
        total_exposure = current_exposure + new_position_value

        # Full quantity fits within limit (Decimal comparison — precise)
        if total_exposure <= max_allowed:
            # allocation_pct is float for display/reporting only, not used in limit decisions
            alloc_pct = float(total_exposure / capital)
            return SymbolAllocationResult(
                symbol=symbol,
                account_id=account_id,
                allowed=True,
                original_quantity=original_quantity,
                adjusted_quantity=original_quantity,
                new_position_value=new_position_value,
                current_exposure=current_exposure,
                total_exposure=total_exposure,
                max_allowed_exposure=max_allowed,
                capital=capital,
                allocation_pct=alloc_pct,
                limit_pct=limit_pct,
            )

        # Size-down: calculate max affordable quantity
        remaining_room = max_allowed - current_exposure
        if remaining_room > 0 and entry_price > 0:
            adjusted_qty = int(remaining_room / entry_price)
        else:
            adjusted_qty = 0

        if adjusted_qty >= 1:
            adjusted_value = entry_price * Decimal(adjusted_qty)
            adjusted_total = current_exposure + adjusted_value
            alloc_pct = float(adjusted_total / capital)
            return SymbolAllocationResult(
                symbol=symbol,
                account_id=account_id,
                allowed=True,
                original_quantity=original_quantity,
                adjusted_quantity=adjusted_qty,
                new_position_value=new_position_value,
                current_exposure=current_exposure,
                total_exposure=adjusted_total,
                max_allowed_exposure=max_allowed,
                capital=capital,
                allocation_pct=alloc_pct,
                limit_pct=limit_pct,
                sized_down=True,
            )

        # Cannot fit even 1 share → block
        alloc_pct = float(current_exposure / capital) if capital > 0 else 0.0
        return SymbolAllocationResult(
            symbol=symbol,
            account_id=account_id,
            allowed=False,
            original_quantity=original_quantity,
            adjusted_quantity=0,
            new_position_value=new_position_value,
            current_exposure=current_exposure,
            total_exposure=current_exposure,
            max_allowed_exposure=max_allowed,
            capital=capital,
            allocation_pct=alloc_pct,
            limit_pct=limit_pct,
            block_reason=BLOCK_MAX_ALLOCATION,
        )

    def check_open_positions(
        self,
        current_open_count: int,
        account_id: str = "",
        config: RiskConfig | None = None,
    ) -> OpenPositionsResult:
        """Check if another position can be opened.

        Args:
            config: Optional per-account RiskConfig override. If None, uses self.config.
        """
        effective_config = config if config is not None else self.config
        max_allowed = effective_config.max_open_positions

        # Clamp negative count to zero (defensive)
        if current_open_count < 0:
            current_open_count = 0

        if current_open_count >= max_allowed:
            return OpenPositionsResult(
                account_id=account_id,
                allowed=False,
                current_open_count=current_open_count,
                max_allowed=max_allowed,
                block_reason=BLOCK_MAX_POSITIONS,
            )

        return OpenPositionsResult(
            account_id=account_id,
            allowed=True,
            current_open_count=current_open_count,
            max_allowed=max_allowed,
        )

    def get_account_capital(
        self,
        account_id: str,
        db_capital: Decimal | None = None,
    ) -> Decimal | None:
        """Get account capital with cache → DB fallback.

        In production, FYERS funds API would be called first.
        Cache + fallback pattern for Story 4.1 AC#8.
        """
        # Check cache first
        cached = self._capital_cache.get(account_id)
        if cached is not None:
            return cached

        # Fallback to DB capital
        if db_capital is not None and db_capital > 0:
            self._capital_cache[account_id] = db_capital
            logger.warning(
                "Using DB capital for account %s (FYERS API not yet integrated)",
                account_id,
            )
            return db_capital

        logger.warning("No capital available for account %s", account_id)
        return None

    def cache_capital(
        self, account_id: str, capital: Decimal, db_capital: Decimal | None = None
    ) -> None:
        """Cache fetched capital for an account (for daily refresh).

        If db_capital is provided, logs a warning when the new capital
        differs by more than 10% from the DB value (Task 6.4).
        """
        if db_capital is not None and db_capital > 0:
            drift = abs(capital - db_capital) / db_capital
            if drift > Decimal("0.10"):
                logger.warning(
                    "Capital drift >10%% for account %s: "
                    "fetched=%s, db=%s (%.1f%%)",
                    account_id,
                    capital,
                    db_capital,
                    float(drift * 100),
                )
        self._capital_cache[account_id] = capital

    def calculate_stop_loss(
        self,
        entry_price: Decimal,
        direction: str,
        timeframe: str,
        atr_value: Decimal | None = None,
        pattern_sl_level: Decimal | None = None,
        symbol: str = "",
        account_id: str = "",
        config: RiskConfig | None = None,
    ) -> StopLossResult:
        """Calculate stop-loss price using pattern-based (priority) or ATR-based (fallback).

        Pattern SL is used if provided and within distance bounds. Otherwise
        ATR-based SL is computed using timeframe-specific multipliers.

        Args:
            config: Optional per-account RiskConfig override. If None, uses self.config.
        """
        effective_config = config if config is not None else self.config

        # Validate inputs
        if entry_price <= 0:
            return StopLossResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                direction=direction,
                timeframe=timeframe,
                valid=False,
                block_reason=BLOCK_SL_CALCULATION_FAILED,
            )

        direction_upper = direction.upper()
        if direction_upper not in ("LONG", "SHORT"):
            return StopLossResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                direction=direction,
                timeframe=timeframe,
                valid=False,
                block_reason=BLOCK_SL_CALCULATION_FAILED,
            )

        min_dist = entry_price * Decimal(str(effective_config.sl_min_distance_pct))
        max_dist = entry_price * Decimal(str(effective_config.sl_max_distance_pct))

        # Try pattern-based SL first (priority)
        if pattern_sl_level is not None and pattern_sl_level > 0:
            # Validate SL is on correct side of entry
            correct_side = (
                (direction_upper == "LONG" and pattern_sl_level < entry_price)
                or (direction_upper == "SHORT" and pattern_sl_level > entry_price)
            )
            if correct_side:
                sl_distance = abs(entry_price - pattern_sl_level)
                if min_dist <= sl_distance <= max_dist:
                    sl_distance_pct = float(sl_distance / entry_price)
                    return StopLossResult(
                        symbol=symbol,
                        account_id=account_id,
                        entry_price=entry_price,
                        sl_price=pattern_sl_level,
                        sl_distance=sl_distance,
                        sl_distance_pct=sl_distance_pct,
                        direction=direction_upper,
                        timeframe=timeframe,
                        sl_method="PATTERN",
                        valid=True,
                    )

        # ATR-based fallback
        if atr_value is None or atr_value <= 0:
            return StopLossResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                direction=direction_upper,
                timeframe=timeframe,
                valid=False,
                block_reason=BLOCK_SL_CALCULATION_FAILED,
            )

        # Get timeframe-specific ATR multiplier
        multiplier_map = {
            "5M": effective_config.sl_atr_multiplier_5m,
            "15M": effective_config.sl_atr_multiplier_15m,
            "1H": effective_config.sl_atr_multiplier_1h,
        }
        multiplier = multiplier_map.get(timeframe, effective_config.sl_atr_multiplier_5m)

        sl_distance = atr_value * Decimal(str(multiplier))

        if direction_upper == "LONG":
            sl_price = entry_price - sl_distance
        else:
            sl_price = entry_price + sl_distance

        sl_distance_pct = float(sl_distance / entry_price)

        # Validate distance bounds
        if sl_distance < min_dist:
            return StopLossResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                sl_price=sl_price,
                sl_distance=sl_distance,
                sl_distance_pct=sl_distance_pct,
                direction=direction_upper,
                timeframe=timeframe,
                sl_method="ATR",
                atr_value=atr_value,
                atr_multiplier=multiplier,
                valid=False,
                block_reason=BLOCK_SL_TOO_TIGHT,
            )

        if sl_distance > max_dist:
            return StopLossResult(
                symbol=symbol,
                account_id=account_id,
                entry_price=entry_price,
                sl_price=sl_price,
                sl_distance=sl_distance,
                sl_distance_pct=sl_distance_pct,
                direction=direction_upper,
                timeframe=timeframe,
                sl_method="ATR",
                atr_value=atr_value,
                atr_multiplier=multiplier,
                valid=False,
                block_reason=BLOCK_SL_TOO_WIDE,
            )

        return StopLossResult(
            symbol=symbol,
            account_id=account_id,
            entry_price=entry_price,
            sl_price=sl_price,
            sl_distance=sl_distance,
            sl_distance_pct=sl_distance_pct,
            direction=direction_upper,
            timeframe=timeframe,
            sl_method="ATR",
            atr_value=atr_value,
            atr_multiplier=multiplier,
            valid=True,
        )

    def evaluate_trailing_sl(
        self,
        entry_price: Decimal,
        current_price: Decimal,
        direction: str,
        sl_distance: Decimal,
        peak_profit: Decimal,
        current_sl: Decimal,
        symbol: str = "",
        account_id: str = "",
        config: RiskConfig | None = None,
        prev_candle_low: Decimal | None = None,
        prev_candle_high: Decimal | None = None,
    ) -> TrailingStopResult:
        """Evaluate whether trailing stop-loss should be updated.

        Pure calculation — returns TrailingStopResult with should_update flag.
        The caller is responsible for calling modify_order() if should_update=True.

        Args:
            entry_price: Position entry price.
            current_price: Current market price.
            direction: "LONG" or "SHORT".
            sl_distance: Initial SL distance (1R risk per share).
            peak_profit: Highest unrealized P&L per share seen so far.
            current_sl: Current stop-loss price.
            symbol: Trading symbol.
            account_id: Account identifier.
            config: Optional per-account RiskConfig override.
        """
        effective_config = config if config is not None else self.config

        activation_r = effective_config.trailing_sl_activation_r
        lock_pct = effective_config.trailing_sl_lock_pct
        threshold_pct = effective_config.trailing_sl_modification_threshold_pct

        base_kwargs = dict(
            symbol=symbol,
            account_id=account_id,
            entry_price=entry_price,
            current_price=current_price,
            direction=direction,
            current_sl=current_sl,
            activation_r=activation_r,
            lock_pct=lock_pct,
        )

        # 2.10 Validate inputs
        if entry_price <= 0 or sl_distance <= 0:
            return TrailingStopResult(
                **base_kwargs,
                should_update=False,
                update_reason="INVALID_INPUT",
            )

        direction_upper = direction.upper()
        if direction_upper not in ("LONG", "SHORT"):
            return TrailingStopResult(
                **base_kwargs,
                should_update=False,
                update_reason="INVALID_INPUT",
            )

        # 2.12 Clamp negative peak_profit to 0
        if peak_profit < 0:
            peak_profit = Decimal("0")

        # 2.2 Calculate unrealized P&L
        if direction_upper == "LONG":
            unrealized_pnl = current_price - entry_price
        else:
            unrealized_pnl = entry_price - current_price

        # 2.3 Calculate R-multiple
        r_multiple = unrealized_pnl / sl_distance

        # 2.5 Update peak profit
        new_peak = max(peak_profit, unrealized_pnl)

        base_kwargs.update(
            peak_profit=new_peak,
            unrealized_pnl=unrealized_pnl,
            r_multiple=r_multiple,
        )

        # 2.4 Activation check
        if r_multiple < Decimal(str(activation_r)):
            return TrailingStopResult(
                **base_kwargs,
                should_update=False,
                update_reason="NOT_ACTIVATED",
            )

        # 2.4b Determine effective lock_pct (Story 10.8 tightening)
        tighten_r = effective_config.trailing_sl_tighten_r
        tightened = r_multiple >= Decimal(str(tighten_r))
        if tightened:
            effective_lock_pct = effective_config.trailing_sl_tighten_lock_pct
        else:
            effective_lock_pct = lock_pct
        base_kwargs["lock_pct"] = effective_lock_pct

        # 2.6 Calculate new SL
        lock = Decimal(str(effective_lock_pct))
        # At exactly 1R: move to breakeven (entry price)
        if r_multiple >= Decimal(str(activation_r)) and r_multiple < Decimal(str(tighten_r)):
            if direction_upper == "LONG":
                # Candle-structure trailing: use prev candle low if available
                if prev_candle_low is not None and prev_candle_low > entry_price:
                    new_sl = prev_candle_low
                else:
                    new_sl = entry_price  # breakeven
            else:
                if prev_candle_high is not None and prev_candle_high < entry_price:
                    new_sl = prev_candle_high
                else:
                    new_sl = entry_price  # breakeven
        else:
            # Beyond tighten_r: tight candle-structure trail
            if direction_upper == "LONG":
                if prev_candle_low is not None:
                    new_sl = prev_candle_low
                else:
                    # Fallback to percentage if no candle data
                    new_sl = entry_price + (new_peak * lock)
            else:
                if prev_candle_high is not None:
                    new_sl = prev_candle_high
                else:
                    new_sl = entry_price - (new_peak * lock)

        # 2.11 Safety check: SL should never move against direction
        if direction_upper == "LONG" and new_sl < current_sl:
            new_sl = current_sl
            logger.warning(
                "Trailing SL safety: LONG new_sl < current_sl for %s/%s, clamped",
                symbol,
                account_id,
            )

        if direction_upper == "SHORT" and new_sl > current_sl:
            new_sl = current_sl
            logger.warning(
                "Trailing SL safety: SHORT new_sl > current_sl for %s/%s, clamped",
                symbol,
                account_id,
            )

        base_kwargs["new_sl"] = new_sl

        # 2.7 Direction guard
        if direction_upper == "LONG" and new_sl <= current_sl:
            return TrailingStopResult(
                **base_kwargs,
                should_update=False,
                update_reason="NO_IMPROVEMENT",
            )

        if direction_upper == "SHORT" and new_sl >= current_sl:
            return TrailingStopResult(
                **base_kwargs,
                should_update=False,
                update_reason="NO_IMPROVEMENT",
            )

        # 2.8 Modification threshold
        threshold = entry_price * Decimal(str(threshold_pct))
        if abs(new_sl - current_sl) <= threshold:
            return TrailingStopResult(
                **base_kwargs,
                should_update=False,
                update_reason="BELOW_THRESHOLD",
            )

        # 2.9 All checks pass
        update_reason = ""
        if tightened:
            update_reason = f"tightened at {r_multiple:.1f}R"
        return TrailingStopResult(
            **base_kwargs,
            should_update=True,
            update_reason=update_reason,
        )

    def evaluate_time_based_exit(
        self,
        current_time_ist: datetime,
        config: RiskConfig | None = None,
    ) -> TimeBasedExitResult:
        """Evaluate whether time-based exit actions should be taken.

        Pure calculation — returns TimeBasedExitResult with action flags.
        The caller decides what to do based on the result.

        Args:
            current_time_ist: Current datetime in IST (caller provides).
            config: Optional per-account RiskConfig override.
        """
        effective_config = config if config is not None else self.config

        cutoff_str = effective_config.new_trade_cutoff_time
        squareoff_str = effective_config.auto_squareoff_time
        warning_min = effective_config.auto_squareoff_warning_minutes

        base_kwargs = dict(
            cutoff_time=cutoff_str,
            squareoff_time=squareoff_str,
            warning_minutes=warning_min,
            current_time_ist=current_time_ist.strftime("%H:%M"),
        )

        # Parse time strings
        try:
            cutoff_time = datetime.strptime(cutoff_str, "%H:%M").time()
            squareoff_time = datetime.strptime(squareoff_str, "%H:%M").time()
        except (ValueError, TypeError):
            logger.error(
                "Invalid market session time config: cutoff=%r, squareoff=%r",
                cutoff_str,
                squareoff_str,
            )
            return TimeBasedExitResult(
                **base_kwargs,
                should_block_new_trades=True,
                block_reason="CONFIG_ERROR",
            )

        current_t = current_time_ist.time()

        # Calculate warning time
        today_date = current_time_ist.date()
        squareoff_dt = datetime.combine(today_date, squareoff_time)
        warning_dt = squareoff_dt - timedelta(minutes=warning_min)
        warning_time = warning_dt.time()

        # Calculate minutes to squareoff
        if current_t >= squareoff_time:
            minutes_to_squareoff = 0
        else:
            current_dt = datetime.combine(today_date, current_t)
            diff = squareoff_dt - current_dt
            minutes_to_squareoff = int(diff.total_seconds() / 60)

        should_block = False
        should_warn = False
        should_squareoff = False
        block_reason = ""

        # Check squareoff first (most urgent)
        if current_t >= squareoff_time:
            should_squareoff = True
            should_warn = True
            should_block = True
            block_reason = "NEW_TRADE_CUTOFF"

        # Check warning time
        elif current_t >= warning_time:
            should_warn = True
            should_block = True
            block_reason = "NEW_TRADE_CUTOFF"

        # Check cutoff time
        elif current_t >= cutoff_time:
            should_block = True
            block_reason = "NEW_TRADE_CUTOFF"

        return TimeBasedExitResult(
            **base_kwargs,
            should_block_new_trades=should_block,
            should_warn=should_warn,
            should_squareoff=should_squareoff,
            block_reason=block_reason,
            minutes_to_squareoff=minutes_to_squareoff,
        )

    def check_cooldown(
        self,
        account_id: str,
        last_trade_pnl: float,
        last_trade_closed_at: datetime,
        cooldown_minutes: int = 15,
    ) -> bool:
        """Return True if account is in cooldown (should NOT trade).

        Cooldown applies when the last trade was a loss AND less than
        cooldown_minutes have elapsed since it closed.  Pure calculation
        -- no DB access.
        """
        if last_trade_pnl >= 0:
            return False
        elapsed = (datetime.now(last_trade_closed_at.tzinfo) - last_trade_closed_at).total_seconds() / 60
        return elapsed < cooldown_minutes

    def check_daily_profit_target(
        self,
        daily_pnl: float,
        capital: float,
        target_pct: float = 0.02,
    ) -> bool:
        """Return True if daily profit target has been reached.

        target_pct is a decimal fraction (0.02 = 2%).  Pure calculation.
        """
        if capital <= 0:
            return False
        return daily_pnl >= capital * target_pct

    def check_max_trades_per_day(
        self,
        trade_count: int,
        max_trades: int = 6,
    ) -> bool:
        """Return True if maximum daily trades reached.

        Pure calculation -- no DB access.
        """
        return trade_count >= max_trades

    def check_daily_loss_limit(self, account_id: str) -> DailyLossResult:
        """Check if account has hit daily loss limit.

        Delegates to DailyPnLTracker using this manager's config.
        """
        return self.daily_pnl_tracker.check_daily_loss(account_id, self.config)

    def clear_capital_cache(self) -> None:
        """Clear capital cache (for daily reset at capital_refresh_time)."""
        self._capital_cache.clear()


async def audit_position_sizing(result: PositionSizeResult) -> None:
    """Log position sizing result to audit trail.

    Uses POSITION_SIZED for allowed trades, POSITION_BLOCKED for blocked.
    Failures are logged as warnings and never crash the system.
    """
    try:
        from backend.utils.audit import audit_trade_decision

        if result.trade_allowed:
            event_type = "POSITION_SIZED"
            description = (
                f"Position sized: {result.quantity} shares of {result.symbol}, "
                f"risk={result.risk_amount}, SL distance={result.sl_distance}, "
                f"modifier={result.position_size_modifier}"
            )
        else:
            event_type = "POSITION_BLOCKED"
            description = (
                f"Position blocked for {result.symbol}: {result.block_reason}, "
                f"SL distance={result.sl_distance}, modifier={result.position_size_modifier}"
            )

        await audit_trade_decision(
            event_type=event_type,
            event_description=description,
            decision_reasoning=result.block_reason if result.block_reason else None,
            symbol=result.symbol if result.symbol else None,
            account_id=result.account_id if result.account_id else None,
            trade_executed=result.trade_allowed,
            all_dimension_scores={
                "quantity": result.quantity,
                "risk_amount": str(result.risk_amount),
                "sl_distance": str(result.sl_distance),
                "position_size_modifier": result.position_size_modifier,
                "capital_used": str(result.capital_used),
                "position_value": str(result.position_value),
            },
        )
    except Exception:
        logger.warning(
            "Failed to audit position sizing for %s/%s",
            result.account_id,
            result.symbol,
        )


async def audit_daily_loss_event(result: DailyLossResult) -> None:
    """Log daily loss limit or warning event to audit trail.

    Uses DAILY_LOSS_LIMIT_REACHED for halts, DAILY_LOSS_WARNING for warnings.
    Failures are logged as warnings and never crash the system.
    """
    try:
        from backend.utils.audit import audit_trade_decision

        if not result.trade_allowed:
            event_type = "DAILY_LOSS_LIMIT_REACHED"
            description = (
                f"Daily loss limit reached for {result.account_id}: "
                f"P&L={result.daily_pnl}, loss={result.loss_pct:.2%}, "
                f"limit={result.limit_pct:.2%}"
            )
        elif result.warning_issued:
            event_type = DAILY_LOSS_WARNING
            description = (
                f"Daily loss warning for {result.account_id}: "
                f"P&L={result.daily_pnl}, loss={result.loss_pct:.2%}, "
                f"limit={result.limit_pct:.2%}"
            )
        else:
            return

        await audit_trade_decision(
            event_type=event_type,
            event_description=description,
            decision_reasoning=result.block_reason if result.block_reason else None,
            account_id=result.account_id if result.account_id else None,
            trade_executed=False if not result.trade_allowed else True,
            all_dimension_scores={
                "daily_pnl": str(result.daily_pnl),
                "starting_capital": str(result.starting_capital),
                "loss_pct": result.loss_pct,
                "limit_pct": result.limit_pct,
            },
        )
    except Exception:
        logger.warning(
            "Failed to audit daily loss event for %s",
            result.account_id,
        )


async def audit_symbol_allocation_event(result: SymbolAllocationResult) -> None:
    """Log symbol allocation block or size-down event to audit trail.

    Uses SYMBOL_ALLOCATION_BLOCKED for blocks, SYMBOL_ALLOCATION_SIZED_DOWN
    for reductions. No event logged when trade passes without adjustment.
    Failures are logged as warnings and never crash the system.
    """
    try:
        # Only log when allocation check actually limits the trade
        if result.allowed and not result.sized_down:
            return

        from backend.utils.audit import audit_trade_decision

        if not result.allowed:
            event_type = "SYMBOL_ALLOCATION_BLOCKED"
            description = (
                f"Symbol allocation blocked for {result.symbol} "
                f"({result.account_id}): "
                f"requested {result.original_quantity} shares, "
                f"allocation {result.allocation_pct:.1%} >= limit {result.limit_pct:.1%}"
            )
        else:
            event_type = "SYMBOL_ALLOCATION_SIZED_DOWN"
            description = (
                f"Symbol allocation sized down for {result.symbol} "
                f"({result.account_id}): "
                f"{result.original_quantity} → {result.adjusted_quantity} shares, "
                f"allocation {result.allocation_pct:.1%} / limit {result.limit_pct:.1%}"
            )

        await audit_trade_decision(
            event_type=event_type,
            event_description=description,
            decision_reasoning=result.block_reason if result.block_reason else None,
            symbol=result.symbol if result.symbol else None,
            account_id=result.account_id if result.account_id else None,
            trade_executed=result.allowed,
            all_dimension_scores={
                "original_quantity": result.original_quantity,
                "adjusted_quantity": result.adjusted_quantity,
                "current_exposure": str(result.current_exposure),
                "new_position_value": str(result.new_position_value),
                "max_allowed_exposure": str(result.max_allowed_exposure),
                "allocation_pct": result.allocation_pct,
                "limit_pct": result.limit_pct,
                "capital": str(result.capital),
            },
        )
    except Exception:
        logger.warning(
            "Failed to audit symbol allocation event for %s/%s",
            result.account_id,
            result.symbol,
        )


async def audit_position_limit_event(result: OpenPositionsResult) -> None:
    """Log position limit block event to audit trail.

    Uses POSITION_LIMIT_BLOCKED for blocks. No event logged when trade
    passes the check. Failures are logged as warnings and never crash.
    """
    try:
        if result.allowed:
            return

        from backend.utils.audit import audit_trade_decision

        event_type = "POSITION_LIMIT_BLOCKED"
        description = (
            f"Position limit reached for {result.account_id}: "
            f"{result.current_open_count}/{result.max_allowed} positions open"
        )

        await audit_trade_decision(
            event_type=event_type,
            event_description=description,
            decision_reasoning=result.block_reason if result.block_reason else None,
            account_id=result.account_id if result.account_id else None,
            trade_executed=False,
            all_dimension_scores={
                "current_open_count": result.current_open_count,
                "max_allowed": result.max_allowed,
            },
        )
    except Exception:
        logger.warning(
            "Failed to audit position limit event for %s",
            result.account_id,
        )


async def audit_stop_loss_event(
    sl_result: StopLossResult,
    order_response: "OrderResponse | None" = None,
) -> None:
    """Log stop-loss order placement result to audit trail.

    Uses SL_ORDER_PLACED for successful placements, SL_ORDER_FAILED for failures.
    No event logged when order_response is None (calculation only).
    Failures are logged as warnings and never crash the system.
    """
    try:
        if order_response is None:
            return

        from backend.utils.audit import audit_trade_decision

        if order_response.success:
            event_type = "SL_ORDER_PLACED"
            description = (
                f"SL order placed for {sl_result.symbol} ({sl_result.account_id}): "
                f"SL={sl_result.sl_price}, method={sl_result.sl_method}, "
                f"order_id={order_response.order_id}"
            )
        else:
            event_type = "SL_ORDER_FAILED"
            description = (
                f"SL order failed for {sl_result.symbol} ({sl_result.account_id}): "
                f"SL={sl_result.sl_price}, error={order_response.message}"
            )

        await audit_trade_decision(
            event_type=event_type,
            event_description=description,
            decision_reasoning=sl_result.block_reason if sl_result.block_reason else None,
            symbol=sl_result.symbol if sl_result.symbol else None,
            account_id=sl_result.account_id if sl_result.account_id else None,
            trade_executed=order_response.success,
            all_dimension_scores={
                "entry_price": str(sl_result.entry_price),
                "sl_price": str(sl_result.sl_price),
                "sl_distance": str(sl_result.sl_distance),
                "sl_distance_pct": sl_result.sl_distance_pct,
                "sl_method": sl_result.sl_method,
                "atr_multiplier": sl_result.atr_multiplier,
                "order_id": order_response.order_id,
                "order_status": order_response.status,
            },
        )
    except Exception:
        logger.warning(
            "Failed to audit stop loss event for %s/%s",
            sl_result.account_id,
            sl_result.symbol,
        )


async def audit_trailing_sl_event(
    trailing_result: TrailingStopResult,
    order_response: "OrderResponse | None" = None,
) -> None:
    """Log trailing stop-loss update result to audit trail.

    Uses TRAILING_SL_UPDATED for successful modifications,
    TRAILING_SL_UPDATE_FAILED for failures.
    No event when should_update is False or order_response is None.
    Failures are logged as warnings and never crash the system.
    """
    try:
        if not trailing_result.should_update:
            return

        if order_response is None:
            return

        from backend.utils.audit import audit_trade_decision

        if order_response.success:
            event_type = "TRAILING_SL_UPDATED"
            description = (
                f"Trailing SL updated for {trailing_result.symbol} "
                f"({trailing_result.account_id}): "
                f"{trailing_result.current_sl} → {trailing_result.new_sl}, "
                f"peak_profit={trailing_result.peak_profit}, "
                f"R={trailing_result.r_multiple}"
            )
        else:
            event_type = "TRAILING_SL_UPDATE_FAILED"
            description = (
                f"Trailing SL update failed for {trailing_result.symbol} "
                f"({trailing_result.account_id}): "
                f"new_sl={trailing_result.new_sl}, "
                f"error={order_response.message}"
            )

        await audit_trade_decision(
            event_type=event_type,
            event_description=description,
            decision_reasoning=trailing_result.update_reason if trailing_result.update_reason else None,
            symbol=trailing_result.symbol if trailing_result.symbol else None,
            account_id=trailing_result.account_id if trailing_result.account_id else None,
            trade_executed=order_response.success,
            all_dimension_scores={
                "entry_price": str(trailing_result.entry_price),
                "current_sl": str(trailing_result.current_sl),
                "new_sl": str(trailing_result.new_sl),
                "peak_profit": str(trailing_result.peak_profit),
                "r_multiple": str(trailing_result.r_multiple),
                "unrealized_pnl": str(trailing_result.unrealized_pnl),
                "lock_pct": str(trailing_result.lock_pct),
                "tightened": str("tighten" in (trailing_result.update_reason or "").lower()),
                "order_id": order_response.order_id,
                "order_status": order_response.status,
            },
        )
    except Exception:
        logger.warning(
            "Failed to audit trailing SL event for %s/%s",
            trailing_result.account_id,
            trailing_result.symbol,
        )


async def audit_time_based_exit_event(
    exit_result: TimeBasedExitResult,
    order_response: "OrderResponse | None" = None,
    symbol: str = "",
    account_id: str = "",
    is_trade_block: bool = False,
) -> None:
    """Log time-based exit event to audit trail.

    Uses TIME_BASED_EXIT for successful position closures,
    TIME_BASED_EXIT_FAILED for failures,
    NEW_TRADE_BLOCKED_EOD for blocked trades.
    No event when no action taken (before cutoff, no flags set).
    Failures are logged as warnings and never crash the system.
    """
    try:
        # Determine event type
        if is_trade_block and exit_result.should_block_new_trades:
            event_type = "NEW_TRADE_BLOCKED_EOD"
            description = (
                f"New trade blocked for {symbol} ({account_id}): "
                f"reason={exit_result.block_reason}, "
                f"current_time={exit_result.current_time_ist}"
            )
        elif order_response is not None and exit_result.should_squareoff:
            if order_response.success:
                event_type = "TIME_BASED_EXIT"
                description = (
                    f"Time-based exit for {symbol} ({account_id}): "
                    f"positions closed at {exit_result.current_time_ist}, "
                    f"squareoff_time={exit_result.squareoff_time}"
                )
            else:
                event_type = "TIME_BASED_EXIT_FAILED"
                description = (
                    f"Time-based exit failed for {symbol} ({account_id}): "
                    f"error={order_response.message}, "
                    f"current_time={exit_result.current_time_ist}"
                )
        else:
            return

        from backend.utils.audit import audit_trade_decision

        await audit_trade_decision(
            event_type=event_type,
            event_description=description,
            decision_reasoning=exit_result.block_reason if exit_result.block_reason else None,
            symbol=symbol if symbol else None,
            account_id=account_id if account_id else None,
            trade_executed=order_response.success if order_response else False,
            all_dimension_scores={
                "current_time_ist": exit_result.current_time_ist,
                "cutoff_time": exit_result.cutoff_time,
                "squareoff_time": exit_result.squareoff_time,
                "should_block": exit_result.should_block_new_trades,
                "should_warn": exit_result.should_warn,
                "should_squareoff": exit_result.should_squareoff,
            },
        )
    except Exception:
        logger.warning(
            "Failed to audit time-based exit event for %s/%s",
            account_id,
            symbol,
        )
