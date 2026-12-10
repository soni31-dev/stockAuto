"""FII/DII Bias Classification engine.

Story 8.2: FII/DII Bias Classification (Consecutive Days Analysis).

Classifies market-wide institutional bias as BULLISH/BEARISH/CHOPPY/NEUTRAL
based on consecutive days of FII/DII net flow. Uses anti-whipsaw persistence
to prevent rapid bias flipping.

Contains:
- FIIDIIBias: Enum with 6 bias levels
- FIIDIIBiasConfig: Frozen dataclass for classifier configuration
- FIIDIIBiasResult: Frozen dataclass for classification results
- FIIDIIBiasClassifier: Engine class with persistence tracking
- format_bias_alert: Formats bias change alert message
- format_insufficient_data_alert: Formats insufficient data warning
"""

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

logger = logging.getLogger(__name__)

# Module-level defaults
_DEFAULT_LOOKBACK_DAYS = 5
_DEFAULT_STRONG_CONSECUTIVE_DAYS = 5
_DEFAULT_STRONG_CUMULATIVE_CR = 5000.0
_DEFAULT_PERSISTENCE_DAYS = 2
_DEFAULT_CHOPPY_DIVERGENCE_PCT = 0.60
_REGULAR_CONSECUTIVE_DAYS = 3
_REGULAR_CUMULATIVE_CR = Decimal("3000")

# DB parameter names → class field names
_BIAS_DB_PARAM_MAP: dict[str, str] = {
    "fii_bias_lookback_days": "lookback_days",
    "fii_bias_strong_consecutive_days": "strong_consecutive_days",
    "fii_bias_strong_cumulative_cr": "strong_cumulative_cr",
    "fii_bias_persistence_days": "persistence_days",
    "fii_bias_choppy_divergence_pct": "choppy_divergence_pct",
}


class FIIDIIBias(str, Enum):
    """FII/DII institutional bias classification levels."""

    BULLISH_STRONG = "BULLISH_STRONG"
    BULLISH = "BULLISH"
    BEARISH_STRONG = "BEARISH_STRONG"
    BEARISH = "BEARISH"
    CHOPPY = "CHOPPY"
    NEUTRAL = "NEUTRAL"


@dataclass(frozen=True)
class FIIDIIBiasConfig:
    """Immutable configuration for FII/DII bias classification."""

    lookback_days: int = _DEFAULT_LOOKBACK_DAYS
    strong_consecutive_days: int = _DEFAULT_STRONG_CONSECUTIVE_DAYS
    strong_cumulative_cr: float = _DEFAULT_STRONG_CUMULATIVE_CR
    persistence_days: int = _DEFAULT_PERSISTENCE_DAYS
    choppy_divergence_pct: float = _DEFAULT_CHOPPY_DIVERGENCE_PCT

    @classmethod
    def defaults(cls) -> "FIIDIIBiasConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "FIIDIIBiasConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'fii_dii' "
                    "AND parameter_name LIKE 'fii_bias_%%'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load FII/DII bias config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        lookback_days = _DEFAULT_LOOKBACK_DAYS
        strong_consecutive_days = _DEFAULT_STRONG_CONSECUTIVE_DAYS
        strong_cumulative_cr = _DEFAULT_STRONG_CUMULATIVE_CR
        persistence_days = _DEFAULT_PERSISTENCE_DAYS
        choppy_divergence_pct = _DEFAULT_CHOPPY_DIVERGENCE_PCT

        for row in result:
            field = _BIAS_DB_PARAM_MAP.get(row.parameter_name)
            try:
                if field == "lookback_days":
                    lookback_days = int(row.parameter_value)
                elif field == "strong_consecutive_days":
                    strong_consecutive_days = int(row.parameter_value)
                elif field == "strong_cumulative_cr":
                    strong_cumulative_cr = float(row.parameter_value)
                elif field == "persistence_days":
                    persistence_days = int(row.parameter_value)
                elif field == "choppy_divergence_pct":
                    choppy_divergence_pct = float(row.parameter_value)
            except (ValueError, TypeError) as exc:
                logger.warning(
                    "Invalid FII/DII bias config value for %s: %s, using default",
                    row.parameter_name, exc,
                )

        return cls(
            lookback_days=lookback_days,
            strong_consecutive_days=strong_consecutive_days,
            strong_cumulative_cr=strong_cumulative_cr,
            persistence_days=persistence_days,
            choppy_divergence_pct=choppy_divergence_pct,
        )


@dataclass(frozen=True)
class FIIDIIBiasResult:
    """Immutable result from FII/DII bias classification."""

    bias_date: date
    fii_bias: FIIDIIBias
    dii_bias: FIIDIIBias
    combined_bias: FIIDIIBias
    fii_consecutive_days: int
    fii_cumulative_net_cr: Decimal
    dii_consecutive_days: int
    dii_cumulative_net_cr: Decimal
    is_confirmed: bool
    effective_bias: FIIDIIBias
    error_reason: str | None


# Bullish bias set for combination logic
_BULLISH_BIASES = {FIIDIIBias.BULLISH_STRONG, FIIDIIBias.BULLISH}
_BEARISH_BIASES = {FIIDIIBias.BEARISH_STRONG, FIIDIIBias.BEARISH}


class FIIDIIBiasClassifier:
    """Classifies market-wide FII/DII bias with anti-whipsaw persistence.

    Pure engine: receives FIIDIIData rows, does NOT query DB.
    Market-wide (one bias per day), not per-symbol.
    """

    def __init__(self, config: FIIDIIBiasConfig | None = None) -> None:
        self.config = config if config is not None else FIIDIIBiasConfig.defaults()
        self._pending_bias: FIIDIIBias | None = None
        self._consecutive_count: int = 0
        self._confirmed_bias: FIIDIIBias = FIIDIIBias.NEUTRAL

    def classify(self, fii_dii_rows: list) -> FIIDIIBiasResult:
        """Classify FII/DII bias from data rows.

        Args:
            fii_dii_rows: List of FIIDIIData rows in chronological order
                          (oldest first). Must have fii_net_cr, dii_net_cr,
                          data_date attributes.

        Returns:
            FIIDIIBiasResult with classification and persistence state.
        """
        if len(fii_dii_rows) < self.config.lookback_days:
            logger.warning(
                "Insufficient FII/DII data: %d/%d days",
                len(fii_dii_rows), self.config.lookback_days,
            )
            bias_date = fii_dii_rows[-1].data_date if fii_dii_rows else date.today()
            return FIIDIIBiasResult(
                bias_date=bias_date,
                fii_bias=FIIDIIBias.NEUTRAL,
                dii_bias=FIIDIIBias.NEUTRAL,
                combined_bias=FIIDIIBias.NEUTRAL,
                fii_consecutive_days=0,
                fii_cumulative_net_cr=Decimal("0"),
                dii_consecutive_days=0,
                dii_cumulative_net_cr=Decimal("0"),
                is_confirmed=False,
                effective_bias=FIIDIIBias.NEUTRAL,
                error_reason="INSUFFICIENT_DATA",
            )

        fii_nets = [row.fii_net_cr for row in fii_dii_rows]
        dii_nets = [row.dii_net_cr for row in fii_dii_rows]

        # Step 1: Count consecutive days
        fii_consec_pos = self._count_consecutive_positive(fii_nets)
        fii_consec_neg = self._count_consecutive_negative(fii_nets)
        dii_consec_pos = self._count_consecutive_positive(dii_nets)
        dii_consec_neg = self._count_consecutive_negative(dii_nets)

        fii_cumulative = sum(fii_nets, Decimal("0"))
        dii_cumulative = sum(dii_nets, Decimal("0"))

        # Reporting: use the dominant consecutive count
        fii_consecutive = max(fii_consec_pos, fii_consec_neg)
        dii_consecutive = max(dii_consec_pos, dii_consec_neg)

        # Step 2: Classify individual flows (pass both directions separately)
        fii_bias = self._classify_single_flow(fii_consec_pos, fii_consec_neg, fii_cumulative)
        dii_bias = self._classify_single_flow(dii_consec_pos, dii_consec_neg, dii_cumulative)

        # Step 3: Detect divergence and combine
        is_divergent = self._detect_divergence(fii_nets, dii_nets)
        combined_bias = self._combine_biases(fii_bias, dii_bias, is_divergent)

        # Step 4: Persistence / anti-whipsaw
        is_confirmed, effective_bias = self._check_persistence(combined_bias)

        return FIIDIIBiasResult(
            bias_date=fii_dii_rows[-1].data_date,
            fii_bias=fii_bias,
            dii_bias=dii_bias,
            combined_bias=combined_bias,
            fii_consecutive_days=fii_consecutive,
            fii_cumulative_net_cr=fii_cumulative,
            dii_consecutive_days=dii_consecutive,
            dii_cumulative_net_cr=dii_cumulative,
            is_confirmed=is_confirmed,
            effective_bias=effective_bias,
            error_reason=None,
        )

    @staticmethod
    def _count_consecutive_positive(nets: list[Decimal]) -> int:
        """Count consecutive positive values from most recent day backward."""
        count = 0
        for val in reversed(nets):
            if val > 0:
                count += 1
            else:
                break
        return count

    @staticmethod
    def _count_consecutive_negative(nets: list[Decimal]) -> int:
        """Count consecutive negative values from most recent day backward."""
        count = 0
        for val in reversed(nets):
            if val < 0:
                count += 1
            else:
                break
        return count

    def _detect_divergence(self, fii_nets: list[Decimal], dii_nets: list[Decimal]) -> bool:
        """Check if FII and DII are moving in opposite directions.

        Returns True if divergent days >= choppy_divergence_pct of total days.
        Divergence = one positive and other negative on same day.
        """
        if not fii_nets:
            return False

        divergent_count = 0
        for fii, dii in zip(fii_nets, dii_nets):
            if (fii > 0 and dii < 0) or (fii < 0 and dii > 0):
                divergent_count += 1

        return divergent_count / len(fii_nets) >= self.config.choppy_divergence_pct

    def _classify_single_flow(
        self, consec_pos: int, consec_neg: int, cumulative: Decimal,
    ) -> FIIDIIBias:
        """Classify a single flow (FII or DII) based on consecutive days and cumulative value.

        Args:
            consec_pos: Consecutive positive days from most recent backward.
            consec_neg: Consecutive negative days from most recent backward.
            cumulative: Total net value over the lookback window.
        """
        strong_consec = self.config.strong_consecutive_days
        strong_cum = Decimal(str(self.config.strong_cumulative_cr))

        # BULLISH_STRONG: positive streak >= strong_days AND cumulative > strong_threshold
        if consec_pos >= strong_consec and cumulative > strong_cum:
            return FIIDIIBias.BULLISH_STRONG

        # BEARISH_STRONG: negative streak >= strong_days AND cumulative < -strong_threshold
        if consec_neg >= strong_consec and cumulative < -strong_cum:
            return FIIDIIBias.BEARISH_STRONG

        # BULLISH: positive streak >= 3 OR cumulative > 3000
        if consec_pos >= _REGULAR_CONSECUTIVE_DAYS:
            return FIIDIIBias.BULLISH
        if cumulative > _REGULAR_CUMULATIVE_CR:
            return FIIDIIBias.BULLISH

        # BEARISH: negative streak >= 3 OR cumulative < -3000
        if consec_neg >= _REGULAR_CONSECUTIVE_DAYS:
            return FIIDIIBias.BEARISH
        if cumulative < -_REGULAR_CUMULATIVE_CR:
            return FIIDIIBias.BEARISH

        return FIIDIIBias.NEUTRAL

    def _combine_biases(
        self, fii_bias: FIIDIIBias, dii_bias: FIIDIIBias, is_divergent: bool
    ) -> FIIDIIBias:
        """Combine FII and DII biases into a single market bias.

        Rules:
        - Both bullish → take weaker (BULLISH)
        - Both bearish → take weaker (BEARISH)
        - One bullish + one bearish (or divergent) → CHOPPY
        - One directed + other NEUTRAL → take directed
        - Both NEUTRAL → NEUTRAL
        """
        # One bullish + one bearish → CHOPPY regardless of divergence flag
        fii_bull = fii_bias in _BULLISH_BIASES
        fii_bear = fii_bias in _BEARISH_BIASES
        dii_bull = dii_bias in _BULLISH_BIASES
        dii_bear = dii_bias in _BEARISH_BIASES

        if (fii_bull and dii_bear) or (fii_bear and dii_bull):
            return FIIDIIBias.CHOPPY

        if is_divergent:
            return FIIDIIBias.CHOPPY

        # Both bullish → take weaker
        if fii_bull and dii_bull:
            if fii_bias == FIIDIIBias.BULLISH_STRONG and dii_bias == FIIDIIBias.BULLISH_STRONG:
                return FIIDIIBias.BULLISH_STRONG
            return FIIDIIBias.BULLISH

        # Both bearish → take weaker
        if fii_bear and dii_bear:
            if fii_bias == FIIDIIBias.BEARISH_STRONG and dii_bias == FIIDIIBias.BEARISH_STRONG:
                return FIIDIIBias.BEARISH_STRONG
            return FIIDIIBias.BEARISH

        # One directed + one NEUTRAL → take directed
        if fii_bias != FIIDIIBias.NEUTRAL:
            return fii_bias
        if dii_bias != FIIDIIBias.NEUTRAL:
            return dii_bias

        return FIIDIIBias.NEUTRAL

    def _check_persistence(self, combined_bias: FIIDIIBias) -> tuple[bool, FIIDIIBias]:
        """Check if bias has persisted long enough to be confirmed.

        Returns (is_confirmed, effective_bias).
        Unconfirmed bias → effective = NEUTRAL.
        """
        if self._pending_bias == combined_bias:
            self._consecutive_count += 1
        else:
            self._pending_bias = combined_bias
            self._consecutive_count = 1

        is_confirmed = self._consecutive_count >= self.config.persistence_days
        if is_confirmed:
            self._confirmed_bias = combined_bias

        effective_bias = self._confirmed_bias if is_confirmed else FIIDIIBias.NEUTRAL
        return is_confirmed, effective_bias

    def get_current_bias(self) -> FIIDIIBias:
        """Return last confirmed effective bias (defaults to NEUTRAL)."""
        return self._confirmed_bias

    def reset(self) -> None:
        """Clear all persistence state."""
        self._pending_bias = None
        self._consecutive_count = 0
        self._confirmed_bias = FIIDIIBias.NEUTRAL


def resolve_effective_bias(
    rows: list, config: FIIDIIBiasConfig | None = None,
) -> FIIDIIBiasResult | None:
    """Today's effective bias from FII/DII history, with persistence applied.

    The classifier's anti-whipsaw rule counts how many *consecutive
    classifications* agreed, which a long-lived classifier accumulates one
    day at a time. A caller that builds a fresh classifier per scan would
    never reach ``persistence_days`` and always get NEUTRAL, so replay the
    last few days in order: one lookback window ending on each day.

    Args:
        rows: FIIDIIData-like rows (fii_net_cr, dii_net_cr, data_date),
              chronological (oldest first), trading days only.

    Returns:
        The result for the latest day, or None if there is too little data.
    """
    cfg = config if config is not None else FIIDIIBiasConfig.defaults()
    lookback = cfg.lookback_days
    if len(rows) < lookback:
        return None
    classifier = FIIDIIBiasClassifier(cfg)
    first_end = max(lookback, len(rows) - (cfg.persistence_days + 2))
    result = None
    for end in range(first_end, len(rows) + 1):
        result = classifier.classify(rows[end - lookback:end])
    return result


def format_bias_alert(old_bias: FIIDIIBias, result: FIIDIIBiasResult) -> str:
    """Format a notification message for a confirmed bias change.

    Shows old→new bias transition with FII/DII details.
    """
    date_str = result.bias_date.strftime("%d-%b-%Y")
    return (
        f"\U0001f4ca FII/DII Bias Change \u2014 {date_str}\n"
        f"\n"
        f"{old_bias.value} \u2192 {result.combined_bias.value}\n"
        f"\n"
        f"FII: {result.fii_consecutive_days} consecutive days, "
        f"net {result.fii_cumulative_net_cr:+} Cr\n"
        f"DII: {result.dii_consecutive_days} consecutive days, "
        f"net {result.dii_cumulative_net_cr:+} Cr"
    )


def format_insufficient_data_alert(available: int, required: int) -> str:
    """Format a warning alert for insufficient FII/DII data."""
    return (
        f"\u26a0\ufe0f FII/DII bias: insufficient data "
        f"({available}/{required} days). Using NEUTRAL."
    )
