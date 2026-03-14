"""FII/DII Confidence Score Adjustment engine.

Story 8.3: FII/DII Confidence Score Adjustment.

Adjusts confidence score based on FII/DII bias alignment with trade direction.
Aligned trades get bonus points, counter-institutional trades get penalized,
CHOPPY bias reduces position size.

Contains:
- FIIDIIAdjustmentConfig: Frozen dataclass for adjustment configuration
- FIIDIIAdjustmentResult: Frozen dataclass for adjustment results
- FIIDIIAdjuster: Engine class that calculates adjustments
"""

import logging
from dataclasses import dataclass

from backend.core.fii_dii_bias import FIIDIIBias

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_BULLISH_STRONG_POINTS = 10
_DEFAULT_BULLISH_POINTS = 7
_DEFAULT_BEARISH_STRONG_POINTS = 10
_DEFAULT_BEARISH_POINTS = 7
_DEFAULT_COUNTER_PENALTY = -5
_DEFAULT_CHOPPY_PENALTY = -3
_DEFAULT_CHOPPY_POSITION_SIZE_MULTIPLIER = 0.80
_DEFAULT_OVERRIDE_ENABLED = False

# DB parameter names → class field names
_FII_ADJ_DB_PARAM_MAP: dict[str, str] = {
    "fii_confidence_bullish_strong": "bullish_strong_points",
    "fii_confidence_bullish": "bullish_points",
    "fii_confidence_bearish_strong": "bearish_strong_points",
    "fii_confidence_bearish": "bearish_points",
    "fii_confidence_counter_penalty": "counter_penalty",
    "fii_confidence_choppy_penalty": "choppy_penalty",
    "fii_choppy_position_size_multiplier": "choppy_position_size_multiplier",
    "fii_confidence_override_enabled": "override_enabled",
}

# Bullish/bearish sets for alignment logic
_BULLISH_BIASES = {FIIDIIBias.BULLISH_STRONG, FIIDIIBias.BULLISH}
_BEARISH_BIASES = {FIIDIIBias.BEARISH_STRONG, FIIDIIBias.BEARISH}
_VALID_DIRECTIONS = {"LONG", "SHORT"}


@dataclass(frozen=True)
class FIIDIIAdjustmentConfig:
    """Immutable configuration for FII/DII confidence adjustment."""

    bullish_strong_points: int = _DEFAULT_BULLISH_STRONG_POINTS
    bullish_points: int = _DEFAULT_BULLISH_POINTS
    bearish_strong_points: int = _DEFAULT_BEARISH_STRONG_POINTS
    bearish_points: int = _DEFAULT_BEARISH_POINTS
    counter_penalty: int = _DEFAULT_COUNTER_PENALTY
    choppy_penalty: int = _DEFAULT_CHOPPY_PENALTY
    choppy_position_size_multiplier: float = _DEFAULT_CHOPPY_POSITION_SIZE_MULTIPLIER
    override_enabled: bool = _DEFAULT_OVERRIDE_ENABLED

    @classmethod
    def defaults(cls) -> "FIIDIIAdjustmentConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "FIIDIIAdjustmentConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'fii_dii' "
                    "AND (parameter_name LIKE 'fii_confidence_%%' "
                    "OR parameter_name = 'fii_choppy_position_size_multiplier')"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load FII/DII adjustment config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        bullish_strong_points = _DEFAULT_BULLISH_STRONG_POINTS
        bullish_points = _DEFAULT_BULLISH_POINTS
        bearish_strong_points = _DEFAULT_BEARISH_STRONG_POINTS
        bearish_points = _DEFAULT_BEARISH_POINTS
        counter_penalty = _DEFAULT_COUNTER_PENALTY
        choppy_penalty = _DEFAULT_CHOPPY_PENALTY
        choppy_position_size_multiplier = _DEFAULT_CHOPPY_POSITION_SIZE_MULTIPLIER
        override_enabled = _DEFAULT_OVERRIDE_ENABLED

        for row in result:
            field = _FII_ADJ_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "bullish_strong_points":
                    bullish_strong_points = int(row.parameter_value)
                elif field == "bullish_points":
                    bullish_points = int(row.parameter_value)
                elif field == "bearish_strong_points":
                    bearish_strong_points = int(row.parameter_value)
                elif field == "bearish_points":
                    bearish_points = int(row.parameter_value)
                elif field == "counter_penalty":
                    counter_penalty = int(row.parameter_value)
                elif field == "choppy_penalty":
                    choppy_penalty = int(row.parameter_value)
                elif field == "choppy_position_size_multiplier":
                    choppy_position_size_multiplier = float(row.parameter_value)
                elif field == "override_enabled":
                    override_enabled = row.parameter_value.lower() in ("true", "1", "yes")
            except (ValueError, TypeError) as exc:
                logger.warning(
                    "Invalid FII/DII adjustment config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        return cls(
            bullish_strong_points=bullish_strong_points,
            bullish_points=bullish_points,
            bearish_strong_points=bearish_strong_points,
            bearish_points=bearish_points,
            counter_penalty=counter_penalty,
            choppy_penalty=choppy_penalty,
            choppy_position_size_multiplier=choppy_position_size_multiplier,
            override_enabled=override_enabled,
        )


@dataclass(frozen=True)
class FIIDIIAdjustmentResult:
    """Immutable result from FII/DII confidence adjustment."""

    adjustment_points: int
    position_size_multiplier: float
    bias_used: FIIDIIBias | None
    trade_direction: str
    override_active: bool
    error_reason: str | None


class FIIDIIAdjuster:
    """Adjusts confidence score based on FII/DII bias alignment.

    Pure engine: receives bias and trade direction, does NOT query DB.
    """

    def __init__(self, config: FIIDIIAdjustmentConfig | None = None) -> None:
        self.config = config if config is not None else FIIDIIAdjustmentConfig.defaults()

    def calculate_adjustment(
        self, bias: FIIDIIBias | None, trade_direction: str,
    ) -> FIIDIIAdjustmentResult:
        """Calculate confidence adjustment based on bias and trade direction.

        Args:
            bias: Current FII/DII combined bias (or None if unavailable).
            trade_direction: "LONG" or "SHORT".

        Returns:
            FIIDIIAdjustmentResult with adjustment points and position multiplier.
        """
        # 0. Validate trade direction
        if trade_direction not in _VALID_DIRECTIONS:
            logger.warning(
                "Invalid trade direction '%s', expected LONG or SHORT", trade_direction,
            )
            return FIIDIIAdjustmentResult(
                adjustment_points=0,
                position_size_multiplier=1.0,
                bias_used=bias,
                trade_direction=trade_direction,
                override_active=False,
                error_reason="INVALID_DIRECTION",
            )

        # 1. Override check
        if self.config.override_enabled:
            logger.info(
                "FII/DII override active — returning 0 adjustment for %s",
                trade_direction,
            )
            return FIIDIIAdjustmentResult(
                adjustment_points=0,
                position_size_multiplier=1.0,
                bias_used=bias,
                trade_direction=trade_direction,
                override_active=True,
                error_reason=None,
            )

        # 2. No bias data
        if bias is None:
            logger.warning("No FII/DII bias data available for adjustment")
            return FIIDIIAdjustmentResult(
                adjustment_points=0,
                position_size_multiplier=1.0,
                bias_used=None,
                trade_direction=trade_direction,
                override_active=False,
                error_reason="NO_BIAS_DATA",
            )

        # 3. NEUTRAL — no adjustment
        if bias == FIIDIIBias.NEUTRAL:
            return FIIDIIAdjustmentResult(
                adjustment_points=0,
                position_size_multiplier=1.0,
                bias_used=bias,
                trade_direction=trade_direction,
                override_active=False,
                error_reason=None,
            )

        # 4. CHOPPY — penalty + reduced position size
        if bias == FIIDIIBias.CHOPPY:
            logger.info(
                "FII/DII adjustment: bias=%s direction=%s points=%d size=%.2f",
                bias.value, trade_direction,
                self.config.choppy_penalty, self.config.choppy_position_size_multiplier,
            )
            return FIIDIIAdjustmentResult(
                adjustment_points=self.config.choppy_penalty,
                position_size_multiplier=self.config.choppy_position_size_multiplier,
                bias_used=bias,
                trade_direction=trade_direction,
                override_active=False,
                error_reason=None,
            )

        # 5. Aligned or counter
        is_long = trade_direction == "LONG"
        is_aligned = (is_long and bias in _BULLISH_BIASES) or (
            not is_long and bias in _BEARISH_BIASES
        )

        if is_aligned:
            points = self._get_aligned_points(bias)
        else:
            points = self.config.counter_penalty

        logger.info(
            "FII/DII adjustment: bias=%s direction=%s points=%d size=%.2f",
            bias.value, trade_direction, points, 1.0,
        )
        return FIIDIIAdjustmentResult(
            adjustment_points=points,
            position_size_multiplier=1.0,
            bias_used=bias,
            trade_direction=trade_direction,
            override_active=False,
            error_reason=None,
        )

    def _get_aligned_points(self, bias: FIIDIIBias) -> int:
        """Get bonus points for an aligned bias."""
        if bias == FIIDIIBias.BULLISH_STRONG:
            return self.config.bullish_strong_points
        elif bias == FIIDIIBias.BULLISH:
            return self.config.bullish_points
        elif bias == FIIDIIBias.BEARISH_STRONG:
            return self.config.bearish_strong_points
        elif bias == FIIDIIBias.BEARISH:
            return self.config.bearish_points
        return 0
