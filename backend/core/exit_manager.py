"""Exit Priority Framework — 6-level exit priority system.

Story 10.1: Provides a pluggable framework that checks exit conditions in
priority order (1-6), short-circuiting on the first triggered exit.
Priority 1 (Stop-Loss) is fully implemented; Priority 2 (ATR Target) added
in Story 10.4; Priority 3 (S/R Zone) added in Story 10.5;
Priority 5 (Dead Trade) added in Story 10.6;
Priority 6 (Max Time) added in Story 10.7;
Priority 4 (Momentum Death) added in Story 12.5.

Contains:
- EXIT_REASON_* constants and EXIT_PRIORITY_MAP
- ExitPriorityConfig: Frozen dataclass for framework configuration
- ATRTargetConfig: Frozen dataclass for ATR target exit configuration
- SRZoneConfig: Frozen dataclass for S/R zone exit configuration
- DeadTradeConfig: Frozen dataclass for dead trade exit configuration
- MaxTimeConfig: Frozen dataclass for max time exit configuration
- MomentumDeathConfig: Frozen dataclass for momentum death exit configuration
- ExitCheckResult: Frozen dataclass for exit evaluation results
- ExitPriorityChecker: Engine class that evaluates exit conditions
"""

import logging
from dataclasses import dataclass
from decimal import Decimal

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Exit reason constants (AC #4)
# ---------------------------------------------------------------------------

EXIT_REASON_STOP_LOSS = "STOP_LOSS"             # Priority 1
EXIT_REASON_ATR_TARGET = "ATR_TARGET"            # Priority 2
EXIT_REASON_SR_ZONE = "SR_ZONE"                  # Priority 3
EXIT_REASON_MOMENTUM_DEATH = "MOMENTUM_DEATH"    # Priority 4
EXIT_REASON_DEAD_TRADE = "DEAD_TRADE"            # Priority 5
EXIT_REASON_MAX_TIME = "MAX_TIME"                # Priority 6

EXIT_PRIORITY_MAP: dict[str, int] = {
    EXIT_REASON_STOP_LOSS: 1,
    EXIT_REASON_ATR_TARGET: 2,
    EXIT_REASON_SR_ZONE: 3,
    EXIT_REASON_MOMENTUM_DEATH: 4,
    EXIT_REASON_DEAD_TRADE: 5,
    EXIT_REASON_MAX_TIME: 6,
}

# Checker dispatch — ordered list of (reason, method_name) tuples
_PRIORITY_CHECKERS: list[tuple[str, str]] = [
    (EXIT_REASON_STOP_LOSS, "_check_stop_loss"),
    (EXIT_REASON_ATR_TARGET, "_check_atr_target"),
    (EXIT_REASON_SR_ZONE, "_check_sr_zone"),
    (EXIT_REASON_MOMENTUM_DEATH, "_check_momentum_death"),
    (EXIT_REASON_DEAD_TRADE, "_check_dead_trade"),
    (EXIT_REASON_MAX_TIME, "_check_max_time"),
]

# ---------------------------------------------------------------------------
# Module-level defaults
# ---------------------------------------------------------------------------

_DEFAULT_ENABLED = True
_DEFAULT_PRIORITY_LEVELS = 6
_DEFAULT_CHECK_INTERVAL_SECONDS = 5
_DEFAULT_AUDIT_ENABLED = True

# DB parameter names → class field names
_EXIT_PRIORITY_DB_PARAM_MAP: dict[str, str] = {
    "exit_priority_enabled": "enabled",
    "exit_priority_levels": "priority_levels",
    "exit_check_interval_seconds": "check_interval_seconds",
    "exit_audit_enabled": "audit_enabled",
}

# ATR Target defaults (Story 10.4)
_DEFAULT_ATR_TARGET_MULTIPLIER_5M = 1.5
_DEFAULT_ATR_TARGET_MULTIPLIER_15M = 2.0
_DEFAULT_ATR_TARGET_MULTIPLIER_1H = 2.5

_ATR_TARGET_DB_PARAM_MAP: dict[str, str] = {
    "exit_atr_target_multiplier_5m": "multiplier_5m",
    "exit_atr_target_multiplier_15m": "multiplier_15m",
    "exit_atr_target_multiplier_1h": "multiplier_1h",
}

# S/R Zone defaults (Story 10.5)
_DEFAULT_SR_ZONE_TOLERANCE_PCT = 0.003

_SR_ZONE_DB_PARAM_MAP: dict[str, str] = {
    "exit_sr_zone_tolerance_pct": "tolerance_pct",
}

# Dead Trade defaults (Story 10.6)
_DEFAULT_DEAD_TRADE_CONFIDENCE_THRESHOLD = 40
_DEFAULT_DEAD_TRADE_HALFWAY_PCT = 0.5

_DEAD_TRADE_DB_PARAM_MAP: dict[str, str] = {
    "exit_dead_trade_confidence_threshold": "confidence_threshold",
    "exit_dead_trade_halfway_pct": "halfway_pct",
}

# Max Time defaults (Story 10.7)
_DEFAULT_MAX_TIME_BUFFER_CANDLES = 2

_MAX_TIME_DB_PARAM_MAP: dict[str, str] = {
    "exit_max_time_buffer_candles": "buffer_candles",
}

_CANDLE_DURATION_MINUTES: dict[str, int] = {
    "5M": 5,
    "15M": 15,
    "1H": 60,
}

# Momentum Death defaults (Story 12.5)
_DEFAULT_MOMENTUM_DEATH_RSI_LONG_THRESHOLD = 75.0
_DEFAULT_MOMENTUM_DEATH_RSI_SHORT_THRESHOLD = 25.0

_MOMENTUM_DEATH_DB_PARAM_MAP: dict[str, str] = {
    "momentum_death_rsi_long_threshold": "rsi_long_threshold",
    "momentum_death_rsi_short_threshold": "rsi_short_threshold",
}

_MOMENTUM_DEATH_TYPE_MAP: dict[str, type] = {
    "rsi_long_threshold": float,
    "rsi_short_threshold": float,
}


# ---------------------------------------------------------------------------
# ExitPriorityConfig (AC #3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExitPriorityConfig:
    """Immutable configuration for exit priority framework."""

    enabled: bool = _DEFAULT_ENABLED
    priority_levels: int = _DEFAULT_PRIORITY_LEVELS
    check_interval_seconds: int = _DEFAULT_CHECK_INTERVAL_SECONDS
    audit_enabled: bool = _DEFAULT_AUDIT_ENABLED

    @classmethod
    def defaults(cls) -> "ExitPriorityConfig":
        return cls()

    @classmethod
    def from_database(cls, session, account_id: str | None = None) -> "ExitPriorityConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'exit_priority'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load exit priority config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        enabled = _DEFAULT_ENABLED
        priority_levels = _DEFAULT_PRIORITY_LEVELS
        check_interval_seconds = _DEFAULT_CHECK_INTERVAL_SECONDS
        audit_enabled = _DEFAULT_AUDIT_ENABLED

        for row in result:
            field = _EXIT_PRIORITY_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "enabled":
                    enabled = row.parameter_value.lower() in ("true", "1", "yes")
                elif field == "priority_levels":
                    priority_levels = int(row.parameter_value)
                elif field == "check_interval_seconds":
                    check_interval_seconds = int(row.parameter_value)
                elif field == "audit_enabled":
                    audit_enabled = row.parameter_value.lower() in ("true", "1", "yes")
            except (ValueError, TypeError, AttributeError) as exc:
                logger.warning(
                    "Invalid exit priority config value for %s: %s, using default",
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
                    field = _EXIT_PRIORITY_DB_PARAM_MAP.get(arow.config_key)
                    try:
                        if field == "enabled":
                            enabled = arow.config_value.lower() in ("true", "1", "yes")
                        elif field == "priority_levels":
                            priority_levels = int(arow.config_value)
                        elif field == "check_interval_seconds":
                            check_interval_seconds = int(arow.config_value)
                        elif field == "audit_enabled":
                            audit_enabled = arow.config_value.lower() in ("true", "1", "yes")
                    except (ValueError, TypeError, AttributeError) as exc:
                        logger.warning(
                            "Invalid account config override for %s: %s",
                            arow.config_key, exc,
                        )
            except Exception:
                logger.warning("Failed to load account overrides for %s", account_id)

        return cls(
            enabled=enabled,
            priority_levels=priority_levels,
            check_interval_seconds=check_interval_seconds,
            audit_enabled=audit_enabled,
        )


# ---------------------------------------------------------------------------
# ATRTargetConfig (Story 10.4)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ATRTargetConfig:
    """Immutable configuration for ATR target exit multipliers."""

    multiplier_5m: float = _DEFAULT_ATR_TARGET_MULTIPLIER_5M
    multiplier_15m: float = _DEFAULT_ATR_TARGET_MULTIPLIER_15M
    multiplier_1h: float = _DEFAULT_ATR_TARGET_MULTIPLIER_1H

    @classmethod
    def defaults(cls) -> "ATRTargetConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ATRTargetConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'exit_atr_target'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load ATR target config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        multiplier_5m = _DEFAULT_ATR_TARGET_MULTIPLIER_5M
        multiplier_15m = _DEFAULT_ATR_TARGET_MULTIPLIER_15M
        multiplier_1h = _DEFAULT_ATR_TARGET_MULTIPLIER_1H

        for row in result:
            field = _ATR_TARGET_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "multiplier_5m":
                    multiplier_5m = float(row.parameter_value)
                elif field == "multiplier_15m":
                    multiplier_15m = float(row.parameter_value)
                elif field == "multiplier_1h":
                    multiplier_1h = float(row.parameter_value)
            except (ValueError, TypeError, AttributeError) as exc:
                logger.warning(
                    "Invalid ATR target config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        return cls(
            multiplier_5m=multiplier_5m,
            multiplier_15m=multiplier_15m,
            multiplier_1h=multiplier_1h,
        )

    def get_multiplier(self, timeframe: str) -> float:
        """Return the ATR target multiplier for a given timeframe."""
        tf = timeframe.upper()
        if tf == "5M":
            return self.multiplier_5m
        elif tf == "15M":
            return self.multiplier_15m
        elif tf == "1H":
            return self.multiplier_1h
        return self.multiplier_5m  # safe fallback for unknown timeframes


# ---------------------------------------------------------------------------
# SRZoneConfig (Story 10.5)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SRZoneConfig:
    """Immutable configuration for S/R zone exit tolerance."""

    tolerance_pct: float = _DEFAULT_SR_ZONE_TOLERANCE_PCT

    @classmethod
    def defaults(cls) -> "SRZoneConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "SRZoneConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'exit_sr_zone'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load S/R zone config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        tolerance_pct = _DEFAULT_SR_ZONE_TOLERANCE_PCT

        for row in result:
            field = _SR_ZONE_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "tolerance_pct":
                    tolerance_pct = float(row.parameter_value)
            except (ValueError, TypeError, AttributeError) as exc:
                logger.warning(
                    "Invalid S/R zone config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        return cls(tolerance_pct=tolerance_pct)


# ---------------------------------------------------------------------------
# DeadTradeConfig (Story 10.6)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DeadTradeConfig:
    """Immutable configuration for dead trade exit thresholds."""

    confidence_threshold: int = _DEFAULT_DEAD_TRADE_CONFIDENCE_THRESHOLD
    halfway_pct: float = _DEFAULT_DEAD_TRADE_HALFWAY_PCT

    @classmethod
    def defaults(cls) -> "DeadTradeConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "DeadTradeConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'exit_dead_trade'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load dead trade config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        confidence_threshold = _DEFAULT_DEAD_TRADE_CONFIDENCE_THRESHOLD
        halfway_pct = _DEFAULT_DEAD_TRADE_HALFWAY_PCT

        for row in result:
            field = _DEAD_TRADE_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "confidence_threshold":
                    confidence_threshold = int(row.parameter_value)
                elif field == "halfway_pct":
                    halfway_pct = float(row.parameter_value)
            except (ValueError, TypeError, AttributeError) as exc:
                logger.warning(
                    "Invalid dead trade config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        return cls(
            confidence_threshold=confidence_threshold,
            halfway_pct=halfway_pct,
        )


# ---------------------------------------------------------------------------
# MaxTimeConfig (Story 10.7)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MaxTimeConfig:
    """Immutable configuration for max time exit buffer."""

    buffer_candles: int = _DEFAULT_MAX_TIME_BUFFER_CANDLES

    @classmethod
    def defaults(cls) -> "MaxTimeConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "MaxTimeConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'exit_max_time'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load max time config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        buffer_candles = _DEFAULT_MAX_TIME_BUFFER_CANDLES

        for row in result:
            field = _MAX_TIME_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "buffer_candles":
                    buffer_candles = int(row.parameter_value)
            except (ValueError, TypeError, AttributeError) as exc:
                logger.warning(
                    "Invalid max time config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        return cls(buffer_candles=buffer_candles)

    def get_buffer_minutes(self, timeframe: str) -> int | None:
        """Return buffer duration in minutes for a given timeframe."""
        tf = timeframe.upper()
        candle_duration = _CANDLE_DURATION_MINUTES.get(tf)
        if candle_duration is None:
            return None
        return self.buffer_candles * candle_duration


# ---------------------------------------------------------------------------
# MomentumDeathConfig (Story 12.5)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MomentumDeathConfig:
    """Configuration for momentum death exit (Story 12.5)."""

    rsi_long_threshold: float = _DEFAULT_MOMENTUM_DEATH_RSI_LONG_THRESHOLD
    rsi_short_threshold: float = _DEFAULT_MOMENTUM_DEATH_RSI_SHORT_THRESHOLD

    @classmethod
    def defaults(cls) -> "MomentumDeathConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "MomentumDeathConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'momentum_death'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load momentum death config, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _MOMENTUM_DEATH_DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    target_type = _MOMENTUM_DEATH_TYPE_MAP[field_name]
                    kwargs[field_name] = target_type(raw)
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)


# ---------------------------------------------------------------------------
# ExitCheckResult (AC #5, #6)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExitCheckResult:
    """Immutable result from exit priority evaluation."""

    symbol: str
    account_id: str
    should_exit: bool
    exit_reason: str
    exit_priority: int
    exit_price: Decimal | None
    details: str
    checks_performed: int

    @classmethod
    def no_exit(cls, symbol: str, account_id: str) -> "ExitCheckResult":
        """Factory for no-exit result after all 6 checks pass."""
        return cls(
            symbol=symbol,
            account_id=account_id,
            should_exit=False,
            exit_reason="",
            exit_priority=0,
            exit_price=None,
            details="",
            checks_performed=6,
        )


# ---------------------------------------------------------------------------
# ExitPriorityChecker (AC #1, #2, #7, #8, #9)
# ---------------------------------------------------------------------------


class ExitPriorityChecker:
    """Evaluates exit conditions in priority order with short-circuit.

    Pure engine: receives position and market data. Does NOT query the
    database or place orders.
    """

    def __init__(
        self,
        config: ExitPriorityConfig | None = None,
        *,
        atr_target_config: ATRTargetConfig | None = None,
        sr_zone_config: SRZoneConfig | None = None,
        dead_trade_config: DeadTradeConfig | None = None,
        max_time_config: MaxTimeConfig | None = None,
        momentum_death_config: MomentumDeathConfig | None = None,
    ) -> None:
        self.config = config if config is not None else ExitPriorityConfig.defaults()
        self.atr_target_config = atr_target_config if atr_target_config is not None else ATRTargetConfig.defaults()
        self.sr_zone_config = sr_zone_config if sr_zone_config is not None else SRZoneConfig.defaults()
        self.dead_trade_config = dead_trade_config if dead_trade_config is not None else DeadTradeConfig.defaults()
        self.max_time_config = max_time_config if max_time_config is not None else MaxTimeConfig.defaults()
        self.momentum_death_config = momentum_death_config if momentum_death_config is not None else MomentumDeathConfig.defaults()

    def evaluate(self, position, market_data: dict) -> ExitCheckResult:
        """Evaluate exit conditions for a position in priority order.

        Args:
            position: Object with symbol, account_id, sl_price, direction,
                      entry_price, status fields.
            market_data: Dict with at minimum {"current_price": Decimal}.

        Returns:
            ExitCheckResult with should_exit=True on first trigger,
            or should_exit=False if no exit conditions met.
        """
        if not self.config.enabled:
            return ExitCheckResult(
                symbol=position.symbol, account_id=position.account_id,
                should_exit=False, exit_reason="", exit_priority=0,
                exit_price=None, details="exit_framework_disabled",
                checks_performed=0,
            )

        checkers = _PRIORITY_CHECKERS[:self.config.priority_levels]
        for i, (reason, method_name) in enumerate(checkers, start=1):
            checker = getattr(self, method_name)
            try:
                should_exit, exit_price, details = checker(position, market_data)
            except Exception as exc:
                logger.warning(
                    "Exit check %s failed for %s: %s", reason, position.symbol, exc,
                )
                continue  # Skip failed checks, don't block exits

            if should_exit:
                logger.info(
                    "Exit triggered: symbol=%s account=%s reason=%s priority=%d price=%s",
                    position.symbol, position.account_id, reason, i, exit_price,
                )
                return ExitCheckResult(
                    symbol=position.symbol, account_id=position.account_id,
                    should_exit=True, exit_reason=reason,
                    exit_priority=EXIT_PRIORITY_MAP[reason],
                    exit_price=exit_price, details=details,
                    checks_performed=i,
                )

        return ExitCheckResult(
            symbol=position.symbol, account_id=position.account_id,
            should_exit=False, exit_reason="", exit_priority=0,
            exit_price=None, details="",
            checks_performed=len(checkers),
        )

    def evaluate_account(
        self,
        account_id: str,
        positions: list,
        market_data: dict,
    ) -> list[ExitCheckResult]:
        """Evaluate all positions for a specific account.

        Filters positions by account_id, then evaluates each independently.
        """
        return [
            self.evaluate(pos, market_data)
            for pos in positions
            if pos.account_id == account_id
        ]

    # -------------------------------------------------------------------
    # Priority 1: Stop-Loss (fully implemented)
    # -------------------------------------------------------------------

    def _check_stop_loss(
        self, position, market_data: dict,
    ) -> tuple[bool, Decimal | None, str]:
        """Check if stop-loss has been hit.

        LONG: trigger if current_price <= sl_price
        SHORT: trigger if current_price >= sl_price
        """
        sl_price = position.sl_price
        if sl_price is None:
            return (False, None, "no_sl_set")

        current_price = market_data.get("current_price")
        if current_price is None:
            return (False, None, "no_current_price")

        direction = position.direction

        if direction == "LONG" and current_price <= sl_price:
            return (True, current_price, f"SL hit at {current_price}, SL was {sl_price}")

        if direction == "SHORT" and current_price >= sl_price:
            return (True, current_price, f"SL hit at {current_price}, SL was {sl_price}")

        return (False, None, "")

    # -------------------------------------------------------------------
    # Priority 2: ATR Target Exit (Story 10.4)
    # -------------------------------------------------------------------

    def _check_atr_target(
        self, position, market_data: dict,
    ) -> tuple[bool, Decimal | None, str]:
        """Check if price has reached ATR-based profit target (Story 10.4).

        LONG: trigger if current_price >= entry + ATR * multiplier
        SHORT: trigger if current_price <= entry - ATR * multiplier
        """
        atr_value = market_data.get("atr_value")
        if atr_value is None:
            return (False, None, "no_atr_value")

        current_price = market_data.get("current_price")
        if current_price is None:
            return (False, None, "no_current_price")

        multiplier = self.atr_target_config.get_multiplier(position.timeframe)
        target_distance = Decimal(str(atr_value)) * Decimal(str(multiplier))

        entry = Decimal(str(position.entry_price))
        if position.direction == "LONG":
            target_price = entry + target_distance
            if current_price >= target_price:
                return (
                    True, current_price,
                    f"ATR target hit at {current_price}, target was {target_price} "
                    f"(ATR={atr_value}, mult={multiplier}x)",
                )
        elif position.direction == "SHORT":
            target_price = entry - target_distance
            if current_price <= target_price:
                return (
                    True, current_price,
                    f"ATR target hit at {current_price}, target was {target_price} "
                    f"(ATR={atr_value}, mult={multiplier}x)",
                )

        return (False, None, "")

    # -------------------------------------------------------------------
    # Priority 3: S/R Zone Exit (Story 10.5)
    # -------------------------------------------------------------------

    def _check_sr_zone(
        self, position, market_data: dict,
    ) -> tuple[bool, Decimal | None, str]:
        """Check if price is within tolerance of an S/R zone (Story 10.5).

        Triggers if current_price is within tolerance_pct of any S/R level.
        """
        sr_levels = market_data.get("sr_levels")
        if not sr_levels:
            return (False, None, "no_sr_levels")

        current_price = market_data.get("current_price")
        if current_price is None:
            return (False, None, "no_current_price")

        tolerance_pct = Decimal(str(self.sr_zone_config.tolerance_pct))

        for sr_level in sr_levels:
            sr_level_d = Decimal(str(sr_level))
            if sr_level_d <= 0:
                continue  # Skip invalid levels

            distance_pct = abs(current_price - sr_level_d) / sr_level_d
            if distance_pct <= tolerance_pct:
                return (
                    True,
                    current_price,
                    f"S/R zone hit at {current_price}, level {sr_level_d} "
                    f"(distance {distance_pct:.4%}, tolerance {tolerance_pct:.2%})",
                )

        return (False, None, "")

    # -------------------------------------------------------------------
    # Priority 4: Momentum Death (Story 12.5)
    # -------------------------------------------------------------------

    def _check_momentum_death(
        self, position, market_data: dict,
    ) -> tuple[bool, Decimal | None, str]:
        """Check momentum death exit: RSI extreme + volume delta flip.

        LONG exit: RSI > rsi_long_threshold AND volume_delta < 0
        SHORT exit: RSI < rsi_short_threshold AND volume_delta > 0
        """
        rsi = market_data.get("rsi")
        volume_delta = market_data.get("volume_delta")

        if rsi is None or volume_delta is None:
            return (False, None, "")

        td = getattr(position, "direction", "")
        if isinstance(td, str):
            td = td.upper()

        if td == "LONG":
            if rsi > self.momentum_death_config.rsi_long_threshold and volume_delta < 0:
                details = (
                    f"RSI={rsi:.1f} > {self.momentum_death_config.rsi_long_threshold},"
                    f" volume_delta={volume_delta} < 0"
                )
                return (True, market_data.get("current_price"), details)
        elif td == "SHORT":
            if rsi < self.momentum_death_config.rsi_short_threshold and volume_delta > 0:
                details = (
                    f"RSI={rsi:.1f} < {self.momentum_death_config.rsi_short_threshold},"
                    f" volume_delta={volume_delta} > 0"
                )
                return (True, market_data.get("current_price"), details)

        return (False, None, "")

    # -------------------------------------------------------------------
    # Priority 5: Dead Trade Exit (Story 10.6)
    # -------------------------------------------------------------------

    def _check_dead_trade(
        self, position, market_data: dict,
    ) -> tuple[bool, Decimal | None, str]:
        """Check if position is a dead trade at or past halfway point (Story 10.6).

        Triggers if price has made less than 40% progress toward target when
        elapsed time >= halfway of max_time_minutes.
        """
        current_price = market_data.get("current_price")
        if current_price is None:
            return (False, None, "no_current_price")

        target_price = market_data.get("target_price")
        if target_price is None:
            return (False, None, "no_target_price")

        current_time = market_data.get("current_time")
        if current_time is None:
            return (False, None, "no_current_time")

        entry_time = getattr(position, "entry_time", None)
        if entry_time is None:
            return (False, None, "no_entry_time")

        max_time_minutes = market_data.get("max_time_minutes")
        if max_time_minutes is None:
            return (False, None, "no_max_time_minutes")

        entry_price = Decimal(str(position.entry_price))

        elapsed_minutes = (current_time - entry_time).total_seconds() / 60
        halfway_minutes = max_time_minutes * self.dead_trade_config.halfway_pct

        # Only evaluate at or past the halfway point
        if elapsed_minutes < halfway_minutes:
            return (False, None, "before_halfway")

        target_distance = abs(Decimal(str(target_price)) - entry_price)
        if target_distance == 0:
            return (False, None, "zero_target_distance")

        price_progress = abs(current_price - entry_price)
        progress_ratio = float(price_progress / target_distance)

        if progress_ratio < 0.40:
            return (
                True,
                current_price,
                f"Dead trade: price progress {progress_ratio:.1%} < 40% of target "
                f"at {elapsed_minutes:.1f}min (halfway={halfway_minutes:.1f}min)",
            )

        return (False, None, "")

    # -------------------------------------------------------------------
    # Priority 6: Max Time Exit (Story 10.7)
    # -------------------------------------------------------------------

    def _check_max_time(
        self, position, market_data: dict,
    ) -> tuple[bool, Decimal | None, str]:
        """Check if position has exceeded max time + 2-candle buffer (Story 10.7).

        Triggers if elapsed_minutes >= max_time_minutes + buffer_minutes.
        """
        current_time = market_data.get("current_time")
        if current_time is None:
            return (False, None, "no_current_time")

        entry_time = getattr(position, "entry_time", None)
        if entry_time is None:
            return (False, None, "no_entry_time")

        max_time_minutes = market_data.get("max_time_minutes")
        if max_time_minutes is None:
            return (False, None, "no_max_time_minutes")

        buffer_minutes = self.max_time_config.get_buffer_minutes(position.timeframe)
        if buffer_minutes is None:
            return (False, None, "unknown_timeframe")

        total_allowed = max_time_minutes + buffer_minutes
        elapsed_minutes = (current_time - entry_time).total_seconds() / 60

        if elapsed_minutes >= total_allowed:
            current_price = market_data.get("current_price")
            return (
                True, current_price,
                f"Max time exit: {elapsed_minutes:.1f}min elapsed, "
                f"allowed={total_allowed}min (max={max_time_minutes}min + buffer={buffer_minutes}min)",
            )

        return (False, None, "within_allowed_time")
