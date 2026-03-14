"""Tests for EMA Gradient Scoring (Story 9.1).

Covers: config defaults/DB loading, alignment detection, slope scoring,
combined scoring, null handling, trade direction, frozen immutability.
"""

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.core.indicators.ema_engine import EMAResult
from backend.core.indicators.ema_gradient import (
    EMAGradientConfig,
    EMAGradientResult,
    EMAGradientScorer,
    _DEFAULT_ALIGNMENT_POINTS,
    _DEFAULT_MODERATE_SLOPE_POINTS,
    _DEFAULT_MODERATE_THRESHOLD_PCT,
    _DEFAULT_SLOPE_LOOKBACK,
    _DEFAULT_STEEP_SLOPE_POINTS,
    _DEFAULT_STEEP_THRESHOLD_PCT,
)
from backend.core.pattern_detector import CandleData


def _make_candle(
    close: float,
    volume: int = 1000,
    symbol: str = "TEST",
    timeframe: str = "5m",
    ts: datetime | None = None,
) -> CandleData:
    """Create a CandleData for testing. Uses close for open/high/low."""
    return CandleData(
        open=Decimal(str(close)),
        high=Decimal(str(close + 0.5)),
        low=Decimal(str(close - 0.5)),
        close=Decimal(str(close)),
        volume=volume,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=ts or datetime(2026, 3, 12, 10, 0),
    )


def _make_ema_result(
    fast_ema: float | None,
    slow_ema: float | None,
    fast_period: int = 20,
    slow_period: int = 50,
    symbol: str = "TEST",
    timeframe: str = "5m",
) -> EMAResult:
    """Create an EMAResult for testing."""
    return EMAResult(
        symbol=symbol,
        timeframe=timeframe,
        fast_ema=fast_ema,
        slow_ema=slow_ema,
        fast_period=fast_period,
        slow_period=slow_period,
        price_above_fast=fast_ema is not None,
        price_above_slow=slow_ema is not None,
    )


# ---------------------------------------------------------------------------
# Task 1: EMAGradientConfig tests
# ---------------------------------------------------------------------------
class TestEMAGradientConfig:
    """Config: defaults, from_database, partial DB, DB error, frozen."""

    def test_defaults(self):
        config = EMAGradientConfig.defaults()
        assert config.alignment_points == 15
        assert config.steep_slope_points == 10
        assert config.moderate_slope_points == 5
        assert config.steep_threshold_pct == 0.5
        assert config.moderate_threshold_pct == 0.2
        assert config.slope_lookback == 3

    def test_custom_values(self):
        config = EMAGradientConfig(alignment_points=20, steep_slope_points=8)
        assert config.alignment_points == 20
        assert config.steep_slope_points == 8

    def test_frozen_immutability(self):
        config = EMAGradientConfig.defaults()
        with pytest.raises(FrozenInstanceError):
            config.alignment_points = 99

    def test_from_database_full(self):
        mock_rows = [
            MagicMock(parameter_name="ema_gradient_alignment_points", parameter_value="12", data_type="int"),
            MagicMock(parameter_name="ema_gradient_steep_slope_points", parameter_value="8", data_type="int"),
            MagicMock(parameter_name="ema_gradient_moderate_slope_points", parameter_value="4", data_type="int"),
            MagicMock(parameter_name="ema_gradient_steep_threshold_pct", parameter_value="0.60", data_type="float"),
            MagicMock(parameter_name="ema_gradient_moderate_threshold_pct", parameter_value="0.25", data_type="float"),
            MagicMock(parameter_name="ema_gradient_slope_lookback", parameter_value="5", data_type="int"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = mock_rows
        config = EMAGradientConfig.from_database(session)
        assert config.alignment_points == 12
        assert config.steep_slope_points == 8
        assert config.moderate_slope_points == 4
        assert config.steep_threshold_pct == 0.60
        assert config.moderate_threshold_pct == 0.25
        assert config.slope_lookback == 5

    def test_from_database_partial(self):
        mock_rows = [
            MagicMock(parameter_name="ema_gradient_alignment_points", parameter_value="20", data_type="int"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = mock_rows
        config = EMAGradientConfig.from_database(session)
        assert config.alignment_points == 20
        assert config.steep_slope_points == _DEFAULT_STEEP_SLOPE_POINTS  # default

    def test_from_database_empty_result(self):
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        config = EMAGradientConfig.from_database(session)
        assert config.alignment_points == _DEFAULT_ALIGNMENT_POINTS

    def test_from_database_error_fallback(self):
        session = MagicMock()
        session.execute.side_effect = Exception("DB down")
        config = EMAGradientConfig.from_database(session)
        assert config.alignment_points == _DEFAULT_ALIGNMENT_POINTS

    def test_from_database_invalid_value(self):
        mock_rows = [
            MagicMock(parameter_name="ema_gradient_alignment_points", parameter_value="not_a_number", data_type="int"),
        ]
        session = MagicMock()
        session.execute.return_value.fetchall.return_value = mock_rows
        config = EMAGradientConfig.from_database(session)
        assert config.alignment_points == _DEFAULT_ALIGNMENT_POINTS  # falls back to default


# ---------------------------------------------------------------------------
# Task 2: EMAGradientResult tests
# ---------------------------------------------------------------------------
class TestEMAGradientResult:
    """Result: creation and frozen immutability."""

    def test_creation(self):
        result = EMAGradientResult(
            symbol="RELIANCE",
            timeframe="5m",
            alignment_score=15,
            slope_score=10,
            total_score=25,
            is_aligned=True,
            slope_pct=0.75,
            trade_direction="LONG",
        )
        assert result.total_score == 25
        assert result.trade_direction == "LONG"

    def test_frozen_immutability(self):
        result = EMAGradientResult(
            symbol="TEST", timeframe="5m",
            alignment_score=0, slope_score=0, total_score=0,
            is_aligned=False, slope_pct=0.0, trade_direction="NONE",
        )
        with pytest.raises(FrozenInstanceError):
            result.total_score = 99


# ---------------------------------------------------------------------------
# Task 3: Alignment tests
# ---------------------------------------------------------------------------
class TestAlignment:
    """Alignment: bullish, bearish, no alignment, equal EMAs."""

    def _make_scorer(self, **kwargs) -> EMAGradientScorer:
        config = EMAGradientConfig(**kwargs) if kwargs else EMAGradientConfig.defaults()
        return EMAGradientScorer(config)

    def _make_candles(self, prices: list[float]) -> list[CandleData]:
        """Create candles with sequential timestamps."""
        candles = []
        for i, price in enumerate(prices):
            candles.append(_make_candle(
                close=price,
                ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i),
            ))
        return candles

    def test_bullish_alignment_fast_above_slow(self):
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=105.0, slow_ema=100.0)
        # Need enough candles for EMA calculation
        candles = self._make_candles([100 + i * 0.1 for i in range(60)])
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is True
        assert result.alignment_score == 15
        assert result.trade_direction == "LONG"

    def test_bearish_alignment_fast_below_slow(self):
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=95.0, slow_ema=100.0)
        candles = self._make_candles([100 - i * 0.1 for i in range(60)])
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is True
        assert result.alignment_score == 15
        assert result.trade_direction == "SHORT"

    def test_no_alignment_equal_emas(self):
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=100.0, slow_ema=100.0)
        candles = self._make_candles([100.0] * 60)
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is False
        assert result.alignment_score == 0
        assert result.slope_score == 0
        assert result.total_score == 0
        assert result.trade_direction == "NONE"

    def test_no_alignment_none_fast_ema(self):
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=None, slow_ema=100.0)
        candles = self._make_candles([100.0] * 5)
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is False
        assert result.total_score == 0
        assert result.trade_direction == "NONE"

    def test_no_alignment_none_slow_ema(self):
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=100.0, slow_ema=None)
        candles = self._make_candles([100.0] * 5)
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is False
        assert result.total_score == 0
        assert result.trade_direction == "NONE"

    def test_no_alignment_both_none(self):
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=None, slow_ema=None)
        candles = self._make_candles([100.0] * 5)
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is False
        assert result.total_score == 0
        assert result.slope_pct == 0.0
        assert result.trade_direction == "NONE"


# ---------------------------------------------------------------------------
# Task 3+4: Slope tests
# ---------------------------------------------------------------------------
class TestSlope:
    """Slope: steep, moderate, flat for aligned EMAs."""

    def _make_scorer(self) -> EMAGradientScorer:
        return EMAGradientScorer(EMAGradientConfig.defaults())

    def _make_steep_candles(self, direction: str = "up") -> list[CandleData]:
        """Create candles with steep EMA slope (>0.5% per candle)."""
        candles = []
        base = 100.0
        for i in range(60):
            if direction == "up":
                price = base + i * 1.0  # Strong uptrend
            else:
                price = base + 60 - i * 1.0  # Strong downtrend
            candles.append(_make_candle(
                close=price,
                ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i),
            ))
        return candles

    def _make_moderate_candles(self) -> list[CandleData]:
        """Create candles with moderate EMA slope (0.2-0.5% per candle)."""
        candles = []
        base = 100.0
        for i in range(60):
            price = base + i * 0.15  # Moderate uptrend
            candles.append(_make_candle(
                close=price,
                ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i),
            ))
        return candles

    def _make_flat_candles(self) -> list[CandleData]:
        """Create candles with flat EMA slope (<0.2% per candle)."""
        candles = []
        base = 100.0
        for i in range(60):
            price = base + i * 0.01  # Very slight movement
            candles.append(_make_candle(
                close=price,
                ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i),
            ))
        return candles

    def test_steep_slope_awards_10_pts(self):
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=150.0, slow_ema=100.0)
        candles = self._make_steep_candles("up")
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is True
        assert result.slope_score == 10
        assert result.total_score == 25  # 15 alignment + 10 slope

    def test_moderate_slope_awards_5_pts(self):
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=115.0, slow_ema=100.0)
        candles = self._make_moderate_candles()
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is True
        assert result.slope_score == 5
        assert result.total_score == 20  # 15 alignment + 5 moderate slope

    def test_flat_slope_awards_0_pts(self):
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=100.5, slow_ema=100.0)
        candles = self._make_flat_candles()
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is True
        assert result.slope_score == 0
        assert result.total_score == 15  # alignment only

    def test_not_aligned_no_slope_regardless(self):
        """Not aligned → slope_score = 0 even if slope is steep."""
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=100.0, slow_ema=100.0)
        candles = self._make_steep_candles("up")
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is False
        assert result.slope_score == 0
        assert result.total_score == 0

    def test_bearish_steep_slope(self):
        """Bearish alignment with steep downward slope → 25 pts."""
        scorer = self._make_scorer()
        ema_result = _make_ema_result(fast_ema=95.0, slow_ema=100.0)
        candles = self._make_steep_candles("down")
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is True
        assert result.trade_direction == "SHORT"
        assert result.slope_score == 10
        assert result.total_score == 25


# ---------------------------------------------------------------------------
# Boundary value tests
# ---------------------------------------------------------------------------
class TestSlopeBoundaries:
    """Boundary: exact threshold values for slope classification."""

    def test_exactly_moderate_threshold_is_moderate(self):
        """Slope of exactly 0.2% → moderate (5 pts), not flat."""
        config = EMAGradientConfig(
            steep_threshold_pct=0.5,
            moderate_threshold_pct=0.2,
        )
        scorer = EMAGradientScorer(config)
        # Mock slope by using known EMA calculation
        # EMA with period=1 mirrors the close prices exactly
        ema_result = _make_ema_result(fast_ema=105.0, slow_ema=100.0, fast_period=1)
        # With period=1 and lookback=3: slope = (close[-1] - close[-3]) / close[-3] * 100
        # Need slope of exactly 0.2%: close[-1] = close[-3] * 1.002
        base = 100.0
        prices = [base, base * 1.001, base * 1.002]
        candles = [_make_candle(p, ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i))
                   for i, p in enumerate(prices)]
        result = scorer.score(ema_result, candles)
        assert result.slope_score == 5  # >= 0.2 → moderate

    def test_just_below_moderate_threshold_is_flat(self):
        """Slope of 0.19% → flat (0 pts)."""
        config = EMAGradientConfig(
            steep_threshold_pct=0.5,
            moderate_threshold_pct=0.2,
        )
        scorer = EMAGradientScorer(config)
        ema_result = _make_ema_result(fast_ema=105.0, slow_ema=100.0, fast_period=1)
        base = 100.0
        prices = [base, base * 1.00095, base * 1.0019]
        candles = [_make_candle(p, ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i))
                   for i, p in enumerate(prices)]
        result = scorer.score(ema_result, candles)
        assert result.slope_score == 0  # < 0.2 → flat


# ---------------------------------------------------------------------------
# Task 7: Combined scoring tests
# ---------------------------------------------------------------------------
class TestCombinedScoring:
    """Combined: alignment + slope combinations, custom config."""

    def test_aligned_steep_25_pts(self):
        scorer = EMAGradientScorer(EMAGradientConfig.defaults())
        ema_result = _make_ema_result(fast_ema=150.0, slow_ema=100.0)
        candles = [_make_candle(100 + i * 1.0, ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i)) for i in range(60)]
        result = scorer.score(ema_result, candles)
        assert result.alignment_score == 15
        assert result.slope_score == 10
        assert result.total_score == 25

    def test_aligned_flat_15_pts(self):
        scorer = EMAGradientScorer(EMAGradientConfig.defaults())
        ema_result = _make_ema_result(fast_ema=100.5, slow_ema=100.0)
        candles = [_make_candle(100.0 + i * 0.01, ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i)) for i in range(60)]
        result = scorer.score(ema_result, candles)
        assert result.alignment_score == 15
        assert result.slope_score == 0
        assert result.total_score == 15

    def test_not_aligned_0_pts(self):
        scorer = EMAGradientScorer(EMAGradientConfig.defaults())
        ema_result = _make_ema_result(fast_ema=None, slow_ema=None)
        candles = [_make_candle(100.0, ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i)) for i in range(60)]
        result = scorer.score(ema_result, candles)
        assert result.total_score == 0

    def test_custom_config_points(self):
        config = EMAGradientConfig(
            alignment_points=20,
            steep_slope_points=15,
            moderate_slope_points=8,
            steep_threshold_pct=0.3,
            moderate_threshold_pct=0.1,
            slope_lookback=3,
        )
        scorer = EMAGradientScorer(config)
        ema_result = _make_ema_result(fast_ema=150.0, slow_ema=100.0)
        candles = [_make_candle(100 + i * 1.0, ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i)) for i in range(60)]
        result = scorer.score(ema_result, candles)
        assert result.alignment_score == 20
        assert result.slope_score == 15  # steep with lower threshold
        assert result.total_score == 35

    def test_empty_candles(self):
        scorer = EMAGradientScorer(EMAGradientConfig.defaults())
        ema_result = _make_ema_result(fast_ema=105.0, slow_ema=100.0)
        result = scorer.score(ema_result, [])
        assert result.is_aligned is True
        assert result.alignment_score == 15
        assert result.slope_score == 0  # Can't calculate slope without candles
        assert result.slope_pct == 0.0

    def test_insufficient_candles_for_slope(self):
        """Fewer candles than EMA period → slope = 0, but alignment still scored."""
        scorer = EMAGradientScorer(EMAGradientConfig.defaults())
        ema_result = _make_ema_result(fast_ema=105.0, slow_ema=100.0, fast_period=20)
        candles = [_make_candle(100.0 + i, ts=datetime(2026, 3, 12, 9, 15) + timedelta(minutes=i)) for i in range(5)]
        result = scorer.score(ema_result, candles)
        assert result.is_aligned is True
        assert result.alignment_score == 15
        assert result.slope_score == 0  # Not enough candles
        assert result.slope_pct == 0.0


# ---------------------------------------------------------------------------
# Task 7: Trade direction tests
# ---------------------------------------------------------------------------
class TestTradeDirection:
    """Trade direction: LONG, SHORT, NONE."""

    def test_long_direction(self):
        scorer = EMAGradientScorer(EMAGradientConfig.defaults())
        ema_result = _make_ema_result(fast_ema=105.0, slow_ema=100.0)
        candles = [_make_candle(100.0, ts=datetime(2026, 3, 12, 9, 15))]
        result = scorer.score(ema_result, candles)
        assert result.trade_direction == "LONG"

    def test_short_direction(self):
        scorer = EMAGradientScorer(EMAGradientConfig.defaults())
        ema_result = _make_ema_result(fast_ema=95.0, slow_ema=100.0)
        candles = [_make_candle(100.0, ts=datetime(2026, 3, 12, 9, 15))]
        result = scorer.score(ema_result, candles)
        assert result.trade_direction == "SHORT"

    def test_none_direction_equal(self):
        scorer = EMAGradientScorer(EMAGradientConfig.defaults())
        ema_result = _make_ema_result(fast_ema=100.0, slow_ema=100.0)
        candles = [_make_candle(100.0, ts=datetime(2026, 3, 12, 9, 15))]
        result = scorer.score(ema_result, candles)
        assert result.trade_direction == "NONE"

    def test_none_direction_null_emas(self):
        scorer = EMAGradientScorer(EMAGradientConfig.defaults())
        ema_result = _make_ema_result(fast_ema=None, slow_ema=None)
        candles = [_make_candle(100.0, ts=datetime(2026, 3, 12, 9, 15))]
        result = scorer.score(ema_result, candles)
        assert result.trade_direction == "NONE"


# ---------------------------------------------------------------------------
# Task 7: Symbol/timeframe passthrough
# ---------------------------------------------------------------------------
class TestSymbolTimeframePassthrough:
    """Result inherits symbol and timeframe from EMAResult."""

    def test_passthrough(self):
        scorer = EMAGradientScorer(EMAGradientConfig.defaults())
        ema_result = _make_ema_result(
            fast_ema=105.0, slow_ema=100.0,
            symbol="RELIANCE", timeframe="15m",
        )
        candles = [_make_candle(100.0, symbol="RELIANCE", timeframe="15m",
                                ts=datetime(2026, 3, 12, 9, 15))]
        result = scorer.score(ema_result, candles)
        assert result.symbol == "RELIANCE"
        assert result.timeframe == "15m"
