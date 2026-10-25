"""6-Dimension Integration Engine — Story 13.1.

Integrates all 6 confidence dimensions into a single 100-point score:
Order Flow (30%), EMA (20%), RSI (15%), MACD (15%), S/R+VWAP (10%), FII/DII (10%).

This is the SOLE trade gating engine. The old confidence_engine.py delegates here.

Contains:
- DimensionWeightConfig: Frozen dataclass for weight configuration
- DimensionIntegrationResult: Frozen dataclass for integration output
- DimensionIntegrationEngine: Pure engine combining dimension scores
- ConfidenceLevel: Trade gating classification
"""

import logging
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level defaults
# ---------------------------------------------------------------------------

_DEFAULT_ORDER_FLOW_WEIGHT = 0.30
_DEFAULT_EMA_WEIGHT = 0.20
_DEFAULT_RSI_WEIGHT = 0.15
_DEFAULT_MACD_WEIGHT = 0.15
_DEFAULT_SR_VWAP_WEIGHT = 0.10
_DEFAULT_FII_DII_WEIGHT = 0.10

_DB_PARAM_MAP: dict[str, str] = {
    "dimension_weight_order_flow": "order_flow_weight",
    "dimension_weight_ema": "ema_weight",
    "dimension_weight_rsi": "rsi_weight",
    "dimension_weight_macd": "macd_weight",
    "dimension_weight_sr_vwap": "sr_vwap_weight",
    "dimension_weight_fii_dii": "fii_dii_weight",
}

_TYPE_MAP: dict[str, type] = {
    "order_flow_weight": float,
    "ema_weight": float,
    "rsi_weight": float,
    "macd_weight": float,
    "sr_vwap_weight": float,
    "fii_dii_weight": float,
}

# Normalizer definitions: max raw score for each dimension
_NORMALIZERS: dict[str, dict] = {
    "order_flow": {"max": 30},
    "ema": {"max": 25},
    "rsi": {"max": 20},
    "macd": {"max": 20},
    "sr_vwap": {"max": 15},
    "fii_dii": {"min": -5, "max": 10},
}

# Dimension names in canonical order
_DIMENSION_NAMES = ("order_flow", "ema", "rsi", "macd", "sr_vwap", "fii_dii")

# Trade gating thresholds (spec: >=70 HIGH, 60-69 MODERATE, <60 NO_TRADE)
CONFIDENCE_HIGH_THRESHOLD = 70
CONFIDENCE_MODERATE_THRESHOLD = 60


class ConfidenceLevel(str, Enum):
    """Trade gating classification from 6-dimension score."""
    HIGH = "HIGH"            # score >= 70 — full trade
    MODERATE = "MODERATE"    # score 60-69 — trade if structure supports
    NO_TRADE = "NO_TRADE"   # score < 60 — blocked


# ---------------------------------------------------------------------------
# DimensionWeightConfig
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DimensionWeightConfig:
    """Immutable configuration for dimension weights."""

    order_flow_weight: float = _DEFAULT_ORDER_FLOW_WEIGHT
    ema_weight: float = _DEFAULT_EMA_WEIGHT
    rsi_weight: float = _DEFAULT_RSI_WEIGHT
    macd_weight: float = _DEFAULT_MACD_WEIGHT
    sr_vwap_weight: float = _DEFAULT_SR_VWAP_WEIGHT
    fii_dii_weight: float = _DEFAULT_FII_DII_WEIGHT

    def __post_init__(self) -> None:
        total = (
            self.order_flow_weight + self.ema_weight + self.rsi_weight
            + self.macd_weight + self.sr_vwap_weight + self.fii_dii_weight
        )
        if abs(total - 1.0) > 1e-9 and total > 0:
            factor = 1.0 / total
            object.__setattr__(self, "order_flow_weight", self.order_flow_weight * factor)
            object.__setattr__(self, "ema_weight", self.ema_weight * factor)
            object.__setattr__(self, "rsi_weight", self.rsi_weight * factor)
            object.__setattr__(self, "macd_weight", self.macd_weight * factor)
            object.__setattr__(self, "sr_vwap_weight", self.sr_vwap_weight * factor)
            object.__setattr__(self, "fii_dii_weight", self.fii_dii_weight * factor)

    @classmethod
    def defaults(cls) -> "DimensionWeightConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "DimensionWeightConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'dimension_weights'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load dimension weight config, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    target_type = _TYPE_MAP[field_name]
                    kwargs[field_name] = target_type(raw)
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)

    def get_weight(self, dimension: str) -> float:
        """Return weight for a dimension name."""
        return getattr(self, f"{dimension}_weight", 0.0)


# ---------------------------------------------------------------------------
# DimensionIntegrationResult
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DimensionIntegrationResult:
    """Immutable result from 6-dimension integration."""

    symbol: str
    timeframe: str
    final_score: int
    dimension_breakdown: dict[str, float]
    dimension_weights: dict[str, float]
    dimensions_available: int
    dimensions_missing: tuple[str, ...]
    raw_scores: dict[str, object]
    confidence_level: str = ConfidenceLevel.NO_TRADE
    trade_allowed: bool = False

    def to_json(self) -> dict:
        """Return dict suitable for JSONB storage."""
        return {
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "final_score": self.final_score,
            "dimension_breakdown": dict(self.dimension_breakdown),
            "dimension_weights": dict(self.dimension_weights),
            "dimensions_available": self.dimensions_available,
            "dimensions_missing": list(self.dimensions_missing),
            "raw_scores": dict(self.raw_scores),
        }


# ---------------------------------------------------------------------------
# DimensionIntegrationEngine
# ---------------------------------------------------------------------------


class DimensionIntegrationEngine:
    """Integrates 6 confidence dimensions into a single 100-point score.

    Pure engine: receives dimension scores via parameters. Does NOT query
    the database or access external services.
    """

    def __init__(self, config: DimensionWeightConfig | None = None) -> None:
        self.config = config if config is not None else DimensionWeightConfig.defaults()

    @staticmethod
    def _normalize(dimension: str, raw_score: float) -> float:
        """Normalize a raw dimension score to 0–100 scale."""
        norm = _NORMALIZERS[dimension]
        if "min" in norm:
            # Signed range (FII/DII): linear map from [min, max] to [0, 100]
            lo = norm["min"]
            hi = norm["max"]
            normalized = ((raw_score - lo) / (hi - lo)) * 100
        else:
            mx = norm["max"]
            if mx <= 0:
                normalized = 0.0
            else:
                normalized = (raw_score / mx) * 100
        return max(0.0, min(100.0, normalized))

    def integrate(
        self,
        symbol: str,
        timeframe: str,
        *,
        order_flow: float | int | None = None,
        ema: float | int | None = None,
        rsi: float | int | None = None,
        macd: float | int | None = None,
        sr_vwap: float | int | None = None,
        fii_dii: float | int | None = None,
    ) -> DimensionIntegrationResult:
        """Integrate dimension scores with weighted formula.

        Args:
            symbol: Stock symbol.
            timeframe: Timeframe string (e.g. "5M").
            order_flow: OBI Gradient total_score (max 30), or None if unavailable.
            ema: EMA Gradient total_score (max 25), or None.
            rsi: RSI score (max 20), or None.
            macd: MACD score (max 20), or None.
            sr_vwap: S/R+VWAP total_score (max 20), or None.
            fii_dii: FII/DII adjustment_points (range -5 to +10), or None.

        Returns:
            DimensionIntegrationResult with final weighted score.
        """
        scores = {
            "order_flow": order_flow,
            "ema": ema,
            "rsi": rsi,
            "macd": macd,
            "sr_vwap": sr_vwap,
            "fii_dii": fii_dii,
        }

        available: dict[str, float] = {}
        missing: list[str] = []
        raw: dict[str, object] = {}
        breakdown: dict[str, float] = {}

        for dim in _DIMENSION_NAMES:
            val = scores[dim]
            if val is None:
                missing.append(dim)
            else:
                normalized = self._normalize(dim, float(val))
                available[dim] = normalized
                breakdown[dim] = round(normalized, 2)
                raw[dim] = val

        if not available:
            return DimensionIntegrationResult(
                symbol=symbol, timeframe=timeframe,
                final_score=0,
                dimension_breakdown={},
                dimension_weights={},
                dimensions_available=0,
                dimensions_missing=tuple(_DIMENSION_NAMES),
                raw_scores={},
                confidence_level=ConfidenceLevel.NO_TRADE,
                trade_allowed=False,
            )

        # Redistribute weights among available dimensions
        weight_sum = sum(self.config.get_weight(dim) for dim in available)
        if weight_sum <= 0:
            weight_sum = 1.0  # safety

        actual_weights: dict[str, float] = {}
        weighted_sum = 0.0
        for dim, norm_score in available.items():
            base_weight = self.config.get_weight(dim)
            redistributed = base_weight / weight_sum
            actual_weights[dim] = round(redistributed, 6)
            weighted_sum += norm_score * redistributed

        final = min(100, round(weighted_sum))

        # Trade gating per spec: >=70 HIGH, 60-69 MODERATE, <60 NO_TRADE
        level = self.classify_confidence(final)

        return DimensionIntegrationResult(
            symbol=symbol, timeframe=timeframe,
            final_score=final,
            dimension_breakdown=breakdown,
            dimension_weights=actual_weights,
            dimensions_available=len(available),
            dimensions_missing=tuple(missing),
            raw_scores=raw,
            confidence_level=level,
            trade_allowed=(level != ConfidenceLevel.NO_TRADE),
        )

    @staticmethod
    def classify_confidence(score: int) -> ConfidenceLevel:
        """Classify a confidence score into a gating level.

        Per spec: >=70 HIGH, 60-69 MODERATE, <60 NO_TRADE.
        """
        if score >= CONFIDENCE_HIGH_THRESHOLD:
            return ConfidenceLevel.HIGH
        elif score >= CONFIDENCE_MODERATE_THRESHOLD:
            return ConfidenceLevel.MODERATE
        else:
            return ConfidenceLevel.NO_TRADE

    def integrate_from_results(
        self,
        symbol: str,
        timeframe: str,
        *,
        obi_gradient_result: object | None = None,
        ema_gradient_result: object | None = None,
        rsi_score: float | int | None = None,
        macd_score: float | int | None = None,
        vwap_pullback_result: object | None = None,
        fii_dii_result: object | None = None,
    ) -> DimensionIntegrationResult:
        """Convenience method accepting typed result objects.

        Extracts raw scores from result objects and delegates to integrate().
        """
        order_flow = None
        if obi_gradient_result is not None:
            order_flow = getattr(obi_gradient_result, "total_score", None)

        ema = None
        if ema_gradient_result is not None:
            ema = getattr(ema_gradient_result, "total_score", None)

        sr_vwap = None
        if vwap_pullback_result is not None:
            sr_vwap = getattr(vwap_pullback_result, "total_score", None)

        fii_dii = None
        if fii_dii_result is not None:
            fii_dii = getattr(fii_dii_result, "adjustment_points", None)

        return self.integrate(
            symbol=symbol, timeframe=timeframe,
            order_flow=order_flow,
            ema=ema,
            rsi=rsi_score,
            macd=macd_score,
            sr_vwap=sr_vwap,
            fii_dii=fii_dii,
        )
