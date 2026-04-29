"""Unit tests for the Week 1-3 trade-quality filters.

Tests the pure decision logic of each filter module without requiring a
database or broker. Each filter has happy-path, blocked-path, and config-
override coverage.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.core.adaptive_blocklist import (
    BlocklistConfig,
    BlocklistEngine,
    PatternStats,
    is_pattern_blocked,
)
from backend.core.daily_drawdown import DrawdownConfig, evaluate_drawdown
from backend.core.mtf_confirmation import MTFConfig, check_mtf_confirmation
from backend.core.regime_pattern_score import (
    RegimePatternConfig,
    apply_regime_adjustment,
    get_regime_adjustment,
)
from backend.core.sector_limits import (
    SectorLimitConfig,
    check_sector_limits,
    get_sector,
    normalize_symbol,
)
from backend.core.smart_time_stop import (
    SmartTimeStopConfig,
    evaluate_smart_time_stop,
)
from backend.core.symbol_cooldown import (
    SymbolCooldownConfig,
    evaluate_cooldown,
)
from backend.core.time_filter import TimeFilterConfig, check_entry_time

IST = timezone(timedelta(hours=5, minutes=30))


# ---------------------------------------------------------------------------
# 1. Adaptive blocklist
# ---------------------------------------------------------------------------


class TestAdaptiveBlocklist:
    def _stats(self, total=20, wins=10, last_at=None, name="Hammer", tf="15M"):
        return PatternStats(
            pattern_name=name, timeframe=tf,
            total_trades=total, wins=wins, losses=total - wins,
            last_trade_at=last_at or datetime.now(IST),
            win_rate_pct=(wins / total * 100) if total else 0,
        )

    def test_below_min_sample_is_allowed(self):
        eng = BlocklistEngine(BlocklistConfig(min_sample=10))
        d = eng.evaluate(self._stats(total=5, wins=1))  # 20% win rate, low sample
        assert d.blocked is False
        assert d.reason == "INSUFFICIENT_SAMPLE"

    def test_high_win_rate_allowed(self):
        eng = BlocklistEngine()
        d = eng.evaluate(self._stats(total=20, wins=15))  # 75% win rate
        assert d.blocked is False
        assert d.reason == "WIN_RATE_OK"

    def test_low_win_rate_blocked(self):
        # New default min_winrate is 20%; 15% should still be blocked
        eng = BlocklistEngine()
        d = eng.evaluate(self._stats(total=20, wins=3))  # 15% win rate
        assert d.blocked is True
        assert "WIN_RATE_BELOW_THRESHOLD" in d.reason

    def test_probe_after_cooldown(self):
        cfg = BlocklistConfig(cooldown_days=5)
        eng = BlocklistEngine(cfg)
        old = datetime.now(IST) - timedelta(days=10)
        # 10% win rate is below the 20% threshold; old enough → probe
        d = eng.evaluate(self._stats(total=20, wins=2, last_at=old))
        assert d.blocked is False
        assert d.reason == "PROBE_AFTER_COOLDOWN"

    def test_disabled_always_allows(self):
        eng = BlocklistEngine(BlocklistConfig(enabled=False))
        d = eng.evaluate(self._stats(total=20, wins=0))
        assert d.blocked is False
        assert d.reason == "DISABLED"

    def test_is_pattern_blocked_strips_timeframe_suffix(self):
        eng = BlocklistEngine()
        # 10% win rate (below 20% threshold) → blocked
        decisions = eng.evaluate_batch([self._stats(total=20, wins=2, name="Hammer", tf="15M")])
        blocked, reason = is_pattern_blocked(decisions, "Hammer (15M)", "15M")
        assert blocked is True


# ---------------------------------------------------------------------------
# 2. Time-of-day filter
# ---------------------------------------------------------------------------


class TestTimeFilter:
    def _at(self, h, m):
        return datetime(2026, 4, 30, h, m, tzinfo=IST)

    def test_pre_open_blocks(self):
        r = check_entry_time(now=self._at(9, 15))
        assert r.allowed is False
        assert "PRE" in r.reason

    def test_within_window_allows(self):
        r = check_entry_time(now=self._at(11, 0))
        assert r.allowed is True

    def test_post_cutoff_blocks(self):
        r = check_entry_time(now=self._at(14, 45))
        assert r.allowed is False
        assert "POST" in r.reason

    def test_disabled_always_allows(self):
        cfg = TimeFilterConfig(enabled=False)
        r = check_entry_time(cfg, now=self._at(9, 0))
        assert r.allowed is True

    def test_custom_window(self):
        cfg = TimeFilterConfig.from_strings(entry_start_str="10:00", entry_end_str="13:00")
        assert check_entry_time(cfg, now=self._at(9, 30)).allowed is False
        assert check_entry_time(cfg, now=self._at(11, 30)).allowed is True
        assert check_entry_time(cfg, now=self._at(13, 30)).allowed is False


# ---------------------------------------------------------------------------
# 3. Symbol cooldown
# ---------------------------------------------------------------------------


class TestSymbolCooldown:
    def test_no_history_allowed(self):
        d = evaluate_cooldown("RELIANCE", None, None, None, capital=500000)
        assert d.blocked is False

    def test_small_loss_below_threshold_allows(self):
        cfg = SymbolCooldownConfig()
        d = evaluate_cooldown(
            "RELIANCE", last_big_loss_pnl=-1000, last_big_loss_r=0.5,
            last_loss_at=datetime.now(IST), capital=500000, config=cfg,
        )
        assert d.blocked is False  # 0.5R < 1.5R, ₹1000/₹500K = 0.2% < 1%

    def test_big_pct_loss_blocks(self):
        cfg = SymbolCooldownConfig()
        d = evaluate_cooldown(
            "ITC", last_big_loss_pnl=-6000, last_big_loss_r=1.0,
            last_loss_at=datetime.now(IST), capital=500000, config=cfg,
        )
        # ₹6000 / ₹500K = 1.2% > 1% threshold
        assert d.blocked is True

    def test_big_r_loss_blocks(self):
        cfg = SymbolCooldownConfig()
        d = evaluate_cooldown(
            "ITC", last_big_loss_pnl=-2000, last_big_loss_r=2.0,
            last_loss_at=datetime.now(IST), capital=500000, config=cfg,
        )
        assert d.blocked is True

    def test_cooldown_expires(self):
        cfg = SymbolCooldownConfig(cooldown_days=3)
        old = datetime.now(IST) - timedelta(days=5)
        d = evaluate_cooldown(
            "ITC", last_big_loss_pnl=-6000, last_big_loss_r=2.0,
            last_loss_at=old, capital=500000, config=cfg,
        )
        assert d.blocked is False
        assert d.reason == "COOLDOWN_EXPIRED"


# ---------------------------------------------------------------------------
# 4. Smart time-stop
# ---------------------------------------------------------------------------


class TestSmartTimeStop:
    def test_within_grace_period_no_exit(self):
        d = evaluate_smart_time_stop(
            direction="LONG", entry_price=100.0, current_price=99.5,
            sl_distance=2.0, candles_open=1,
            rsi_gradient=-1.0, macd_histogram=-0.1,
        )
        assert d.should_exit is False

    def test_drifting_long_with_flipped_momentum_exits(self):
        d = evaluate_smart_time_stop(
            direction="LONG", entry_price=100.0, current_price=100.4,
            sl_distance=2.0, candles_open=3,
            rsi_gradient=-2.0, macd_histogram=-0.05,
        )
        assert d.should_exit is True

    def test_drifting_long_with_intact_momentum_stays(self):
        d = evaluate_smart_time_stop(
            direction="LONG", entry_price=100.0, current_price=100.4,
            sl_distance=2.0, candles_open=3,
            rsi_gradient=+1.0, macd_histogram=+0.05,
        )
        assert d.should_exit is False
        assert "MOMENTUM_INTACT" in d.reason

    def test_outside_band_profit_no_exit(self):
        d = evaluate_smart_time_stop(
            direction="LONG", entry_price=100.0, current_price=102.0,
            sl_distance=2.0, candles_open=3,
            rsi_gradient=-1.0, macd_histogram=-0.05,
        )
        assert d.should_exit is False

    def test_short_drifting_with_flipped_momentum_exits(self):
        d = evaluate_smart_time_stop(
            direction="SHORT", entry_price=100.0, current_price=99.5,
            sl_distance=2.0, candles_open=3,
            rsi_gradient=+1.0, macd_histogram=+0.05,
        )
        assert d.should_exit is True


# ---------------------------------------------------------------------------
# 5. Daily drawdown
# ---------------------------------------------------------------------------


class TestDrawdownCircuitBreaker:
    def test_positive_pnl_allows(self):
        d = evaluate_drawdown(daily_pnl=1500, capital=500000)
        assert d.blocked is False
        assert d.warning is False

    def test_within_limit_allows(self):
        d = evaluate_drawdown(daily_pnl=-2000, capital=500000)
        assert d.blocked is False
        assert d.warning is False  # 0.4% < 0.7% warning (new default)

    def test_at_warning_warns(self):
        # New defaults: warning at 0.7%, block at 1.0%
        d = evaluate_drawdown(daily_pnl=-4000, capital=500000)  # 0.8%
        assert d.blocked is False
        assert d.warning is True

    def test_at_limit_blocks(self):
        # New default: 1.0% triggers block
        d = evaluate_drawdown(daily_pnl=-5100, capital=500000)  # 1.02%
        assert d.blocked is True
        assert d.warning is True

    def test_zero_capital_doesnt_crash(self):
        d = evaluate_drawdown(daily_pnl=-1000, capital=0)
        assert d.blocked is False


# ---------------------------------------------------------------------------
# 6. MTF confirmation
# ---------------------------------------------------------------------------


class TestMTFConfirmation:
    def test_1h_trade_always_passes(self):
        r = check_mtf_confirmation("1H", "LONG", None, None, None)
        assert r.allowed is True
        assert r.reason == "MTF_NOT_REQUIRED"

    def test_5m_long_with_aligned_1h_ema_passes(self):
        r = check_mtf_confirmation("5M", "LONG", 105.0, 100.0, 50)
        assert r.allowed is True
        assert "ema_aligned" in r.reason

    def test_5m_long_with_disagreeing_1h_blocks(self):
        r = check_mtf_confirmation("5M", "LONG", 95.0, 100.0, 40)
        assert r.allowed is False
        assert "MTF_DISAGREE" in r.reason

    def test_5m_long_passes_on_high_1h_confidence(self):
        # EMA disagrees but 1H confidence is strong
        r = check_mtf_confirmation("5M", "LONG", 95.0, 100.0, 80)
        assert r.allowed is True
        assert "1h_conf=80" in r.reason

    def test_15m_short_with_aligned_1h_passes(self):
        r = check_mtf_confirmation("15M", "SHORT", 95.0, 100.0, 50)
        assert r.allowed is True

    def test_disabled_always_allows(self):
        cfg = MTFConfig(enabled=False)
        r = check_mtf_confirmation("5M", "LONG", 95.0, 100.0, 30, cfg)
        assert r.allowed is True


# ---------------------------------------------------------------------------
# 7. Regime-pattern score adjustment
# ---------------------------------------------------------------------------


class TestRegimePatternScore:
    def test_trending_breakout_adds_points(self):
        adj = get_regime_adjustment("Triangle Breakout", "TRENDING")
        assert adj.delta == 10
        assert "BREAKOUT" in adj.reason

    def test_ranging_reversal_adds_points(self):
        adj = get_regime_adjustment("Hammer", "RANGING")
        assert adj.delta == 10

    def test_ranging_breakout_penalty(self):
        adj = get_regime_adjustment("Triangle Breakout", "RANGING")
        assert adj.delta == -15

    def test_volatile_penalises_anything(self):
        adj = get_regime_adjustment("Hammer", "VOLATILE")
        assert adj.delta == -10
        assert adj.reason == "VOLATILE_PENALTY"

    def test_neutral_no_change(self):
        adj = get_regime_adjustment("Hammer", "NEUTRAL")
        assert adj.delta == 0

    def test_apply_clamps_to_100(self):
        new_score, _ = apply_regime_adjustment(95, "Triangle Breakout", "TRENDING")
        assert new_score == 100  # 95 + 10 clamped to 100

    def test_apply_clamps_to_zero(self):
        new_score, _ = apply_regime_adjustment(5, "Hammer", "VOLATILE")
        assert new_score == 0


# ---------------------------------------------------------------------------
# 8. Sector limits
# ---------------------------------------------------------------------------


class TestSectorLimits:
    def test_normalize_strips_exchange_and_eq(self):
        assert normalize_symbol("NSE:HDFCBANK-EQ") == "HDFCBANK"
        assert normalize_symbol("RELIANCE") == "RELIANCE"

    def test_get_sector_known(self):
        assert get_sector("NSE:HDFCBANK-EQ") == "BANKING"
        assert get_sector("NSE:RELIANCE-EQ") == "ENERGY"
        assert get_sector("NSE:UNKNOWN-EQ") == "OTHER"

    def test_first_sector_position_allowed(self):
        r = check_sector_limits("NSE:HDFCBANK-EQ", "LONG", [])
        assert r.allowed is True

    def test_second_in_same_sector_blocked(self):
        open_positions = [{"symbol": "NSE:HDFCBANK-EQ", "direction": "LONG"}]
        r = check_sector_limits("NSE:ICICIBANK-EQ", "LONG", open_positions)
        assert r.allowed is False
        assert "SECTOR_LIMIT" in r.reason

    def test_third_same_direction_blocked(self):
        open_positions = [
            {"symbol": "NSE:HDFCBANK-EQ", "direction": "LONG"},
            {"symbol": "NSE:RELIANCE-EQ", "direction": "LONG"},
        ]
        # Different sector, but third LONG would exceed direction cap
        r = check_sector_limits("NSE:TCS-EQ", "LONG", open_positions)
        assert r.allowed is False
        assert "DIRECTION_LIMIT" in r.reason

    def test_opposite_direction_in_different_sector_allowed(self):
        open_positions = [{"symbol": "NSE:HDFCBANK-EQ", "direction": "LONG"}]
        r = check_sector_limits("NSE:RELIANCE-EQ", "SHORT", open_positions)
        assert r.allowed is True

    def test_disabled_always_allows(self):
        cfg = SectorLimitConfig(enabled=False)
        open_positions = [
            {"symbol": "NSE:HDFCBANK-EQ", "direction": "LONG"},
            {"symbol": "NSE:ICICIBANK-EQ", "direction": "LONG"},
        ]
        r = check_sector_limits("NSE:SBIN-EQ", "LONG", open_positions, cfg)
        assert r.allowed is True
