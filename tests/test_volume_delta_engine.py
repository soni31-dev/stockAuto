"""Tests for VolumeDeltaCalculator — Story 12.2.

Tests volume delta calculation from tick data + depth data,
trade classification, rolling window, and config loading.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.volume_delta_engine import (
    VolumeDeltaCalculator,
    VolumeDeltaConfig,
    VolumeDeltaResult,
)
from backend.services.depth_websocket_manager import DepthData, DepthLevel
from backend.services.websocket_manager import TickData


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_tick(
    symbol: str = "RELIANCE",
    ltp: float = 100.5,
    volume: int = 1000,
    timestamp: float = 1000.0,
) -> TickData:
    """Create a TickData with defaults for non-essential fields."""
    return TickData(
        symbol=symbol,
        ltp=ltp,
        volume=volume,
        timestamp=timestamp,
        open=100.0,
        high=101.0,
        low=99.0,
        close=99.5,
    )


def _make_depth(
    best_bid: float = 100.0,
    best_ask: float = 101.0,
    symbol: str = "RELIANCE",
    timestamp: float = 1000.0,
) -> DepthData:
    """Create a DepthData with 5 levels around best bid/ask."""
    bids = [DepthLevel(best_bid - i * 0.5, 100) for i in range(5)]
    asks = [DepthLevel(best_ask + i * 0.5, 100) for i in range(5)]
    return DepthData(symbol=symbol, timestamp=timestamp, bids=bids, asks=asks)


# ===========================================================================
# Task 5.1 — VolumeDeltaConfig defaults (AC #8)
# ===========================================================================

class TestVolumeDeltaConfigDefaults:

    def test_defaults(self):
        cfg = VolumeDeltaConfig.defaults()
        assert cfg.window_seconds == 60

    def test_frozen_immutability(self):
        cfg = VolumeDeltaConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.window_seconds = 30


# ===========================================================================
# Task 5.2 — VolumeDeltaConfig from_database (AC #8)
# ===========================================================================

class TestVolumeDeltaConfigFromDB:

    def test_loads_params(self):
        rows = [
            SimpleNamespace(parameter_name="volume_delta_window_seconds", parameter_value="90"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = VolumeDeltaConfig.from_database(mock_session)
        assert cfg.window_seconds == 90


# ===========================================================================
# Task 5.3 — VolumeDeltaConfig from_database fallback (AC #8)
# ===========================================================================

class TestVolumeDeltaConfigFallback:

    def test_empty_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        cfg = VolumeDeltaConfig.from_database(mock_session)
        assert cfg.window_seconds == 60

    def test_error_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        cfg = VolumeDeltaConfig.from_database(mock_session)
        assert cfg.window_seconds == 60


# ===========================================================================
# Task 5.4 — VolumeDeltaConfig frozen immutability
# ===========================================================================

class TestVolumeDeltaConfigFrozen:

    def test_frozen(self):
        cfg = VolumeDeltaConfig(window_seconds=30)
        with pytest.raises(AttributeError):
            cfg.window_seconds = 60


# ===========================================================================
# Task 5.5 — Classify aggressive BUY: ltp >= best_ask (AC #2)
# ===========================================================================

class TestClassifyAggressiveBuy:

    def test_ltp_at_ask(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        # Baseline tick
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        # Aggressive buy: ltp=101.0 >= ask=101.0
        result = calc.update(
            _make_tick(ltp=101.0, volume=1500, timestamp=2.0), depth
        )
        assert result.aggressive_buy_volume == 500
        assert result.aggressive_sell_volume == 0

    def test_ltp_above_ask(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        result = calc.update(
            _make_tick(ltp=102.0, volume=1300, timestamp=2.0), depth
        )
        assert result.aggressive_buy_volume == 300
        assert result.aggressive_sell_volume == 0


# ===========================================================================
# Task 5.6 — Classify aggressive SELL: ltp <= best_bid (AC #3)
# ===========================================================================

class TestClassifyAggressiveSell:

    def test_ltp_at_bid(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        result = calc.update(
            _make_tick(ltp=100.0, volume=1400, timestamp=2.0), depth
        )
        assert result.aggressive_buy_volume == 0
        assert result.aggressive_sell_volume == 400

    def test_ltp_below_bid(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        result = calc.update(
            _make_tick(ltp=99.0, volume=1200, timestamp=2.0), depth
        )
        assert result.aggressive_buy_volume == 0
        assert result.aggressive_sell_volume == 200


# ===========================================================================
# Task 5.7 — Classify mid-price: inside spread (AC #4)
# ===========================================================================

class TestClassifyMidPrice:

    def test_above_mid_is_buy(self):
        calc = VolumeDeltaCalculator()
        # bid=100, ask=101 → mid=100.5
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        result = calc.update(
            _make_tick(ltp=100.6, volume=1100, timestamp=2.0), depth
        )
        assert result.aggressive_buy_volume == 100
        assert result.aggressive_sell_volume == 0

    def test_below_mid_is_sell(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        result = calc.update(
            _make_tick(ltp=100.4, volume=1100, timestamp=2.0), depth
        )
        assert result.aggressive_buy_volume == 0
        assert result.aggressive_sell_volume == 100


# ===========================================================================
# Task 5.8 — Classify exactly at mid → SELL (conservative) (AC #4)
# ===========================================================================

class TestClassifyExactlyAtMid:

    def test_at_mid_is_sell(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        result = calc.update(
            _make_tick(ltp=100.5, volume=1200, timestamp=2.0), depth
        )
        assert result.aggressive_buy_volume == 0
        assert result.aggressive_sell_volume == 200


# ===========================================================================
# Task 5.9 — First tick baseline (AC #7)
# ===========================================================================

class TestFirstTickBaseline:

    def test_first_tick_baseline(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth()
        result = calc.update(_make_tick(volume=5000, timestamp=1.0), depth)
        assert result.tick_count == 0
        assert result.volume_delta == 0
        assert result.aggressive_buy_volume == 0
        assert result.aggressive_sell_volume == 0
        assert result.symbol == "RELIANCE"


# ===========================================================================
# Task 5.10 — Second tick classified correctly (AC #1)
# ===========================================================================

class TestSecondTickClassified:

    def test_second_tick_classified(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        result = calc.update(
            _make_tick(ltp=101.0, volume=1500, timestamp=2.0), depth
        )
        assert result.tick_count == 1
        assert result.aggressive_buy_volume == 500
        assert result.volume_delta == 500


# ===========================================================================
# Task 5.11 — Positive delta: more buy than sell (AC #6)
# ===========================================================================

class TestPositiveDelta:

    def test_positive_delta(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        # BUY: ltp=101 >= ask
        calc.update(_make_tick(ltp=101.0, volume=1500, timestamp=2.0), depth)
        # SELL: ltp=100 <= bid
        result = calc.update(
            _make_tick(ltp=100.0, volume=1700, timestamp=3.0), depth
        )
        # buy=500, sell=200, delta=300
        assert result.volume_delta == 300
        assert result.aggressive_buy_volume == 500
        assert result.aggressive_sell_volume == 200


# ===========================================================================
# Task 5.12 — Negative delta: more sell than buy (AC #6)
# ===========================================================================

class TestNegativeDelta:

    def test_negative_delta(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        # SELL: ltp=100 <= bid
        calc.update(_make_tick(ltp=100.0, volume=1600, timestamp=2.0), depth)
        # BUY: ltp=101 >= ask
        result = calc.update(
            _make_tick(ltp=101.0, volume=1800, timestamp=3.0), depth
        )
        # buy=200, sell=600, delta=-400
        assert result.volume_delta == -400
        assert result.aggressive_buy_volume == 200
        assert result.aggressive_sell_volume == 600


# ===========================================================================
# Task 5.13 — Rolling window: old entries pruned (AC #5)
# ===========================================================================

class TestRollingWindow:

    def test_old_entries_pruned(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)

        # Baseline
        calc.update(_make_tick(volume=1000, timestamp=100.0), depth)
        # Old trade at t=101 (will be outside window at t=162)
        calc.update(_make_tick(ltp=101.0, volume=1500, timestamp=101.0), depth)
        # New trade at t=162 → cutoff = 162-60 = 102, so t=101 is pruned
        result = calc.update(
            _make_tick(ltp=100.0, volume=1800, timestamp=162.0), depth
        )
        # Only the new trade at t=162: sell=300
        assert result.aggressive_buy_volume == 0
        assert result.aggressive_sell_volume == 300
        assert result.tick_count == 1
        assert result.volume_delta == -300


# ===========================================================================
# Task 5.14 — Multiple symbols tracked independently (AC #10)
# ===========================================================================

class TestMultiSymbolIndependence:

    def test_symbols_independent(self):
        calc = VolumeDeltaCalculator()
        depth_a = _make_depth(best_bid=100.0, best_ask=101.0, symbol="RELIANCE")
        depth_b = _make_depth(best_bid=200.0, best_ask=201.0, symbol="TCS")

        # Baselines
        calc.update(_make_tick(symbol="RELIANCE", volume=1000, timestamp=1.0), depth_a)
        calc.update(_make_tick(symbol="TCS", volume=2000, timestamp=1.0), depth_b)

        # BUY on RELIANCE
        result_a = calc.update(
            _make_tick(symbol="RELIANCE", ltp=101.0, volume=1500, timestamp=2.0), depth_a
        )
        # SELL on TCS
        result_b = calc.update(
            _make_tick(symbol="TCS", ltp=200.0, volume=2300, timestamp=2.0), depth_b
        )

        assert result_a.aggressive_buy_volume == 500
        assert result_a.aggressive_sell_volume == 0
        assert result_b.aggressive_buy_volume == 0
        assert result_b.aggressive_sell_volume == 300


# ===========================================================================
# Task 5.15 — clear(symbol) removes symbol state (AC #11)
# ===========================================================================

class TestClearSymbol:

    def test_clear_resets_symbol(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth()
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        calc.update(_make_tick(ltp=101.0, volume=1500, timestamp=2.0), depth)

        calc.clear("RELIANCE")

        # Next tick should be a baseline again
        result = calc.update(_make_tick(volume=2000, timestamp=3.0), depth)
        assert result.tick_count == 0
        assert result.volume_delta == 0


# ===========================================================================
# Task 5.16 — clear_all() purges all state (AC #11)
# ===========================================================================

class TestClearAll:

    def test_clear_all_purges(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth()
        calc.update(_make_tick(symbol="RELIANCE", volume=1000, timestamp=1.0), depth)
        calc.update(_make_tick(symbol="TCS", volume=2000, timestamp=1.0), depth)

        calc.clear_all()

        # Both should be baseline
        result_a = calc.update(_make_tick(symbol="RELIANCE", volume=3000, timestamp=2.0), depth)
        result_b = calc.update(_make_tick(symbol="TCS", volume=4000, timestamp=2.0), depth)
        assert result_a.tick_count == 0
        assert result_b.tick_count == 0


# ===========================================================================
# Task 5.17 — Result has all expected fields (AC #9)
# ===========================================================================

class TestResultFields:

    def test_result_has_all_fields(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth()
        result = calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        assert hasattr(result, "symbol")
        assert hasattr(result, "timestamp")
        assert hasattr(result, "aggressive_buy_volume")
        assert hasattr(result, "aggressive_sell_volume")
        assert hasattr(result, "volume_delta")
        assert hasattr(result, "window_seconds")
        assert hasattr(result, "tick_count")
        assert result.symbol == "RELIANCE"
        assert result.timestamp == 1.0
        assert result.window_seconds == 60


# ===========================================================================
# Task 5.18 — Custom config: window_seconds=30 (AC #5)
# ===========================================================================

class TestCustomConfig:

    def test_custom_window(self):
        cfg = VolumeDeltaConfig(window_seconds=30)
        calc = VolumeDeltaCalculator(config=cfg)
        depth = _make_depth(best_bid=100.0, best_ask=101.0)

        calc.update(_make_tick(volume=1000, timestamp=100.0), depth)
        calc.update(_make_tick(ltp=101.0, volume=1500, timestamp=101.0), depth)
        # cutoff = 132 - 30 = 102 → t=101 pruned
        result = calc.update(
            _make_tick(ltp=100.0, volume=1700, timestamp=132.0), depth
        )
        assert result.tick_count == 1  # only the t=132 entry
        assert result.window_seconds == 30


# ===========================================================================
# Task 5.19 — Zero per-tick volume: volume unchanged → no classification (AC #1)
# ===========================================================================

class TestZeroTickVolume:

    def test_zero_volume_no_classification(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth()
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        # Same volume = no new trade
        result = calc.update(
            _make_tick(ltp=101.0, volume=1000, timestamp=2.0), depth
        )
        assert result.tick_count == 0
        assert result.volume_delta == 0


# ===========================================================================
# Task 5.20 — Cumulative volume decrease → treated as 0 (AC #1)
# ===========================================================================

class TestVolumeDecrease:

    def test_negative_volume_treated_as_zero(self):
        calc = VolumeDeltaCalculator()
        depth = _make_depth()
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        # Volume decreased (rare correction)
        result = calc.update(
            _make_tick(ltp=101.0, volume=900, timestamp=2.0), depth
        )
        assert result.tick_count == 0
        assert result.volume_delta == 0

    def test_baseline_updated_after_decrease(self):
        """M2 review fix: next tick after decrease uses updated baseline."""
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)
        calc.update(_make_tick(volume=1000, timestamp=1.0), depth)
        # Volume decreases to 900 → baseline updated to 900
        calc.update(_make_tick(ltp=101.0, volume=900, timestamp=2.0), depth)
        # Next tick: 1100 - 900 = 200 (from new baseline)
        result = calc.update(
            _make_tick(ltp=101.0, volume=1100, timestamp=3.0), depth
        )
        assert result.tick_count == 1
        assert result.aggressive_buy_volume == 200


# ===========================================================================
# M3 review fix — Rolling window boundary: trade exactly at cutoff KEPT
# ===========================================================================

class TestRollingWindowBoundary:

    def test_trade_at_exact_cutoff_is_kept(self):
        """Trade at exactly window_seconds ago should be retained (< not <=)."""
        calc = VolumeDeltaCalculator()
        depth = _make_depth(best_bid=100.0, best_ask=101.0)

        calc.update(_make_tick(volume=1000, timestamp=100.0), depth)
        # Trade at t=102
        calc.update(_make_tick(ltp=101.0, volume=1500, timestamp=102.0), depth)
        # At t=162 → cutoff = 162-60 = 102 → t=102 is NOT < 102, so KEPT
        result = calc.update(
            _make_tick(ltp=100.0, volume=1800, timestamp=162.0), depth
        )
        # Both t=102 (buy=500) and t=162 (sell=300) should be in window
        assert result.tick_count == 2
        assert result.aggressive_buy_volume == 500
        assert result.aggressive_sell_volume == 300
        assert result.volume_delta == 200


# ===========================================================================
# L1 review fix — Invalid DB value handled gracefully
# ===========================================================================

class TestInvalidDBValue:

    def test_invalid_value_uses_default(self):
        """Non-numeric DB value falls back to default."""
        rows = [
            SimpleNamespace(parameter_name="volume_delta_window_seconds", parameter_value="not_a_number"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = VolumeDeltaConfig.from_database(mock_session)
        assert cfg.window_seconds == 60  # default


# ===========================================================================
# M1 review fix — Empty depth classifies as SELL (conservative)
# ===========================================================================

class TestEmptyDepthConservative:

    def test_empty_depth_classifies_sell(self):
        """Empty bid/ask lists → conservative SELL classification."""
        calc = VolumeDeltaCalculator()
        empty_depth = DepthData(symbol="RELIANCE", timestamp=1.0, bids=[], asks=[])
        calc.update(_make_tick(volume=1000, timestamp=1.0), empty_depth)
        result = calc.update(
            _make_tick(ltp=100.0, volume=1200, timestamp=2.0), empty_depth
        )
        assert result.aggressive_sell_volume == 200
        assert result.aggressive_buy_volume == 0
