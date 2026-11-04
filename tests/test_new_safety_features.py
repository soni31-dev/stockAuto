"""Unit tests for the new safety features:
  1. market_calendar — NSE trading-day detection
  2. obi_service    — OBI signed → directional 0..30 score
  3. event_gate     — already covered by integration; here we test the pure logic
  4. sector_flow    — alignment scoring
  5. volume_profile — POC/VAH/VAL detection + target-zone scoring
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from backend.core.market_calendar import (
    is_trading_day,
    next_trading_day,
    previous_trading_day,
)
from backend.core.obi_service import OBIService
from backend.core.sector_flow import (
    SectorFlowConfig,
    compute_adjustment as sf_adjust,
)
from backend.core.volume_profile import (
    VolumeProfile,
    VolumeProfileConfig,
    build_profile,
    evaluate_target_zone,
)

IST = timezone(timedelta(hours=5, minutes=30))


# ---------------------------------------------------------------------------
# 1. Market calendar
# ---------------------------------------------------------------------------


class TestMarketCalendar:
    def test_weekday_is_trading_day(self):
        # Wed Apr 29 2026 — not a holiday
        assert is_trading_day(date(2026, 4, 29)) is True

    def test_saturday_blocked(self):
        assert is_trading_day(date(2026, 4, 18)) is False

    def test_sunday_blocked(self):
        assert is_trading_day(date(2026, 4, 19)) is False

    def test_republic_day_blocked(self):
        assert is_trading_day(date(2026, 1, 26)) is False

    def test_good_friday_blocked(self):
        assert is_trading_day(date(2026, 4, 3)) is False

    def test_diwali_blocked(self):
        assert is_trading_day(date(2026, 11, 10)) is False

    def test_guru_nanak_jayanti_blocked(self):
        assert is_trading_day(date(2026, 11, 24)) is False

    def test_nov_4_2026_is_trading_day(self):
        # Regression: was wrongly listed as Guru Nanak Jayanti, skipping a full session.
        assert is_trading_day(date(2026, 11, 4)) is True

    def test_datetime_input_uses_ist_date(self):
        dt = datetime(2026, 4, 29, 10, 0, tzinfo=IST)
        assert is_trading_day(dt) is True

    def test_next_trading_day_skips_weekend(self):
        # Friday Apr 24 → next is Monday Apr 27
        nxt = next_trading_day(date(2026, 4, 24))
        assert nxt == date(2026, 4, 27)

    def test_next_trading_day_skips_holiday(self):
        # Apr 2 (Thu) → next is Mon Apr 6 (Apr 3 is Good Friday, 4-5 weekend)
        nxt = next_trading_day(date(2026, 4, 2))
        assert nxt == date(2026, 4, 6)

    def test_previous_trading_day(self):
        # Mon Apr 27 → prev is Fri Apr 24
        prev = previous_trading_day(date(2026, 4, 27))
        assert prev == date(2026, 4, 24)


# ---------------------------------------------------------------------------
# 2. OBI service score mapping
# ---------------------------------------------------------------------------


class TestOBIScoreMapping:
    def test_strong_buy_long_full_score(self):
        score = OBIService._obi_to_score(0.5, "LONG")
        assert score == 30.0

    def test_strong_sell_long_zero_score(self):
        score = OBIService._obi_to_score(-0.5, "LONG")
        assert score == 0.0

    def test_strong_buy_short_zero_score(self):
        score = OBIService._obi_to_score(0.5, "SHORT")
        assert score == 0.0

    def test_strong_sell_short_full_score(self):
        score = OBIService._obi_to_score(-0.5, "SHORT")
        assert score == 30.0

    def test_neutral_long_half_score(self):
        score = OBIService._obi_to_score(0.0, "LONG")
        assert 14.0 <= score <= 16.0   # ~half

    def test_score_monotonic(self):
        # As OBI rises, LONG score rises
        scores = [OBIService._obi_to_score(o, "LONG") for o in [-0.5, -0.2, 0.0, 0.2, 0.5]]
        assert scores == sorted(scores)

    def test_invalid_direction_returns_neutral(self):
        score = OBIService._obi_to_score(0.5, "FLAT")
        assert score == 15.0


# ---------------------------------------------------------------------------
# 3. Sector flow alignment
# ---------------------------------------------------------------------------


class TestSectorFlow:
    def test_no_data_returns_zero(self):
        adj = sf_adjust("NSE:HDFCBANK-EQ", "LONG", None)
        assert adj.delta == 0
        assert adj.reason == "NO_DATA"

    def test_weak_flow_no_adjustment(self):
        adj = sf_adjust("NSE:HDFCBANK-EQ", "LONG", 100.0)  # < 500cr threshold
        assert adj.delta == 0
        assert "BELOW_THRESHOLD" in adj.reason

    def test_strong_buying_aligned_long(self):
        adj = sf_adjust("NSE:HDFCBANK-EQ", "LONG", 800.0)  # strong buying
        assert adj.delta == 5
        assert "ALIGNED" in adj.reason

    def test_strong_buying_counter_short(self):
        adj = sf_adjust("NSE:HDFCBANK-EQ", "SHORT", 800.0)
        assert adj.delta == -5
        assert "COUNTER" in adj.reason

    def test_strong_selling_aligned_short(self):
        adj = sf_adjust("NSE:RELIANCE-EQ", "SHORT", -700.0)
        assert adj.delta == 5
        assert "ALIGNED" in adj.reason

    def test_disabled_returns_zero(self):
        cfg = SectorFlowConfig(enabled=False)
        adj = sf_adjust("NSE:RELIANCE-EQ", "LONG", 1000.0, cfg)
        assert adj.delta == 0
        assert adj.reason == "DISABLED"


# ---------------------------------------------------------------------------
# 4. Volume profile
# ---------------------------------------------------------------------------


class _Candle:
    """Minimal candle stub for tests."""
    def __init__(self, h, l, c, v):
        self.high = h
        self.low = l
        self.close = c
        self.volume = v


class TestVolumeProfile:
    def _candles_with_poc_at(self, poc_price=100.0, poc_volume=10000, n_other=10):
        """Build candles where most volume sits at poc_price ± a small range."""
        candles = []
        # 10 normal candles around poc_price ± 1.0
        for i in range(n_other):
            candles.append(_Candle(poc_price + 0.5, poc_price - 0.5,
                                   poc_price + (i % 3 - 1) * 0.1, 500))
        # One huge volume candle at the POC level
        candles.append(_Candle(poc_price + 0.05, poc_price - 0.05, poc_price, poc_volume))
        return candles

    def test_build_profile_basic(self):
        candles = self._candles_with_poc_at(100.0, 50000, 20)
        profile = build_profile(candles)
        assert profile is not None
        assert profile.poc_price == pytest.approx(100.0, abs=0.5)
        assert profile.total_volume > 0
        assert profile.val_price <= profile.poc_price <= profile.vah_price

    def test_empty_input_returns_none(self):
        assert build_profile([]) is None

    def test_target_in_hvn_penalty(self):
        candles = self._candles_with_poc_at(100.0, 100000, 20)
        profile = build_profile(candles)
        # LONG entry at 99 with target at 100 (POC) — should hit HVN
        decision = evaluate_target_zone("LONG", 99.0, 100.0, profile)
        # POC at 100 with massive volume → either HVN penalty or NEAR_POC penalty
        assert decision.confidence_delta < 0

    def test_target_in_void_above(self):
        # POC at 100, but target at 105 — well above value area
        candles = self._candles_with_poc_at(100.0, 50000, 20)
        profile = build_profile(candles)
        decision = evaluate_target_zone("LONG", 99.0, 105.0, profile)
        # Should get bonus or neutral (target outside value area)
        assert decision.confidence_delta >= 0

    def test_no_profile_neutral(self):
        decision = evaluate_target_zone("LONG", 100.0, 102.0, None)
        assert decision.confidence_delta == 0

    def test_disabled_neutral(self):
        cfg = VolumeProfileConfig(enabled=False)
        candles = self._candles_with_poc_at(100.0, 50000, 20)
        profile = build_profile(candles, cfg)
        decision = evaluate_target_zone("LONG", 99.0, 100.0, profile, cfg)
        assert decision.confidence_delta == 0
