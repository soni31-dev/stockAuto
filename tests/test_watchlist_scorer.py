"""Tests for Story 7.5: Final Watchlist Scoring and Daily Selection."""

import logging
from dataclasses import FrozenInstanceError
from datetime import date
from unittest.mock import MagicMock, patch

import pytest


# ════════════════════════════════════════════════════════════════════
# Task 1: WatchlistScoringConfig Tests
# ════════════════════════════════════════════════════════════════════


class TestWatchlistScoringConfigDefaults:
    """Test default configuration values."""

    def test_default_final_size(self):
        from backend.core.stock_selector import WatchlistScoringConfig

        config = WatchlistScoringConfig()
        assert config.final_size == 20

    def test_default_min_score(self):
        from backend.core.stock_selector import WatchlistScoringConfig

        config = WatchlistScoringConfig()
        assert config.min_score == 35

    def test_defaults_classmethod(self):
        from backend.core.stock_selector import WatchlistScoringConfig

        config = WatchlistScoringConfig.defaults()
        assert config.final_size == 20
        assert config.min_score == 35

    def test_frozen(self):
        from backend.core.stock_selector import WatchlistScoringConfig

        config = WatchlistScoringConfig()
        with pytest.raises(FrozenInstanceError):
            config.final_size = 99

    def test_custom_values(self):
        from backend.core.stock_selector import WatchlistScoringConfig

        config = WatchlistScoringConfig(final_size=10, min_score=40)
        assert config.final_size == 10
        assert config.min_score == 40


class TestWatchlistScoringConfigFromDatabase:
    """Test loading config from database."""

    def _make_row(self, name, value, data_type="integer"):
        row = MagicMock()
        row.parameter_name = name
        row.parameter_value = value
        row.data_type = data_type
        return row

    def test_from_database_full_load(self):
        from backend.core.stock_selector import WatchlistScoringConfig

        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            self._make_row("ws_final_size", "15"),
            self._make_row("ws_min_score", "35"),
        ]
        config = WatchlistScoringConfig.from_database(session)
        assert config.final_size == 15
        assert config.min_score == 35

    def test_from_database_partial_load(self):
        from backend.core.stock_selector import WatchlistScoringConfig

        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            self._make_row("ws_final_size", "30"),
        ]
        config = WatchlistScoringConfig.from_database(session)
        assert config.final_size == 30
        assert config.min_score == 35  # default

    def test_from_database_empty_result(self):
        from backend.core.stock_selector import WatchlistScoringConfig

        session = MagicMock()
        session.execute.return_value.fetchall.return_value = []
        config = WatchlistScoringConfig.from_database(session)
        assert config.final_size == 20
        assert config.min_score == 35

    def test_from_database_exception_returns_defaults(self):
        from backend.core.stock_selector import WatchlistScoringConfig

        session = MagicMock()
        session.execute.side_effect = Exception("DB error")
        config = WatchlistScoringConfig.from_database(session)
        assert config.final_size == 20
        assert config.min_score == 35

    def test_from_database_invalid_value_uses_default(self, caplog):
        from backend.core.stock_selector import WatchlistScoringConfig

        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            self._make_row("ws_final_size", "not_a_number"),
            self._make_row("ws_min_score", "40"),
        ]
        with caplog.at_level(logging.WARNING):
            config = WatchlistScoringConfig.from_database(session)
        assert config.final_size == 20  # default due to invalid
        assert config.min_score == 40
        assert "Invalid value" in caplog.text

    def test_from_database_unknown_param_ignored(self):
        from backend.core.stock_selector import WatchlistScoringConfig

        session = MagicMock()
        session.execute.return_value.fetchall.return_value = [
            self._make_row("ws_unknown_param", "999"),
        ]
        config = WatchlistScoringConfig.from_database(session)
        assert config.final_size == 20
        assert config.min_score == 35

    def test_module_defaults_exist(self):
        from backend.core.stock_selector import (
            DEFAULT_WS_FINAL_SIZE,
            DEFAULT_WS_MIN_SCORE,
        )

        assert DEFAULT_WS_FINAL_SIZE == 20
        assert DEFAULT_WS_MIN_SCORE == 35

    def test_db_param_map_exists(self):
        from backend.core.stock_selector import _WS_DB_PARAM_MAP

        assert "ws_final_size" in _WS_DB_PARAM_MAP
        assert "ws_min_score" in _WS_DB_PARAM_MAP


# ════════════════════════════════════════════════════════════════════
# Task 2: WatchlistEntry + WatchlistScorer Tests
# ════════════════════════════════════════════════════════════════════


def _make_rs(symbol, rs_score=20, is_excluded=False, exclusion_reason=None):
    from backend.core.stock_selector import RSResult

    return RSResult(
        symbol=symbol,
        rs_value=5.0,
        rs_score=rs_score,
        rs_rank=1,
        is_excluded=is_excluded,
        exclusion_reason=exclusion_reason,
    )


def _make_liq(symbol, liquidity_score=10, is_excluded=False, exclusion_reason=None):
    from backend.core.stock_selector import LiquidityResult

    return LiquidityResult(
        symbol=symbol,
        avg_daily_turnover_cr=100.0,
        liquidity_score=liquidity_score,
        is_excluded=is_excluded,
        exclusion_reason=exclusion_reason,
    )


def _make_atr(symbol, atr_volatility_score=10, is_excluded=False, exclusion_reason=None):
    from backend.core.stock_selector import ATRVolatilityResult

    return ATRVolatilityResult(
        symbol=symbol,
        atr_pct=1.5,
        atr_volatility_score=atr_volatility_score,
        is_excluded=is_excluded,
        exclusion_reason=exclusion_reason,
    )


def _make_mc(symbol, market_cap_score=5, category="large_cap", conf_adj=0, pos_pct=100, is_excluded=False, exclusion_reason=None):
    from backend.core.stock_selector import MarketCapResult

    return MarketCapResult(
        symbol=symbol,
        market_cap_cr=50000.0,
        market_cap_category=category,
        market_cap_score=market_cap_score,
        confidence_threshold_adjustment=conf_adj,
        position_size_pct=pos_pct,
        is_excluded=is_excluded,
        exclusion_reason=exclusion_reason,
    )


class TestWatchlistEntryDataclass:
    """Test WatchlistEntry frozen dataclass."""

    def test_create_entry(self):
        from backend.core.stock_selector import WatchlistEntry

        entry = WatchlistEntry(
            symbol="RELIANCE",
            rs_score=30,
            liquidity_score=15,
            atr_volatility_score=15,
            market_cap_score=5,
            market_cap_category="large_cap",
            confidence_threshold_adjustment=0,
            position_size_pct=100,
            composite_score=65,
            rank=1,
        )
        assert entry.symbol == "RELIANCE"
        assert entry.composite_score == 65
        assert entry.rank == 1

    def test_frozen(self):
        from backend.core.stock_selector import WatchlistEntry

        entry = WatchlistEntry(
            symbol="X", rs_score=0, liquidity_score=0, atr_volatility_score=0,
            market_cap_score=0, market_cap_category="mid_cap",
            confidence_threshold_adjustment=0, position_size_pct=100,
            composite_score=0, rank=1,
        )
        with pytest.raises(FrozenInstanceError):
            entry.rank = 99


class TestWatchlistScorerCompositeScore:
    """Test composite score calculation."""

    def test_composite_score_all_max(self):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        results = scorer.score_and_rank(
            rs_results=[_make_rs("RELIANCE", rs_score=30)],
            liquidity_results=[_make_liq("RELIANCE", liquidity_score=15)],
            atr_results=[_make_atr("RELIANCE", atr_volatility_score=15)],
            market_cap_results=[_make_mc("RELIANCE", market_cap_score=5)],
        )
        assert len(results) == 1
        assert results[0].composite_score == 65
        assert results[0].rank == 1

    def test_composite_score_with_mid_cap(self):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        results = scorer.score_and_rank(
            rs_results=[_make_rs("BRIGADE", rs_score=20)],
            liquidity_results=[_make_liq("BRIGADE", liquidity_score=10)],
            atr_results=[_make_atr("BRIGADE", atr_volatility_score=10)],
            market_cap_results=[_make_mc("BRIGADE", market_cap_score=0, category="mid_cap", conf_adj=5, pos_pct=80)],
        )
        assert len(results) == 1
        assert results[0].composite_score == 40
        assert results[0].market_cap_category == "mid_cap"
        assert results[0].confidence_threshold_adjustment == 5
        assert results[0].position_size_pct == 80

    def test_multiple_stocks_ranked_by_score(self):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 30), _make_rs("B", 20), _make_rs("C", 25)],
            liquidity_results=[_make_liq("A", 15), _make_liq("B", 10), _make_liq("C", 15)],
            atr_results=[_make_atr("A", 15), _make_atr("B", 10), _make_atr("C", 10)],
            market_cap_results=[_make_mc("A", 5), _make_mc("B", 0, "mid_cap", 5, 80), _make_mc("C", 5)],
        )
        assert len(results) == 3
        assert results[0].symbol == "A"
        assert results[0].rank == 1
        assert results[0].composite_score == 65
        assert results[1].symbol == "C"
        assert results[1].rank == 2
        assert results[1].composite_score == 55
        assert results[2].symbol == "B"
        assert results[2].rank == 3
        assert results[2].composite_score == 40


class TestWatchlistScorerExclusionFiltering:
    """Test that excluded stocks are filtered out."""

    def test_rs_excluded_stock_filtered(self):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 30), _make_rs("B", 20, is_excluded=True, exclusion_reason="RS_TOO_LOW")],
            liquidity_results=[_make_liq("A", 15), _make_liq("B", 10)],
            atr_results=[_make_atr("A", 15), _make_atr("B", 10)],
            market_cap_results=[_make_mc("A", 5), _make_mc("B", 0)],
        )
        assert len(results) == 1
        assert results[0].symbol == "A"

    def test_liquidity_excluded_stock_filtered(self):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 30)],
            liquidity_results=[_make_liq("A", 0, is_excluded=True, exclusion_reason="LIQUIDITY_TOO_LOW")],
            atr_results=[_make_atr("A", 15)],
            market_cap_results=[_make_mc("A", 5)],
        )
        assert len(results) == 0

    def test_market_cap_excluded_stock_filtered(self):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 30)],
            liquidity_results=[_make_liq("A", 15)],
            atr_results=[_make_atr("A", 15)],
            market_cap_results=[_make_mc("A", -100, "small_cap", is_excluded=True, exclusion_reason="SMALL_CAP_BLOCKED")],
        )
        assert len(results) == 0

    def test_atr_excluded_stock_filtered(self):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 30)],
            liquidity_results=[_make_liq("A", 15)],
            atr_results=[_make_atr("A", 0, is_excluded=True, exclusion_reason="VOLATILITY_TOO_LOW")],
            market_cap_results=[_make_mc("A", 5)],
        )
        assert len(results) == 0


class TestWatchlistScorerMinScoreFilter:
    """Test minimum score threshold filtering."""

    def test_below_min_score_excluded(self, caplog):
        from backend.core.stock_selector import WatchlistScorer, WatchlistScoringConfig

        config = WatchlistScoringConfig(final_size=20, min_score=50)
        scorer = WatchlistScorer(config=config)
        with caplog.at_level(logging.WARNING):
            results = scorer.score_and_rank(
                rs_results=[_make_rs("A", 20)],
                liquidity_results=[_make_liq("A", 10)],
                atr_results=[_make_atr("A", 5)],
                market_cap_results=[_make_mc("A", 0, "mid_cap")],
            )
        assert len(results) == 0
        assert "SCORE_BELOW_THRESHOLD" in caplog.text

    def test_at_min_score_included(self):
        from backend.core.stock_selector import WatchlistScorer, WatchlistScoringConfig

        config = WatchlistScoringConfig(final_size=20, min_score=35)
        scorer = WatchlistScorer(config=config)
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 20)],
            liquidity_results=[_make_liq("A", 10)],
            atr_results=[_make_atr("A", 5)],
            market_cap_results=[_make_mc("A", 0, "mid_cap")],
        )
        assert len(results) == 1
        assert results[0].composite_score == 35

    def test_above_min_score_included(self):
        from backend.core.stock_selector import WatchlistScorer, WatchlistScoringConfig

        config = WatchlistScoringConfig(final_size=20, min_score=30)
        scorer = WatchlistScorer(config=config)
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 20)],
            liquidity_results=[_make_liq("A", 10)],
            atr_results=[_make_atr("A", 5)],
            market_cap_results=[_make_mc("A", 0, "mid_cap")],
        )
        assert len(results) == 1
        assert results[0].composite_score == 35


class TestWatchlistScorerTopNSelection:
    """Test top N selection with final_size."""

    def test_top_n_limits_results(self):
        from backend.core.stock_selector import WatchlistScorer, WatchlistScoringConfig

        config = WatchlistScoringConfig(final_size=2, min_score=0)
        scorer = WatchlistScorer(config=config)
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 30), _make_rs("B", 25), _make_rs("C", 20)],
            liquidity_results=[_make_liq("A", 15), _make_liq("B", 15), _make_liq("C", 15)],
            atr_results=[_make_atr("A", 15), _make_atr("B", 15), _make_atr("C", 15)],
            market_cap_results=[_make_mc("A", 5), _make_mc("B", 5), _make_mc("C", 5)],
        )
        assert len(results) == 2
        assert results[0].symbol == "A"
        assert results[1].symbol == "B"

    def test_fewer_stocks_than_final_size(self):
        from backend.core.stock_selector import WatchlistScorer, WatchlistScoringConfig

        config = WatchlistScoringConfig(final_size=20, min_score=0)
        scorer = WatchlistScorer(config=config)
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 30)],
            liquidity_results=[_make_liq("A", 15)],
            atr_results=[_make_atr("A", 15)],
            market_cap_results=[_make_mc("A", 5)],
        )
        assert len(results) == 1


class TestWatchlistScorerTieBreaking:
    """Test tie-breaking rules: composite desc, then rs_score desc, then symbol asc."""

    def test_tie_broken_by_rs_score(self):
        from backend.core.stock_selector import WatchlistScorer, WatchlistScoringConfig

        config = WatchlistScoringConfig(final_size=20, min_score=0)
        scorer = WatchlistScorer(config=config)
        # Both get composite=40: A(20+10+10+0), B(25+10+5+0)
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 20), _make_rs("B", 25)],
            liquidity_results=[_make_liq("A", 10), _make_liq("B", 10)],
            atr_results=[_make_atr("A", 10), _make_atr("B", 5)],
            market_cap_results=[_make_mc("A", 0, "mid_cap"), _make_mc("B", 0, "mid_cap")],
        )
        assert len(results) == 2
        assert results[0].symbol == "B"  # higher RS score wins
        assert results[1].symbol == "A"

    def test_tie_broken_by_symbol_alphabetically(self):
        from backend.core.stock_selector import WatchlistScorer, WatchlistScoringConfig

        config = WatchlistScoringConfig(final_size=20, min_score=0)
        scorer = WatchlistScorer(config=config)
        # Both get same composite and same RS
        results = scorer.score_and_rank(
            rs_results=[_make_rs("ZSTOCK", 20), _make_rs("ASTOCK", 20)],
            liquidity_results=[_make_liq("ZSTOCK", 10), _make_liq("ASTOCK", 10)],
            atr_results=[_make_atr("ZSTOCK", 10), _make_atr("ASTOCK", 10)],
            market_cap_results=[_make_mc("ZSTOCK", 0, "mid_cap"), _make_mc("ASTOCK", 0, "mid_cap")],
        )
        assert len(results) == 2
        assert results[0].symbol == "ASTOCK"
        assert results[1].symbol == "ZSTOCK"


class TestWatchlistScorerEdgeCases:
    """Test edge cases."""

    def test_empty_results_from_all_engines(self, caplog):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        with caplog.at_level(logging.ERROR):
            results = scorer.score_and_rank(
                rs_results=[],
                liquidity_results=[],
                atr_results=[],
                market_cap_results=[],
            )
        assert len(results) == 0

    def test_stock_missing_from_one_engine(self):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        # A in all engines, B missing from ATR
        results = scorer.score_and_rank(
            rs_results=[_make_rs("A", 30), _make_rs("B", 25)],
            liquidity_results=[_make_liq("A", 15), _make_liq("B", 15)],
            atr_results=[_make_atr("A", 15)],  # B missing
            market_cap_results=[_make_mc("A", 5), _make_mc("B", 5)],
        )
        assert len(results) == 1
        assert results[0].symbol == "A"

    def test_all_stocks_excluded(self, caplog):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        with caplog.at_level(logging.ERROR):
            results = scorer.score_and_rank(
                rs_results=[_make_rs("A", 30, is_excluded=True)],
                liquidity_results=[_make_liq("A", 15)],
                atr_results=[_make_atr("A", 15)],
                market_cap_results=[_make_mc("A", 5)],
            )
        assert len(results) == 0

    def test_all_stocks_below_min_score(self, caplog):
        from backend.core.stock_selector import WatchlistScorer, WatchlistScoringConfig

        config = WatchlistScoringConfig(final_size=20, min_score=100)
        scorer = WatchlistScorer(config=config)
        with caplog.at_level(logging.ERROR):
            results = scorer.score_and_rank(
                rs_results=[_make_rs("A", 30)],
                liquidity_results=[_make_liq("A", 15)],
                atr_results=[_make_atr("A", 15)],
                market_cap_results=[_make_mc("A", 5)],
            )
        assert len(results) == 0

    def test_single_stock(self):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        results = scorer.score_and_rank(
            rs_results=[_make_rs("ONLY", 25)],
            liquidity_results=[_make_liq("ONLY", 15)],
            atr_results=[_make_atr("ONLY", 10)],
            market_cap_results=[_make_mc("ONLY", 5)],
        )
        assert len(results) == 1
        assert results[0].rank == 1
        assert results[0].composite_score == 55

    def test_default_config_used_when_none(self):
        from backend.core.stock_selector import WatchlistScorer

        scorer = WatchlistScorer()
        assert scorer.config.final_size == 20
        assert scorer.config.min_score == 35


# ════════════════════════════════════════════════════════════════════
# Task 3: DailyWatchlist ORM Model + save_daily_watchlist Tests
# ════════════════════════════════════════════════════════════════════


class TestDailyWatchlistModel:
    """Test DailyWatchlist ORM model column definitions."""

    def test_model_has_required_columns(self):
        from backend.models.watchlist import DailyWatchlist

        model = DailyWatchlist
        assert hasattr(model, "id")
        assert hasattr(model, "selection_date")
        assert hasattr(model, "symbol")
        assert hasattr(model, "rs_score")
        assert hasattr(model, "liquidity_score")
        assert hasattr(model, "atr_volatility_score")
        assert hasattr(model, "market_cap_score")
        assert hasattr(model, "market_cap_category")
        assert hasattr(model, "confidence_threshold_adjustment")
        assert hasattr(model, "position_size_pct")
        assert hasattr(model, "composite_score")
        assert hasattr(model, "rank")
        assert hasattr(model, "is_active")

    def test_tablename(self):
        from backend.models.watchlist import DailyWatchlist

        assert DailyWatchlist.__tablename__ == "daily_watchlist"

    def test_create_instance(self):
        from backend.models.watchlist import DailyWatchlist

        record = DailyWatchlist(
            selection_date=date(2026, 3, 11),
            symbol="RELIANCE",
            rs_score=30,
            liquidity_score=15,
            atr_volatility_score=15,
            market_cap_score=5,
            market_cap_category="large_cap",
            confidence_threshold_adjustment=0,
            position_size_pct=100,
            composite_score=65,
            rank=1,
        )
        assert record.symbol == "RELIANCE"
        assert record.composite_score == 65
        assert record.rank == 1
        assert record.is_active is None  # Not set explicitly, DB default applies


class TestSaveDailyWatchlist:
    """Test save_daily_watchlist function."""

    def test_save_adds_records(self):
        from backend.core.stock_selector import WatchlistEntry
        from backend.models.watchlist import save_daily_watchlist

        session = MagicMock()
        entries = [
            WatchlistEntry(
                symbol="RELIANCE", rs_score=30, liquidity_score=15,
                atr_volatility_score=15, market_cap_score=5,
                market_cap_category="large_cap",
                confidence_threshold_adjustment=0, position_size_pct=100,
                composite_score=65, rank=1,
            ),
            WatchlistEntry(
                symbol="HDFCBANK", rs_score=25, liquidity_score=15,
                atr_volatility_score=10, market_cap_score=5,
                market_cap_category="large_cap",
                confidence_threshold_adjustment=0, position_size_pct=100,
                composite_score=55, rank=2,
            ),
        ]
        save_daily_watchlist(session, entries, date(2026, 3, 11))
        assert session.execute.call_count == 2

    def test_save_empty_entries(self):
        from backend.models.watchlist import save_daily_watchlist

        session = MagicMock()
        save_daily_watchlist(session, [], date(2026, 3, 11))
        assert session.execute.call_count == 0

    def test_save_sets_correct_fields(self):
        from backend.core.stock_selector import WatchlistEntry
        from backend.models.watchlist import save_daily_watchlist

        session = MagicMock()
        entries = [
            WatchlistEntry(
                symbol="INFY", rs_score=20, liquidity_score=10,
                atr_volatility_score=10, market_cap_score=0,
                market_cap_category="mid_cap",
                confidence_threshold_adjustment=5, position_size_pct=80,
                composite_score=40, rank=1,
            ),
        ]
        save_daily_watchlist(session, entries, date(2026, 3, 11))
        # Verify upsert statement was executed (pg_insert with on_conflict_do_update)
        assert session.execute.call_count == 1
        stmt = session.execute.call_args[0][0]
        # Verify it's a PostgreSQL INSERT ... ON CONFLICT statement
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "INSERT INTO daily_watchlist" in compiled
        assert "ON CONFLICT" in compiled


# ════════════════════════════════════════════════════════════════════
# Task 4: Telegram Alert Formatter Tests
# ════════════════════════════════════════════════════════════════════


def _make_entry(symbol, composite, rank, category="large_cap"):
    from backend.core.stock_selector import WatchlistEntry

    return WatchlistEntry(
        symbol=symbol, rs_score=20, liquidity_score=10,
        atr_volatility_score=10, market_cap_score=5,
        market_cap_category=category,
        confidence_threshold_adjustment=0, position_size_pct=100,
        composite_score=composite, rank=rank,
    )


class TestFormatWatchlistAlert:
    """Test Telegram alert message formatting."""

    def test_normal_watchlist_format(self):
        from backend.core.stock_selector import format_watchlist_alert

        entries = [
            _make_entry("RELIANCE", 65, 1),
            _make_entry("HDFCBANK", 60, 2),
            _make_entry("INFY", 55, 3, "mid_cap"),
            _make_entry("TCS", 50, 4),
            _make_entry("ICICIBANK", 45, 5),
            _make_entry("SBIN", 40, 6),
        ]
        msg = format_watchlist_alert(entries, date(2026, 3, 11))
        assert "2026-03-11" in msg
        assert "6 stocks" in msg
        assert "RELIANCE" in msg
        assert "HDFCBANK" in msg
        assert "INFY" in msg
        assert "TCS" in msg
        assert "ICICIBANK" in msg
        assert "65" in msg  # top score
        assert "40" in msg  # bottom score (range)
        assert "\U0001f4ca" in msg  # 📊 emoji
        assert "\U0001f3c6" in msg  # 🏆 emoji

    def test_empty_watchlist_format(self):
        from backend.core.stock_selector import format_watchlist_alert

        msg = format_watchlist_alert([], date(2026, 3, 11))
        assert "No stocks qualified" in msg
        assert "2026-03-11" in msg
        assert "\u26a0\ufe0f" in msg  # ⚠️ emoji

    def test_single_stock_format(self):
        from backend.core.stock_selector import format_watchlist_alert

        entries = [_make_entry("ONLY", 55, 1)]
        msg = format_watchlist_alert(entries, date(2026, 3, 11))
        assert "1 stock" in msg
        assert "1 stocks" not in msg  # singular grammar
        assert "ONLY" in msg

    def test_exactly_five_stocks(self):
        from backend.core.stock_selector import format_watchlist_alert

        entries = [_make_entry(f"S{i}", 60 - i * 5, i) for i in range(1, 6)]
        msg = format_watchlist_alert(entries, date(2026, 3, 11))
        assert "5 stocks" in msg
        assert "S1" in msg
        assert "S5" in msg

    def test_top_5_highlighted(self):
        from backend.core.stock_selector import format_watchlist_alert

        entries = [_make_entry(f"STOCK{i}", 70 - i * 2, i) for i in range(1, 8)]
        msg = format_watchlist_alert(entries, date(2026, 3, 11))
        # Top 5 should appear in the highlighted section
        assert "STOCK1" in msg
        assert "STOCK5" in msg

    def test_market_cap_category_shown(self):
        from backend.core.stock_selector import format_watchlist_alert

        entries = [_make_entry("MIDCAP", 50, 1, "mid_cap")]
        msg = format_watchlist_alert(entries, date(2026, 3, 11))
        assert "Mid Cap" in msg or "mid_cap" in msg
