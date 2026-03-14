"""Tests for OBICalculator — Story 12.1.

Tests OBI calculation from 5-level market depth,
signal classification, caching, and config loading.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.core.obi_engine import OBICalculator, OBIConfig, OBIResult
from backend.services.depth_websocket_manager import DepthData, DepthLevel


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_depth(
    symbol: str = "RELIANCE",
    timestamp: float = 1000.0,
    bid_qty: int = 100,
    ask_qty: int = 100,
) -> DepthData:
    """Create a DepthData with uniform quantities across 5 levels."""
    return DepthData(
        symbol=symbol,
        timestamp=timestamp,
        bids=[DepthLevel(price=100.0 - i, quantity=bid_qty) for i in range(5)],
        asks=[DepthLevel(price=101.0 + i, quantity=ask_qty) for i in range(5)],
    )


# ===========================================================================
# Task 5.1 — OBIConfig defaults (AC #8)
# ===========================================================================

class TestOBIConfigDefaults:

    def test_defaults(self):
        cfg = OBIConfig.defaults()
        assert cfg.strong_threshold == 0.3
        assert cfg.cache_ttl_seconds == 1

    def test_frozen_immutability(self):
        cfg = OBIConfig.defaults()
        with pytest.raises(AttributeError):
            cfg.strong_threshold = 0.5


# ===========================================================================
# Task 5.2 — OBIConfig from_database (AC #7)
# ===========================================================================

class TestOBIConfigFromDB:

    def test_loads_params(self):
        rows = [
            SimpleNamespace(parameter_name="obi_strong_threshold", parameter_value="0.5"),
            SimpleNamespace(parameter_name="obi_cache_ttl_seconds", parameter_value="3"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = OBIConfig.from_database(mock_session)
        assert cfg.strong_threshold == 0.5
        assert cfg.cache_ttl_seconds == 3


# ===========================================================================
# Task 5.3 — OBIConfig from_database fallback (AC #8)
# ===========================================================================

class TestOBIConfigFallback:

    def test_empty_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        cfg = OBIConfig.from_database(mock_session)
        assert cfg.strong_threshold == 0.3

    def test_error_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        cfg = OBIConfig.from_database(mock_session)
        assert cfg.strong_threshold == 0.3
        assert cfg.cache_ttl_seconds == 1


# ===========================================================================
# Task 5.4 — Balanced book OBI ≈ 0.0 (AC #1)
# ===========================================================================

class TestBalancedBook:

    def test_balanced_obi_zero(self):
        calc = OBICalculator()
        depth = _make_depth(bid_qty=100, ask_qty=100)
        result = calc.calculate(depth)
        assert result.obi_value == pytest.approx(0.0)
        assert result.signal == "NEUTRAL"


# ===========================================================================
# Task 5.5 — Heavy bids → positive OBI (AC #1)
# ===========================================================================

class TestHeavyBids:

    def test_heavy_bids_positive_obi(self):
        calc = OBICalculator()
        depth = _make_depth(bid_qty=200, ask_qty=50)
        # total bids = 1000, total asks = 250
        # OBI = (1000-250)/(1000+250) = 750/1250 = 0.6
        result = calc.calculate(depth)
        assert result.obi_value == pytest.approx(0.6)
        assert result.bid_total == 1000
        assert result.ask_total == 250


# ===========================================================================
# Task 5.6 — Heavy asks → negative OBI (AC #1)
# ===========================================================================

class TestHeavyAsks:

    def test_heavy_asks_negative_obi(self):
        calc = OBICalculator()
        depth = _make_depth(bid_qty=50, ask_qty=200)
        # total bids = 250, total asks = 1000
        # OBI = (250-1000)/(250+1000) = -750/1250 = -0.6
        result = calc.calculate(depth)
        assert result.obi_value == pytest.approx(-0.6)
        assert result.bid_total == 250
        assert result.ask_total == 1000


# ===========================================================================
# Task 5.7 — Signal STRONG_BUY (AC #2)
# ===========================================================================

class TestSignalStrongBuy:

    def test_strong_buy_signal(self):
        calc = OBICalculator()
        depth = _make_depth(bid_qty=200, ask_qty=50)  # OBI = 0.6
        result = calc.calculate(depth)
        assert result.signal == "STRONG_BUY"


# ===========================================================================
# Task 5.8 — Signal STRONG_SELL (AC #3)
# ===========================================================================

class TestSignalStrongSell:

    def test_strong_sell_signal(self):
        calc = OBICalculator()
        depth = _make_depth(bid_qty=50, ask_qty=200)  # OBI = -0.6
        result = calc.calculate(depth)
        assert result.signal == "STRONG_SELL"


# ===========================================================================
# Task 5.9 — Signal NEUTRAL (AC #4)
# ===========================================================================

class TestSignalNeutral:

    def test_neutral_signal(self):
        calc = OBICalculator()
        depth = _make_depth(bid_qty=110, ask_qty=100)
        # total bids = 550, total asks = 500
        # OBI = 50/1050 ≈ 0.0476 → NEUTRAL
        result = calc.calculate(depth)
        assert result.signal == "NEUTRAL"


# ===========================================================================
# Task 5.10 — Caching: same timestamp returns cached (AC #5)
# ===========================================================================

class TestCachingSameTimestamp:

    def test_same_timestamp_cached(self):
        calc = OBICalculator()
        depth = _make_depth(bid_qty=200, ask_qty=50, timestamp=1000.0)
        result1 = calc.calculate(depth)
        result2 = calc.calculate(depth)
        assert result1 is result2


# ===========================================================================
# Task 5.11 — Caching: new timestamp recalculates (AC #5)
# ===========================================================================

class TestCachingNewTimestamp:

    def test_new_timestamp_recalculates(self):
        calc = OBICalculator()
        depth1 = _make_depth(bid_qty=200, ask_qty=50, timestamp=1000.0)
        depth2 = _make_depth(bid_qty=100, ask_qty=100, timestamp=1001.0)
        result1 = calc.calculate(depth1)
        result2 = calc.calculate(depth2)
        assert result1 is not result2
        assert result2.obi_value == pytest.approx(0.0)


# ===========================================================================
# Task 5.12 — Division by zero: empty book (AC #6)
# ===========================================================================

class TestDivisionByZero:

    def test_empty_book(self):
        calc = OBICalculator()
        depth = _make_depth(bid_qty=0, ask_qty=0)
        result = calc.calculate(depth)
        assert result.obi_value == 0.0
        assert result.signal == "NEUTRAL"
        assert result.bid_total == 0
        assert result.ask_total == 0


# ===========================================================================
# Task 5.13 — OBIResult has all required fields (AC #9)
# ===========================================================================

class TestOBIResultFields:

    def test_result_has_all_fields(self):
        calc = OBICalculator()
        depth = _make_depth(bid_qty=200, ask_qty=50)
        result = calc.calculate(depth)
        assert hasattr(result, "symbol")
        assert hasattr(result, "timestamp")
        assert hasattr(result, "obi_value")
        assert hasattr(result, "signal")
        assert hasattr(result, "bid_total")
        assert hasattr(result, "ask_total")
        assert result.symbol == "RELIANCE"
        assert result.timestamp == 1000.0


# ===========================================================================
# Task 5.14 — clear_cache empties cache (AC #10)
# ===========================================================================

class TestClearCache:

    def test_clear_cache(self):
        calc = OBICalculator()
        depth = _make_depth(bid_qty=200, ask_qty=50)
        result1 = calc.calculate(depth)
        calc.clear_cache()
        result2 = calc.calculate(depth)
        # After clear, same input recalculates (new object)
        assert result1 is not result2
        assert result1.obi_value == result2.obi_value


# ===========================================================================
# Task 5.15 — Boundary: OBI exactly +0.3 → STRONG_BUY (inclusive)
# ===========================================================================

class TestBoundaryPositive:

    def test_exactly_at_positive_threshold(self):
        # Need OBI = exactly 0.3 → (bid-ask)/(bid+ask) = 0.3
        # 0.3 = (B-A)/(B+A) → B-A = 0.3*(B+A) → B-A = 0.3B+0.3A → 0.7B=1.3A → B/A=13/7
        # Use bid_total=650, ask_total=350 → OBI=300/1000=0.3
        calc = OBICalculator()
        depth = DepthData(
            symbol="TEST",
            timestamp=1000.0,
            bids=[DepthLevel(100.0, 130)] * 5,   # total=650
            asks=[DepthLevel(101.0, 70)] * 5,     # total=350
        )
        result = calc.calculate(depth)
        assert result.obi_value == pytest.approx(0.3)
        assert result.signal == "STRONG_BUY"


# ===========================================================================
# Task 5.16 — Boundary: OBI exactly -0.3 → STRONG_SELL (inclusive)
# ===========================================================================

class TestBoundaryNegative:

    def test_exactly_at_negative_threshold(self):
        calc = OBICalculator()
        depth = DepthData(
            symbol="TEST",
            timestamp=1000.0,
            bids=[DepthLevel(100.0, 70)] * 5,    # total=350
            asks=[DepthLevel(101.0, 130)] * 5,    # total=650
        )
        result = calc.calculate(depth)
        assert result.obi_value == pytest.approx(-0.3)
        assert result.signal == "STRONG_SELL"


# ===========================================================================
# Task 5.17 — Custom config threshold (AC #7)
# ===========================================================================

class TestCustomConfig:

    def test_custom_threshold(self):
        cfg = OBIConfig(strong_threshold=0.5)
        calc = OBICalculator(config=cfg)
        # OBI = 0.4 → with threshold 0.5, this should be NEUTRAL
        # (bid-ask)/(bid+ask)=0.4 → bid_total=700, ask_total=300
        depth = DepthData(
            symbol="TEST",
            timestamp=1000.0,
            bids=[DepthLevel(100.0, 140)] * 5,   # total=700
            asks=[DepthLevel(101.0, 60)] * 5,     # total=300
        )
        result = calc.calculate(depth)
        assert result.obi_value == pytest.approx(0.4)
        assert result.signal == "NEUTRAL"  # Below 0.5 threshold


# ===========================================================================
# Task 5.19 — Partial DB config (M3 review fix)
# ===========================================================================

class TestPartialDBConfig:

    def test_only_threshold_in_db(self):
        """Only obi_strong_threshold present; cache_ttl_seconds uses default."""
        rows = [
            SimpleNamespace(parameter_name="obi_strong_threshold", parameter_value="0.4"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = OBIConfig.from_database(mock_session)
        assert cfg.strong_threshold == 0.4
        assert cfg.cache_ttl_seconds == 1  # default

    def test_only_cache_ttl_in_db(self):
        """Only obi_cache_ttl_seconds present; strong_threshold uses default."""
        rows = [
            SimpleNamespace(parameter_name="obi_cache_ttl_seconds", parameter_value="5"),
        ]
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = rows
        cfg = OBIConfig.from_database(mock_session)
        assert cfg.strong_threshold == 0.3  # default
        assert cfg.cache_ttl_seconds == 5
