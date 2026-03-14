"""Tests for VWAP SD bands (Story 9.2).

Tests VWAPBandsResult dataclass, SD band calculation, price zone
classification, caching, and integration with existing VWAP engine.
"""

import math
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from backend.core.indicators.vwap_engine import VWAPBandsResult, VWAPCalculator
from backend.core.pattern_detector import CandleData


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def _make_candle(
    open_: float, high: float, low: float, close: float, volume: int,
    symbol: str = "TEST", timeframe: str = "5m", ts: datetime | None = None,
) -> CandleData:
    """Create CandleData for testing."""
    return CandleData(
        open=Decimal(str(open_)),
        high=Decimal(str(high)),
        low=Decimal(str(low)),
        close=Decimal(str(close)),
        volume=volume,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=ts or datetime(2026, 3, 10, 9, 15),
    )


# ---------------------------------------------------------------------------
# Task 1: VWAPBandsResult dataclass tests
# ---------------------------------------------------------------------------

class TestVWAPBandsResult:
    """Tests for VWAPBandsResult frozen dataclass."""

    def test_create_with_all_fields(self):
        result = VWAPBandsResult(
            symbol="RELIANCE",
            timeframe="5m",
            vwap_value=100.0,
            upper_1sd=105.0,
            lower_1sd=95.0,
            upper_2sd=110.0,
            lower_2sd=90.0,
            current_sd=5.0,
            price_zone="NEAR_VWAP",
        )
        assert result.symbol == "RELIANCE"
        assert result.timeframe == "5m"
        assert result.vwap_value == 100.0
        assert result.upper_1sd == 105.0
        assert result.lower_1sd == 95.0
        assert result.upper_2sd == 110.0
        assert result.lower_2sd == 90.0
        assert result.current_sd == 5.0
        assert result.price_zone == "NEAR_VWAP"

    def test_create_with_none_values(self):
        result = VWAPBandsResult(
            symbol="TEST",
            timeframe="15m",
            vwap_value=None,
            upper_1sd=None,
            lower_1sd=None,
            upper_2sd=None,
            lower_2sd=None,
            current_sd=None,
            price_zone="UNKNOWN",
        )
        assert result.vwap_value is None
        assert result.upper_1sd is None
        assert result.lower_1sd is None
        assert result.upper_2sd is None
        assert result.lower_2sd is None
        assert result.current_sd is None
        assert result.price_zone == "UNKNOWN"

    def test_frozen_immutability(self):
        result = VWAPBandsResult(
            symbol="TEST", timeframe="5m",
            vwap_value=100.0, upper_1sd=105.0, lower_1sd=95.0,
            upper_2sd=110.0, lower_2sd=90.0,
            current_sd=5.0, price_zone="NEAR_VWAP",
        )
        with pytest.raises(FrozenInstanceError):
            result.vwap_value = 200.0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Task 2: calculate_sd_bands tests
# ---------------------------------------------------------------------------

class TestCalculateSDBands:
    """Tests for VWAPCalculator.calculate_sd_bands()."""

    def test_empty_candles_returns_empty_lists(self):
        calc = VWAPCalculator()
        result = calc.calculate_sd_bands([])
        assert result == ([], [], [], [], [])

    def test_single_candle_sd_is_zero(self):
        """Single candle → SD=0, all bands collapse to VWAP."""
        calc = VWAPCalculator()
        candles = [_make_candle(100, 102, 98, 100, 1000, ts=datetime(2026, 3, 10, 9, 15))]
        vwap_s, u1, l1, u2, l2 = calc.calculate_sd_bands(candles)
        assert len(vwap_s) == 1
        # VWAP = (102+98+100)/3 = 100.0
        assert vwap_s[0] == pytest.approx(100.0)
        # SD = 0 for single candle, all bands == VWAP
        assert u1[0] == pytest.approx(vwap_s[0])
        assert l1[0] == pytest.approx(vwap_s[0])
        assert u2[0] == pytest.approx(vwap_s[0])
        assert l2[0] == pytest.approx(vwap_s[0])

    def test_series_length_matches_candle_count(self):
        """Per-candle series length matches input candle count (AC #3)."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [
            _make_candle(100, 102, 98, 100, 1000, ts=base + timedelta(minutes=i * 5))
            for i in range(10)
        ]
        vwap_s, u1, l1, u2, l2 = calc.calculate_sd_bands(candles)
        assert len(vwap_s) == 10
        assert len(u1) == 10
        assert len(l1) == 10
        assert len(u2) == 10
        assert len(l2) == 10

    def test_band_symmetry(self):
        """upper_1sd - vwap == vwap - lower_1sd (and same for 2SD)."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [
            _make_candle(100, 105, 95, 102, 1000, ts=base),
            _make_candle(102, 108, 97, 98, 1500, ts=base + timedelta(minutes=5)),
            _make_candle(98, 103, 96, 104, 1200, ts=base + timedelta(minutes=10)),
        ]
        vwap_s, u1, l1, u2, l2 = calc.calculate_sd_bands(candles)
        for i in range(3):
            upper_dist = u1[i] - vwap_s[i]
            lower_dist = vwap_s[i] - l1[i]
            assert upper_dist == pytest.approx(lower_dist, abs=1e-10)

            upper_dist_2 = u2[i] - vwap_s[i]
            lower_dist_2 = vwap_s[i] - l2[i]
            assert upper_dist_2 == pytest.approx(lower_dist_2, abs=1e-10)

    def test_2sd_is_double_1sd_distance(self):
        """2SD bands are exactly 2× the 1SD distance from VWAP."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [
            _make_candle(100, 105, 95, 102, 1000, ts=base),
            _make_candle(102, 108, 97, 98, 1500, ts=base + timedelta(minutes=5)),
            _make_candle(98, 103, 96, 104, 1200, ts=base + timedelta(minutes=10)),
        ]
        vwap_s, u1, l1, u2, l2 = calc.calculate_sd_bands(candles)
        for i in range(3):
            sd1_dist = u1[i] - vwap_s[i]
            sd2_dist = u2[i] - vwap_s[i]
            assert sd2_dist == pytest.approx(2 * sd1_dist, abs=1e-10)

    def test_known_sd_values(self):
        """Verify SD math with known values: SD = sqrt(sum_sq_dev / N)."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        # Create candles where we can manually compute VWAP and SD
        # Candle 1: tp=(102+98+100)/3=100.0, vol=1000 → cum_tp_vol=100000, cum_vol=1000 → vwap=100.0
        c1 = _make_candle(100, 102, 98, 100, 1000, ts=base)
        # Candle 2: tp=(108+92+104)/3=101.333..., vol=1000 → cum_tp_vol=201333.33, cum_vol=2000 → vwap=100.6667
        c2 = _make_candle(100, 108, 92, 104, 1000, ts=base + timedelta(minutes=5))

        vwap_s, u1, l1, u2, l2 = calc.calculate_sd_bands([c1, c2])

        # Candle 1: sd=0 (one data point), close=100, vwap=100
        assert vwap_s[0] == pytest.approx(100.0)
        assert u1[0] == pytest.approx(100.0)  # sd=0

        # Candle 2: vwap should be (100*1000 + 101.333*1000)/(2000)
        expected_vwap2 = (100.0 * 1000 + 101.333333 * 1000) / 2000
        assert vwap_s[1] == pytest.approx(expected_vwap2, rel=1e-4)

        # SD at candle 2: population SD of (close_i - vwap_i) for i=0,1
        # dev0 = close_0 - vwap_0 = 100 - 100 = 0
        # dev1 = close_1 - vwap_1 = 104 - expected_vwap2
        dev0 = 100.0 - 100.0
        dev1 = 104.0 - expected_vwap2
        expected_sd = math.sqrt((dev0**2 + dev1**2) / 2)
        expected_u1_2 = expected_vwap2 + expected_sd
        expected_l1_2 = expected_vwap2 - expected_sd
        assert u1[1] == pytest.approx(expected_u1_2, rel=1e-4)
        assert l1[1] == pytest.approx(expected_l1_2, rel=1e-4)

    def test_daily_reset_resets_sd(self):
        """SD resets at date boundary (AC #7)."""
        calc = VWAPCalculator()
        day1 = datetime(2026, 3, 10, 15, 0)
        day2 = datetime(2026, 3, 11, 9, 15)

        candles = [
            _make_candle(100, 110, 90, 105, 2000, ts=day1),
            _make_candle(105, 115, 95, 110, 2000, ts=day1 + timedelta(minutes=5)),
            # Day 2 — should reset
            _make_candle(200, 210, 190, 200, 1000, ts=day2),
        ]
        vwap_s, u1, l1, u2, l2 = calc.calculate_sd_bands(candles)

        # Day 2 first candle: SD should be 0 (single point after reset)
        # So bands collapse to VWAP
        assert u1[2] == pytest.approx(vwap_s[2])
        assert l1[2] == pytest.approx(vwap_s[2])

    def test_vwap_series_matches_existing_calculate_vwap(self):
        """calculate_sd_bands() must produce the same VWAP as calculate_vwap() (AC #3)."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [
            _make_candle(100, 105, 95, 102, 1000, ts=base + timedelta(minutes=i * 5))
            for i in range(5)
        ]
        existing_vwap = calc.calculate_vwap(candles)
        bands_vwap, _, _, _, _ = calc.calculate_sd_bands(candles)
        for i in range(5):
            assert bands_vwap[i] == pytest.approx(existing_vwap[i], abs=1e-10)

    def test_zero_volume_candle_carries_forward_sd(self):
        """Zero-volume candles carry forward previous SD (AC #2.6)."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [
            _make_candle(100, 105, 95, 102, 1000, ts=base),
            _make_candle(102, 108, 97, 104, 1500, ts=base + timedelta(minutes=5)),
            _make_candle(104, 106, 100, 103, 0, ts=base + timedelta(minutes=10)),  # zero volume
        ]
        vwap_s, u1, l1, u2, l2 = calc.calculate_sd_bands(candles)
        # All lists should still have 3 entries
        assert len(vwap_s) == 3
        assert len(u1) == 3
        # Zero-volume candle (index 2) should carry forward SD from candle 1
        sd_at_1 = u1[1] - vwap_s[1]
        sd_at_2 = u1[2] - vwap_s[2]
        assert sd_at_2 == pytest.approx(sd_at_1, abs=1e-10)
        # VWAP also carries forward for zero-volume, so bands should reflect same SD
        assert (u2[2] - vwap_s[2]) == pytest.approx(2 * sd_at_1, abs=1e-10)


# ---------------------------------------------------------------------------
# Task 3: calculate_bands_for_symbol tests
# ---------------------------------------------------------------------------

class TestCalculateBandsForSymbol:
    """Tests for VWAPCalculator.calculate_bands_for_symbol()."""

    def test_empty_candles_returns_none_values(self):
        """Empty candles → None values, price_zone = UNKNOWN (AC #5)."""
        calc = VWAPCalculator()
        result = calc.calculate_bands_for_symbol("TEST", "5m", [])
        assert result.symbol == "TEST"
        assert result.timeframe == "5m"
        assert result.vwap_value is None
        assert result.upper_1sd is None
        assert result.lower_1sd is None
        assert result.upper_2sd is None
        assert result.lower_2sd is None
        assert result.current_sd is None
        assert result.price_zone == "UNKNOWN"

    def test_single_candle_bands_collapse(self):
        """Single candle → SD=0, bands = VWAP (AC #5)."""
        calc = VWAPCalculator()
        candles = [_make_candle(100, 102, 98, 100, 1000, ts=datetime(2026, 3, 10, 9, 15))]
        result = calc.calculate_bands_for_symbol("TEST", "5m", candles)
        assert result.vwap_value is not None
        assert result.current_sd == pytest.approx(0.0)
        assert result.upper_1sd == pytest.approx(result.vwap_value)
        assert result.lower_1sd == pytest.approx(result.vwap_value)

    def test_returns_latest_values(self):
        """Result contains latest (last candle) values."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [
            _make_candle(100, 105, 95, 102, 1000, ts=base),
            _make_candle(102, 108, 97, 98, 1500, ts=base + timedelta(minutes=5)),
            _make_candle(98, 103, 96, 104, 1200, ts=base + timedelta(minutes=10)),
        ]
        result = calc.calculate_bands_for_symbol("RELIANCE", "15m", candles)
        assert result.symbol == "RELIANCE"
        assert result.timeframe == "15m"
        assert result.vwap_value is not None
        assert result.upper_1sd is not None
        assert result.lower_1sd is not None
        assert result.upper_2sd is not None
        assert result.lower_2sd is not None
        assert result.current_sd is not None
        assert result.current_sd > 0
        assert result.price_zone in ("ABOVE_2SD", "ABOVE_1SD", "NEAR_VWAP", "BELOW_1SD", "BELOW_2SD")

    def test_cache_hit(self):
        """Second call with same data returns cached result."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [
            _make_candle(100, 105, 95, 102, 1000, ts=base),
            _make_candle(102, 108, 97, 98, 1500, ts=base + timedelta(minutes=5)),
        ]
        r1 = calc.calculate_bands_for_symbol("TEST", "5m", candles)
        r2 = calc.calculate_bands_for_symbol("TEST", "5m", candles)
        assert r1 is r2  # Same object from cache

    def test_cache_miss_on_different_timestamp(self):
        """Different last timestamp → cache miss."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles1 = [_make_candle(100, 105, 95, 102, 1000, ts=base)]
        candles2 = [_make_candle(100, 105, 95, 102, 1000, ts=base + timedelta(minutes=5))]
        r1 = calc.calculate_bands_for_symbol("TEST", "5m", candles1)
        r2 = calc.calculate_bands_for_symbol("TEST", "5m", candles2)
        assert r1 is not r2

    def test_bands_cache_independent_from_vwap_cache(self):
        """_bands_cache is separate from _cache."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [_make_candle(100, 105, 95, 102, 1000, ts=base)]
        # Call both methods
        calc.calculate_for_symbol("TEST", "5m", candles)
        calc.calculate_bands_for_symbol("TEST", "5m", candles)
        # Both caches should have entries
        assert len(calc._cache) >= 1
        assert len(calc._bands_cache) >= 1

    def test_clear_cache_clears_both(self):
        """clear_cache() clears both _cache and _bands_cache."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [_make_candle(100, 105, 95, 102, 1000, ts=base)]
        calc.calculate_for_symbol("TEST", "5m", candles)
        calc.calculate_bands_for_symbol("TEST", "5m", candles)
        calc.clear_cache()
        assert len(calc._cache) == 0
        assert len(calc._bands_cache) == 0


# ---------------------------------------------------------------------------
# Task 4 / Task 5: Price zone classification tests
# ---------------------------------------------------------------------------

class TestPriceZoneClassification:
    """Tests for _classify_price_zone and price_zone in results."""

    def test_above_2sd(self):
        zone = VWAPCalculator._classify_price_zone(
            close=112.0, vwap=100.0,
            upper_1sd=105.0, lower_1sd=95.0,
            upper_2sd=110.0, lower_2sd=90.0,
        )
        assert zone == "ABOVE_2SD"

    def test_above_1sd(self):
        zone = VWAPCalculator._classify_price_zone(
            close=107.0, vwap=100.0,
            upper_1sd=105.0, lower_1sd=95.0,
            upper_2sd=110.0, lower_2sd=90.0,
        )
        assert zone == "ABOVE_1SD"

    def test_near_vwap(self):
        zone = VWAPCalculator._classify_price_zone(
            close=100.0, vwap=100.0,
            upper_1sd=105.0, lower_1sd=95.0,
            upper_2sd=110.0, lower_2sd=90.0,
        )
        assert zone == "NEAR_VWAP"

    def test_below_1sd(self):
        zone = VWAPCalculator._classify_price_zone(
            close=93.0, vwap=100.0,
            upper_1sd=105.0, lower_1sd=95.0,
            upper_2sd=110.0, lower_2sd=90.0,
        )
        assert zone == "BELOW_1SD"

    def test_below_2sd(self):
        zone = VWAPCalculator._classify_price_zone(
            close=88.0, vwap=100.0,
            upper_1sd=105.0, lower_1sd=95.0,
            upper_2sd=110.0, lower_2sd=90.0,
        )
        assert zone == "BELOW_2SD"

    def test_on_upper_1sd_boundary_is_near_vwap(self):
        """Exactly at upper_1sd → NEAR_VWAP (close <= upper_1sd)."""
        zone = VWAPCalculator._classify_price_zone(
            close=105.0, vwap=100.0,
            upper_1sd=105.0, lower_1sd=95.0,
            upper_2sd=110.0, lower_2sd=90.0,
        )
        assert zone == "NEAR_VWAP"

    def test_on_lower_1sd_boundary_is_near_vwap(self):
        """Exactly at lower_1sd → NEAR_VWAP (close >= lower_1sd)."""
        zone = VWAPCalculator._classify_price_zone(
            close=95.0, vwap=100.0,
            upper_1sd=105.0, lower_1sd=95.0,
            upper_2sd=110.0, lower_2sd=90.0,
        )
        assert zone == "NEAR_VWAP"

    def test_on_upper_2sd_boundary_is_above_1sd(self):
        """Exactly at upper_2sd → ABOVE_1SD (close <= upper_2sd)."""
        zone = VWAPCalculator._classify_price_zone(
            close=110.0, vwap=100.0,
            upper_1sd=105.0, lower_1sd=95.0,
            upper_2sd=110.0, lower_2sd=90.0,
        )
        assert zone == "ABOVE_1SD"

    def test_on_lower_2sd_boundary_is_below_1sd(self):
        """Exactly at lower_2sd → BELOW_1SD (close >= lower_2sd)."""
        zone = VWAPCalculator._classify_price_zone(
            close=90.0, vwap=100.0,
            upper_1sd=105.0, lower_1sd=95.0,
            upper_2sd=110.0, lower_2sd=90.0,
        )
        assert zone == "BELOW_1SD"


# ---------------------------------------------------------------------------
# Task 5 additional: Multi-day and integration tests
# ---------------------------------------------------------------------------

class TestMultiDayBands:
    """Tests for multi-day data with daily SD reset."""

    def test_multi_day_sd_resets(self):
        """Verify SD resets on day boundary with multi-day data (AC #7)."""
        calc = VWAPCalculator()
        day1_base = datetime(2026, 3, 10, 14, 0)
        day2_base = datetime(2026, 3, 11, 9, 15)

        day1_candles = [
            _make_candle(100, 110, 90, 105, 2000, ts=day1_base),
            _make_candle(105, 115, 95, 110, 2000, ts=day1_base + timedelta(minutes=5)),
            _make_candle(110, 120, 100, 115, 2000, ts=day1_base + timedelta(minutes=10)),
        ]
        day2_candles = [
            _make_candle(200, 205, 195, 200, 1000, ts=day2_base),
        ]
        candles = day1_candles + day2_candles

        vwap_s, u1, l1, u2, l2 = calc.calculate_sd_bands(candles)

        # Day 2 first candle: SD = 0, bands should equal VWAP
        assert u1[3] == pytest.approx(vwap_s[3])
        assert l1[3] == pytest.approx(vwap_s[3])
        assert u2[3] == pytest.approx(vwap_s[3])
        assert l2[3] == pytest.approx(vwap_s[3])

        # Day 1 later candles should have non-zero SD
        assert u1[2] > vwap_s[2]  # SD > 0 after 3 candles
        assert l1[2] < vwap_s[2]

    def test_multi_day_bands_for_symbol_result(self):
        """calculate_bands_for_symbol on multi-day returns last day's snapshot."""
        calc = VWAPCalculator()
        day1 = datetime(2026, 3, 10, 15, 0)
        day2 = datetime(2026, 3, 11, 9, 15)

        candles = [
            _make_candle(100, 110, 90, 105, 2000, ts=day1),
            _make_candle(200, 210, 190, 200, 1000, ts=day2),
            _make_candle(200, 215, 195, 210, 1000, ts=day2 + timedelta(minutes=5)),
        ]
        result = calc.calculate_bands_for_symbol("TEST", "5m", candles)
        # Result should reflect day 2 values
        assert result.vwap_value is not None
        assert result.current_sd is not None


class TestIntegrationWithExistingVWAP:
    """Integration tests verifying bands don't break existing VWAP functionality."""

    def test_existing_calculate_for_symbol_still_works(self):
        """Existing VWAPResult functionality unaffected."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [
            _make_candle(100, 105, 95, 102, 1000, ts=base + timedelta(minutes=i * 5))
            for i in range(25)
        ]
        result = calc.calculate_for_symbol("TEST", "5m", candles)
        assert result.symbol == "TEST"
        assert result.vwap_value is not None
        assert result.consistency_pct is not None

    def test_existing_calculate_batch_still_works(self):
        """Batch calculation still works."""
        calc = VWAPCalculator()
        base = datetime(2026, 3, 10, 9, 15)
        candles = [
            _make_candle(100, 105, 95, 102, 1000, ts=base + timedelta(minutes=i * 5))
            for i in range(25)
        ]
        results = calc.calculate_batch({"5m": {"TEST": candles}})
        assert len(results) == 1
        assert results[0].symbol == "TEST"
