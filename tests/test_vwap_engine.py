"""Tests for VWAP (Volume Weighted Average Price) consistency engine.

Story 6.2: VWAP Consistency Analysis for Range Detection.
TDD tests for VWAPConfig, VWAPResult, and VWAPCalculator.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.core.indicators.vwap_engine import (
    DEFAULT_VWAP_RANGING_THRESHOLD,
    DEFAULT_VWAP_TOLERANCE,
    DEFAULT_VWAP_WINDOW,
    VWAPCalculator,
    VWAPConfig,
    VWAPResult,
)
from backend.core.pattern_detector import CandleData


# --- Helpers ---


def _make_candle(
    open_: float,
    high: float,
    low: float,
    close: float,
    volume: int = 1000,
    symbol: str = "RELIANCE",
    timeframe: str = "15m",
    timestamp: datetime | None = None,
) -> CandleData:
    """Create a CandleData instance for testing."""
    return CandleData(
        open=Decimal(str(open_)),
        high=Decimal(str(high)),
        low=Decimal(str(low)),
        close=Decimal(str(close)),
        volume=volume,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=timestamp or datetime(2026, 3, 8, 9, 15),
    )


def _make_candle_sequence(
    prices: list[tuple[float, float, float, float]],
    volumes: list[int] | None = None,
    symbol: str = "RELIANCE",
    timeframe: str = "15m",
    base_ts: datetime | None = None,
) -> list[CandleData]:
    """Create a sequence of candles from (open, high, low, close) tuples.

    Timestamps increment by 5 minutes from base_ts (default 09:15).
    Volumes default to 1000 each if not provided.
    """
    candles = []
    base = base_ts or datetime(2026, 3, 8, 9, 15)
    for i, (o, h, l, c) in enumerate(prices):
        ts = base + timedelta(minutes=i * 5)
        vol = volumes[i] if volumes else 1000
        candles.append(
            _make_candle(o, h, l, c, volume=vol, symbol=symbol, timeframe=timeframe, timestamp=ts)
        )
    return candles


def _make_ranging_vwap_data(n: int = 25) -> list[tuple[float, float, float, float]]:
    """Create price data that oscillates tightly around a stable level.

    Produces high VWAP consistency (close stays near VWAP).
    """
    data = []
    base = 100.0
    for i in range(n):
        offset = 0.1 if i % 2 == 0 else -0.1
        o = base + offset
        h = base + 0.3
        l = base - 0.3
        c = base - offset
        data.append((o, h, l, c))
    return data


def _make_trending_vwap_data(n: int = 25) -> list[tuple[float, float, float, float]]:
    """Create strongly trending price data that diverges from VWAP.

    Produces low VWAP consistency (close moves far from VWAP).
    """
    data = []
    base = 100.0
    for i in range(n):
        o = base + i * 2.0
        h = o + 3.0
        l = o - 0.5
        c = o + 2.5
        data.append((o, h, l, c))
    return data


# ============================================================================
# Task 1: VWAPConfig Tests
# ============================================================================


class TestVWAPConfig:
    """Test VWAPConfig frozen dataclass and database loading."""

    def test_defaults_returns_expected_values(self):
        """Default config has window=20, tolerance=0.005, ranging_threshold=0.70."""
        config = VWAPConfig.defaults()
        assert config.window == 20
        assert config.tolerance == 0.005
        assert config.ranging_threshold == 0.70

    def test_module_level_defaults(self):
        """Module-level constants match expected values."""
        assert DEFAULT_VWAP_WINDOW == 20
        assert DEFAULT_VWAP_TOLERANCE == 0.005
        assert DEFAULT_VWAP_RANGING_THRESHOLD == 0.70

    def test_frozen_immutability(self):
        """VWAPConfig is immutable."""
        config = VWAPConfig.defaults()
        with pytest.raises(AttributeError):
            config.window = 30

    def test_from_database_loads_values(self):
        """from_database loads VWAP config from system_config table."""
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="vwap_consistency_window", parameter_value="30", data_type="int"),
            MagicMock(parameter_name="vwap_consistency_tolerance_pct", parameter_value="0.01", data_type="float"),
            MagicMock(parameter_name="vwap_ranging_threshold", parameter_value="0.80", data_type="float"),
        ]
        config = VWAPConfig.from_database(mock_session)
        assert config.window == 30
        assert config.tolerance == 0.01
        assert config.ranging_threshold == 0.80

    def test_from_database_error_returns_defaults(self):
        """from_database falls back to defaults on exception."""
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        config = VWAPConfig.from_database(mock_session)
        assert config.window == DEFAULT_VWAP_WINDOW
        assert config.tolerance == DEFAULT_VWAP_TOLERANCE

    def test_from_database_empty_result_returns_defaults(self):
        """from_database returns defaults when no rows found."""
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = VWAPConfig.from_database(mock_session)
        assert config.window == DEFAULT_VWAP_WINDOW

    def test_from_database_partial_uses_defaults_for_missing(self):
        """Partial DB results merge with defaults for missing params."""
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="vwap_consistency_window", parameter_value="30", data_type="int"),
        ]
        config = VWAPConfig.from_database(mock_session)
        assert config.window == 30
        assert config.tolerance == DEFAULT_VWAP_TOLERANCE
        assert config.ranging_threshold == DEFAULT_VWAP_RANGING_THRESHOLD


# ============================================================================
# Task 2: VWAPResult Tests
# ============================================================================


class TestVWAPResult:
    """Test VWAPResult frozen dataclass."""

    def test_creation_with_values(self):
        """VWAPResult with computed values."""
        result = VWAPResult(
            symbol="RELIANCE",
            timeframe="15m",
            vwap_value=100.5,
            consistency_pct=0.85,
            window_size=20,
            is_ranging=True,
        )
        assert result.vwap_value == 100.5
        assert result.consistency_pct == 0.85
        assert result.window_size == 20
        assert result.is_ranging is True

    def test_creation_with_none(self):
        """VWAPResult with None values (insufficient data)."""
        result = VWAPResult(
            symbol="RELIANCE",
            timeframe="15m",
            vwap_value=None,
            consistency_pct=None,
            window_size=20,
            is_ranging=None,
        )
        assert result.vwap_value is None
        assert result.consistency_pct is None
        assert result.is_ranging is None

    def test_frozen_immutability(self):
        """VWAPResult is immutable."""
        result = VWAPResult(
            symbol="RELIANCE", timeframe="15m",
            vwap_value=100.0, consistency_pct=0.75,
            window_size=20, is_ranging=True,
        )
        with pytest.raises(AttributeError):
            result.vwap_value = 200.0


# ============================================================================
# Task 3: VWAP Calculation Math Tests
# ============================================================================


class TestCalculateVWAP:
    """Test VWAPCalculator.calculate_vwap() core math."""

    def setup_method(self):
        self.calc = VWAPCalculator()

    def test_single_candle_vwap(self):
        """Single candle VWAP = typical price."""
        candle = _make_candle(100.0, 102.0, 98.0, 101.0, volume=1000)
        vwap_values = self.calc.calculate_vwap([candle])
        assert len(vwap_values) == 1
        expected_tp = (102.0 + 98.0 + 101.0) / 3.0
        assert abs(vwap_values[0] - expected_tp) < 0.0001

    def test_multi_candle_cumulative(self):
        """Multiple candles produce cumulative VWAP values."""
        candles = _make_candle_sequence(
            [(100.0, 102.0, 98.0, 101.0), (101.0, 103.0, 99.0, 102.0)],
            volumes=[1000, 2000],
        )
        vwap_values = self.calc.calculate_vwap(candles)
        assert len(vwap_values) == 2
        # First candle: TP1 = (102 + 98 + 101) / 3 = 100.333..., VWAP1 = TP1
        tp1 = (102.0 + 98.0 + 101.0) / 3.0
        assert abs(vwap_values[0] - tp1) < 0.0001
        # Second candle: TP2 = (103 + 99 + 102) / 3 = 101.333...
        # VWAP2 = (TP1*1000 + TP2*2000) / (1000 + 2000)
        tp2 = (103.0 + 99.0 + 102.0) / 3.0
        expected_vwap2 = (tp1 * 1000 + tp2 * 2000) / 3000
        assert abs(vwap_values[1] - expected_vwap2) < 0.0001

    def test_daily_reset(self):
        """VWAP resets cumulative sums at day boundary."""
        # Day 1 candle
        day1_candle = _make_candle(
            100.0, 102.0, 98.0, 101.0, volume=1000,
            timestamp=datetime(2026, 3, 7, 15, 0),
        )
        # Day 2 candle
        day2_candle = _make_candle(
            200.0, 204.0, 196.0, 202.0, volume=2000,
            timestamp=datetime(2026, 3, 8, 9, 15),
        )
        vwap_values = self.calc.calculate_vwap([day1_candle, day2_candle])
        assert len(vwap_values) == 2
        # Day 2 candle should have its own VWAP (reset), not cumulative with day 1
        day2_tp = (204.0 + 196.0 + 202.0) / 3.0
        assert abs(vwap_values[1] - day2_tp) < 0.0001

    def test_zero_volume_carries_forward(self):
        """Zero volume candle carries forward previous VWAP."""
        candles = _make_candle_sequence(
            [(100.0, 102.0, 98.0, 101.0), (101.0, 103.0, 99.0, 102.0)],
            volumes=[1000, 0],
        )
        vwap_values = self.calc.calculate_vwap(candles)
        assert len(vwap_values) == 2
        # Second candle has 0 volume, VWAP should carry forward
        assert vwap_values[1] == vwap_values[0]

    def test_empty_candles_returns_empty(self):
        """Empty candles returns empty list."""
        vwap_values = self.calc.calculate_vwap([])
        assert vwap_values == []

    def test_all_zero_volume_returns_zeros(self):
        """All zero-volume candles produce zero VWAP values."""
        candles = _make_candle_sequence(
            [(100.0, 102.0, 98.0, 101.0), (101.0, 103.0, 99.0, 102.0)],
            volumes=[0, 0],
        )
        vwap_values = self.calc.calculate_vwap(candles)
        assert len(vwap_values) == 2
        assert all(v == 0.0 for v in vwap_values)

    def test_value_correctness_known_data(self):
        """VWAP values are correct with known data."""
        # 3 candles with known TP and volume
        candles = _make_candle_sequence(
            [
                (100.0, 103.0, 99.0, 101.0),  # TP = (103+99+101)/3 = 101.0
                (101.0, 104.0, 100.0, 103.0),  # TP = (104+100+103)/3 = 102.333..
                (103.0, 105.0, 101.0, 104.0),  # TP = (105+101+104)/3 = 103.333..
            ],
            volumes=[100, 200, 300],
        )
        vwap_values = self.calc.calculate_vwap(candles)
        assert len(vwap_values) == 3
        tp1 = (103.0 + 99.0 + 101.0) / 3.0  # 101.0
        tp2 = (104.0 + 100.0 + 103.0) / 3.0  # 102.333..
        tp3 = (105.0 + 101.0 + 104.0) / 3.0  # 103.333..
        assert abs(vwap_values[0] - tp1) < 0.0001
        expected_v2 = (tp1 * 100 + tp2 * 200) / 300
        assert abs(vwap_values[1] - expected_v2) < 0.0001
        expected_v3 = (tp1 * 100 + tp2 * 200 + tp3 * 300) / 600
        assert abs(vwap_values[2] - expected_v3) < 0.0001

    def test_multiple_days_reset_correctly(self):
        """Three days of candles each reset VWAP properly."""
        candles = [
            _make_candle(100.0, 103.0, 99.0, 101.0, volume=100, timestamp=datetime(2026, 3, 6, 9, 15)),
            _make_candle(100.0, 103.0, 99.0, 101.0, volume=200, timestamp=datetime(2026, 3, 6, 9, 20)),
            _make_candle(200.0, 206.0, 198.0, 202.0, volume=300, timestamp=datetime(2026, 3, 7, 9, 15)),
            _make_candle(300.0, 309.0, 297.0, 303.0, volume=400, timestamp=datetime(2026, 3, 8, 9, 15)),
        ]
        vwap_values = self.calc.calculate_vwap(candles)
        assert len(vwap_values) == 4
        # Day 3 (index 3) should be just its own TP
        day3_tp = (309.0 + 297.0 + 303.0) / 3.0
        assert abs(vwap_values[3] - day3_tp) < 0.0001


# ============================================================================
# Task 4: VWAP Consistency Analysis Tests
# ============================================================================


class TestCalculateConsistency:
    """Test VWAPCalculator.calculate_consistency()."""

    def setup_method(self):
        self.calc = VWAPCalculator()

    def test_all_within_tolerance_returns_1(self):
        """All candles within tolerance returns 1.0 (100%)."""
        closes = [100.0] * 20
        vwap_values = [100.0] * 20
        result = self.calc.calculate_consistency(closes, vwap_values, 20, 0.005)
        assert result == 1.0

    def test_none_within_tolerance_returns_0(self):
        """No candles within tolerance returns 0.0 (0%)."""
        closes = [110.0] * 20  # 10% away from VWAP
        vwap_values = [100.0] * 20
        result = self.calc.calculate_consistency(closes, vwap_values, 20, 0.005)
        assert result == 0.0

    def test_half_within_tolerance(self):
        """Half candles within tolerance returns 0.5 (50%)."""
        closes = [100.0] * 10 + [110.0] * 10
        vwap_values = [100.0] * 20
        result = self.calc.calculate_consistency(closes, vwap_values, 20, 0.005)
        assert result == 0.5

    def test_high_consistency_ranging(self):
        """High consistency data (prices near VWAP) returns > 0.70."""
        # Prices oscillating within ±0.3% of 100.0
        closes = [100.0 + (0.2 if i % 2 == 0 else -0.2) for i in range(20)]
        vwap_values = [100.0] * 20  # Stable VWAP
        result = self.calc.calculate_consistency(closes, vwap_values, 20, 0.005)
        assert result is not None
        assert result >= 0.70

    def test_low_consistency_trending(self):
        """Low consistency (trending away from VWAP) returns < 0.50."""
        # Prices moving far from VWAP
        closes = [100.0 + i * 2.0 for i in range(20)]
        vwap_values = [100.0] * 20  # Stable VWAP
        result = self.calc.calculate_consistency(closes, vwap_values, 20, 0.005)
        assert result is not None
        assert result < 0.50

    def test_insufficient_data_returns_none(self):
        """Fewer than window candles returns None."""
        closes = [100.0] * 10
        vwap_values = [100.0] * 10
        result = self.calc.calculate_consistency(closes, vwap_values, 20, 0.005)
        assert result is None

    def test_exact_window_size(self):
        """Exactly window candles works correctly."""
        closes = [100.0] * 20
        vwap_values = [100.0] * 20
        result = self.calc.calculate_consistency(closes, vwap_values, 20, 0.005)
        assert result == 1.0

    def test_uses_last_n_candles(self):
        """Consistency uses LAST window candles, not first."""
        # First 10 candles are far from VWAP, last 20 are close
        closes = [200.0] * 10 + [100.0] * 20
        vwap_values = [100.0] * 30
        result = self.calc.calculate_consistency(closes, vwap_values, 20, 0.005)
        assert result == 1.0  # Only last 20 matter

    def test_zero_vwap_handled(self):
        """Zero VWAP value doesn't cause division by zero; non-zero close counts as outside."""
        closes = [100.0] * 20
        vwap_values = [0.0] * 20
        result = self.calc.calculate_consistency(closes, vwap_values, 20, 0.005)
        assert result == 0.0  # close != 0 with vwap == 0 → all outside tolerance

    def test_tolerance_boundary(self):
        """Candle exactly at tolerance boundary is within tolerance."""
        # Close = VWAP * (1 + tolerance) = exactly at boundary
        vwap = 100.0
        tolerance = 0.005
        close_at_boundary = vwap * (1 + tolerance)
        closes = [close_at_boundary] * 20
        vwap_values = [vwap] * 20
        result = self.calc.calculate_consistency(closes, vwap_values, 20, tolerance)
        assert result == 1.0  # Exactly at boundary should be within


# ============================================================================
# Task 5: calculate_for_symbol and calculate_batch Tests
# ============================================================================


class TestVWAPCalculateForSymbol:
    """Test VWAPCalculator.calculate_for_symbol()."""

    def setup_method(self):
        self.calc = VWAPCalculator()

    def test_returns_vwap_result(self):
        """Normal calculation returns VWAPResult with values."""
        candles = _make_candle_sequence(_make_ranging_vwap_data(25))
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert isinstance(result, VWAPResult)
        assert result.symbol == "RELIANCE"
        assert result.timeframe == "15m"
        assert result.vwap_value is not None
        assert result.window_size == 20

    def test_sufficient_data_has_consistency(self):
        """With enough candles, consistency_pct is computed."""
        candles = _make_candle_sequence(_make_ranging_vwap_data(25))
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.consistency_pct is not None

    def test_insufficient_data_for_consistency(self):
        """Fewer than window candles returns None consistency but has VWAP."""
        candles = _make_candle_sequence(_make_ranging_vwap_data(10))
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.vwap_value is not None  # VWAP available with any candles
        assert result.consistency_pct is None  # Not enough for window
        assert result.is_ranging is None

    def test_empty_candles_returns_none(self):
        """Empty candles list returns None values."""
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", [])
        assert result.vwap_value is None
        assert result.consistency_pct is None
        assert result.is_ranging is None

    def test_multi_day_candles_with_consistency(self):
        """Multi-day candles with daily reset still produce valid consistency."""
        # 10 candles on day 1, 15 candles on day 2 = 25 total, window=20
        day1_data = _make_ranging_vwap_data(10)
        day2_data = _make_ranging_vwap_data(15)
        day1_candles = _make_candle_sequence(
            day1_data, symbol="RELIANCE", timeframe="15m",
            base_ts=datetime(2026, 3, 7, 9, 15),
        )
        day2_candles = _make_candle_sequence(
            day2_data, symbol="RELIANCE", timeframe="15m",
            base_ts=datetime(2026, 3, 8, 9, 15),
        )
        all_candles = day1_candles + day2_candles
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", all_candles)
        assert result.vwap_value is not None
        assert result.consistency_pct is not None, "Expected consistency with 25 candles"
        # Day 2 VWAP resets, but ranging data stays near VWAP
        assert result.is_ranging is True

    def test_ranging_data_is_ranging_true(self):
        """Ranging data sets is_ranging=True."""
        candles = _make_candle_sequence(_make_ranging_vwap_data(25))
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.consistency_pct is not None, "Expected consistency with 25 candles and window=20"
        assert result.is_ranging is True

    def test_trending_data_is_ranging_false(self):
        """Trending data sets is_ranging=False."""
        candles = _make_candle_sequence(_make_trending_vwap_data(25))
        result = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert result.consistency_pct is not None, "Expected consistency with 25 candles and window=20"
        assert result.is_ranging is False


class TestVWAPCache:
    """Test VWAPCalculator caching behavior."""

    def setup_method(self):
        self.calc = VWAPCalculator()

    def test_cache_hit(self):
        """Same input returns cached result (same object)."""
        candles = _make_candle_sequence(_make_ranging_vwap_data(25))
        r1 = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        r2 = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert r1 is r2

    def test_clear_cache(self):
        """After clear_cache, recalculation produces new object."""
        candles = _make_candle_sequence(_make_ranging_vwap_data(25))
        r1 = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        self.calc.clear_cache()
        r2 = self.calc.calculate_for_symbol("RELIANCE", "15m", candles)
        assert r1 is not r2
        assert r1.vwap_value == r2.vwap_value


class TestVWAPBatch:
    """Test VWAPCalculator.calculate_batch()."""

    def setup_method(self):
        self.calc = VWAPCalculator()

    def test_multiple_symbols(self):
        """Batch processes multiple symbols and timeframes."""
        candle_groups = {
            "15m": {
                "RELIANCE": _make_candle_sequence(
                    _make_ranging_vwap_data(25), symbol="RELIANCE", timeframe="15m",
                ),
                "TCS": _make_candle_sequence(
                    _make_trending_vwap_data(25), symbol="TCS", timeframe="15m",
                ),
            },
        }
        results = self.calc.calculate_batch(candle_groups)
        assert len(results) == 2
        symbols = {r.symbol for r in results}
        assert "RELIANCE" in symbols
        assert "TCS" in symbols

    def test_error_resilience(self):
        """One symbol exception doesn't crash the batch."""
        candle_groups = {
            "15m": {
                "RELIANCE": _make_candle_sequence(
                    _make_ranging_vwap_data(25), symbol="RELIANCE", timeframe="15m",
                ),
                "BAD": "not_a_list",  # Will raise when iterating
            },
        }
        results = self.calc.calculate_batch(candle_groups)
        assert len(results) == 1
        assert results[0].symbol == "RELIANCE"

    def test_empty_candles_in_batch(self):
        """Empty candles in batch returns result with None values."""
        candle_groups = {
            "15m": {
                "RELIANCE": _make_candle_sequence(
                    _make_ranging_vwap_data(25), symbol="RELIANCE", timeframe="15m",
                ),
                "EMPTY": [],
            },
        }
        results = self.calc.calculate_batch(candle_groups)
        assert len(results) == 2

    def test_empty_input(self):
        """Empty candle_groups returns empty list."""
        results = self.calc.calculate_batch({})
        assert results == []
