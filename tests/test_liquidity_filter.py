"""Tests for liquidity filter engine (Story 7.2)."""

import logging
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest


# ═══════════════════════════════════════════════════════════════════════
# Task 1: LiquidityConfig
# ═══════════════════════════════════════════════════════════════════════


class TestLiquidityConfigDefaults:
    """Test LiquidityConfig default values and construction."""

    def test_defaults_lookback_days(self):
        from backend.core.stock_selector import LiquidityConfig
        config = LiquidityConfig.defaults()
        assert config.lookback_days == 5

    def test_defaults_min_turnover_cr(self):
        from backend.core.stock_selector import LiquidityConfig
        config = LiquidityConfig.defaults()
        assert config.min_turnover_cr == 50.0

    def test_defaults_scoring_thresholds(self):
        from backend.core.stock_selector import LiquidityConfig
        config = LiquidityConfig.defaults()
        assert config.scoring_thresholds == (("high", 100.0), ("medium", 50.0))

    def test_defaults_scoring_points(self):
        from backend.core.stock_selector import LiquidityConfig
        config = LiquidityConfig.defaults()
        assert config.scoring_points == (("high", 15), ("medium", 10))

    def test_frozen(self):
        from backend.core.stock_selector import LiquidityConfig
        config = LiquidityConfig.defaults()
        with pytest.raises(AttributeError):
            config.lookback_days = 10

    def test_custom_values(self):
        from backend.core.stock_selector import LiquidityConfig
        config = LiquidityConfig(
            lookback_days=10,
            min_turnover_cr=100.0,
            scoring_thresholds=(("high", 200.0), ("medium", 100.0)),
            scoring_points=(("high", 20), ("medium", 15)),
        )
        assert config.lookback_days == 10
        assert config.min_turnover_cr == 100.0


class TestLiquidityConfigFromDatabase:
    """Test LiquidityConfig.from_database() loading."""

    def test_loads_all_params(self):
        from backend.core.stock_selector import LiquidityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="liq_lookback_days", parameter_value="7", data_type="int"),
            MagicMock(parameter_name="liq_min_turnover_cr", parameter_value="75.0", data_type="float"),
            MagicMock(parameter_name="liq_scoring_thresholds",
                      parameter_value='{"high": 150.0, "medium": 75.0}', data_type="json"),
            MagicMock(parameter_name="liq_scoring_points",
                      parameter_value='{"high": 20, "medium": 12}', data_type="json"),
        ]

        config = LiquidityConfig.from_database(mock_session)
        assert config.lookback_days == 7
        assert config.min_turnover_cr == 75.0
        assert config.scoring_thresholds == (("high", 150.0), ("medium", 75.0))
        assert config.scoring_points == (("high", 20), ("medium", 12))

    def test_empty_result_returns_defaults(self):
        from backend.core.stock_selector import LiquidityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []

        config = LiquidityConfig.from_database(mock_session)
        assert config.lookback_days == 5
        assert config.min_turnover_cr == 50.0

    def test_db_error_returns_defaults(self):
        from backend.core.stock_selector import LiquidityConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB connection error")

        config = LiquidityConfig.from_database(mock_session)
        assert config.lookback_days == 5

    def test_partial_result_uses_defaults_for_missing(self):
        from backend.core.stock_selector import LiquidityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="liq_lookback_days", parameter_value="8", data_type="int"),
        ]

        config = LiquidityConfig.from_database(mock_session)
        assert config.lookback_days == 8
        assert config.min_turnover_cr == 50.0
        assert config.scoring_thresholds == (("high", 100.0), ("medium", 50.0))

    def test_unknown_db_param_ignored(self):
        from backend.core.stock_selector import LiquidityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="liq_lookback_days", parameter_value="5", data_type="int"),
            MagicMock(parameter_name="liq_unknown_future_param", parameter_value="42", data_type="int"),
        ]

        config = LiquidityConfig.from_database(mock_session)
        assert config.lookback_days == 5

    def test_invalid_json_uses_default(self, caplog):
        from backend.core.stock_selector import LiquidityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="liq_lookback_days", parameter_value="7", data_type="int"),
            MagicMock(parameter_name="liq_scoring_thresholds", parameter_value="NOT_VALID_JSON", data_type="json"),
        ]

        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            config = LiquidityConfig.from_database(mock_session)
        assert config.lookback_days == 7
        assert config.scoring_thresholds == (("high", 100.0), ("medium", 50.0))
        assert any("Invalid value" in r.message for r in caplog.records)


# ═══════════════════════════════════════════════════════════════════════
# Task 2: Liquidity Calculation and Scoring Engine
# ═══════════════════════════════════════════════════════════════════════


class TestLiquidityResult:
    """Test LiquidityResult frozen dataclass."""

    def test_creation(self):
        from backend.core.stock_selector import LiquidityResult
        result = LiquidityResult(
            symbol="RELIANCE",
            avg_daily_turnover_cr=120.5,
            liquidity_score=15,
            is_excluded=False,
            exclusion_reason=None,
        )
        assert result.symbol == "RELIANCE"
        assert result.avg_daily_turnover_cr == 120.5
        assert result.liquidity_score == 15
        assert result.is_excluded is False

    def test_frozen(self):
        from backend.core.stock_selector import LiquidityResult
        result = LiquidityResult(symbol="X", avg_daily_turnover_cr=10.0,
                                 liquidity_score=0, is_excluded=True,
                                 exclusion_reason="LIQUIDITY_TOO_LOW")
        with pytest.raises(AttributeError):
            result.liquidity_score = 99


class TestCalculateDailyTurnover:
    """Test calculate_daily_turnover() helper."""

    def test_basic_turnover(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        # 2500 * 5_000_000 / 1_00_00_000 = 1250.0 Cr
        turnover = filt.calculate_daily_turnover(2500.0, 5_000_000)
        assert turnover == pytest.approx(1250.0)

    def test_small_stock_turnover(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        # 15.0 * 100_000 / 1_00_00_000 = 0.15 Cr
        turnover = filt.calculate_daily_turnover(15.0, 100_000)
        assert turnover == pytest.approx(0.15)

    def test_zero_volume(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        turnover = filt.calculate_daily_turnover(2500.0, 0)
        assert turnover == pytest.approx(0.0)

    def test_zero_price(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        turnover = filt.calculate_daily_turnover(0.0, 5_000_000)
        assert turnover == pytest.approx(0.0)


class TestCalculateAvgTurnover:
    """Test calculate_avg_turnover() helper."""

    def test_basic_average(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        avg = filt.calculate_avg_turnover([100.0, 120.0, 80.0])
        assert avg == pytest.approx(100.0)

    def test_single_value(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        avg = filt.calculate_avg_turnover([50.0])
        assert avg == pytest.approx(50.0)

    def test_empty_list_returns_none(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        assert filt.calculate_avg_turnover([]) is None


class TestScoreLiquidity:
    """Test score_liquidity() — scoring based on thresholds."""

    def test_high_liquidity(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        assert filt.score_liquidity(150.0) == 15

    def test_medium_liquidity(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        assert filt.score_liquidity(75.0) == 10

    def test_below_threshold_zero_points(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        assert filt.score_liquidity(30.0) == 0

    def test_boundary_exactly_100_goes_lower(self):
        """Turnover exactly at 100.0 Cr goes to medium bucket (strict >)."""
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        assert filt.score_liquidity(100.0) == 10

    def test_boundary_exactly_50_goes_lower(self):
        """Turnover exactly at 50.0 Cr gets 0 points (strict >)."""
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        assert filt.score_liquidity(50.0) == 0

    def test_just_above_100(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        assert filt.score_liquidity(100.01) == 15

    def test_just_above_50(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        assert filt.score_liquidity(50.01) == 10

    def test_custom_scoring_config(self):
        """Custom thresholds and points from DB affect scoring."""
        from backend.core.stock_selector import LiquidityConfig, LiquidityFilter
        config = LiquidityConfig(
            scoring_thresholds=(("high", 200.0), ("medium", 100.0)),
            scoring_points=(("high", 20), ("medium", 12)),
        )
        filt = LiquidityFilter(config=config)
        assert filt.score_liquidity(250.0) == 20   # > 200.0 → high
        assert filt.score_liquidity(150.0) == 12   # > 100.0 → medium
        assert filt.score_liquidity(80.0) == 0     # <= 100.0 → 0


class TestEvaluateStockLiquidity:
    """Test evaluate_stock() — full pipeline for single stock."""

    def test_high_liquidity_stock(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        # 2500 * 5M / 1Cr = 1250 Cr each day
        close_prices = [2500.0, 2520.0, 2510.0, 2530.0, 2540.0]
        volumes = [5_000_000, 4_800_000, 5_200_000, 4_900_000, 5_100_000]
        result = filt.evaluate_stock("RELIANCE", close_prices, volumes)
        assert result.symbol == "RELIANCE"
        assert result.avg_daily_turnover_cr is not None
        assert result.avg_daily_turnover_cr > 100.0
        assert result.liquidity_score == 15
        assert result.is_excluded is False
        assert result.exclusion_reason is None

    def test_low_liquidity_stock_excluded(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        # 15 * 100K / 1Cr = 0.15 Cr each day — way below 50 Cr
        close_prices = [15.0, 15.5, 14.8, 15.2, 15.0]
        volumes = [100_000, 90_000, 110_000, 95_000, 105_000]
        result = filt.evaluate_stock("SMALLCO", close_prices, volumes)
        assert result.is_excluded is True
        assert result.exclusion_reason == "LIQUIDITY_TOO_LOW"
        assert result.liquidity_score == 0

    def test_empty_close_prices(self, caplog):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = filt.evaluate_stock("BAD", [], [100_000])
        assert result.is_excluded is True
        assert result.exclusion_reason == "TURNOVER_DATA_INCOMPLETE"
        assert any("BAD" in r.message for r in caplog.records)

    def test_empty_volumes(self, caplog):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = filt.evaluate_stock("BAD", [100.0], [])
        assert result.is_excluded is True
        assert result.exclusion_reason == "VOLUME_DATA_UNAVAILABLE"

    def test_both_empty_returns_volume_unavailable(self, caplog):
        """When both prices and volumes are empty, volumes check triggers first."""
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = filt.evaluate_stock("EMPTY", [], [])
        assert result.is_excluded is True
        assert result.exclusion_reason == "VOLUME_DATA_UNAVAILABLE"

    def test_mismatched_lengths(self, caplog):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = filt.evaluate_stock("MISMATCH", [100.0, 110.0], [5_000_000])
        assert result.is_excluded is True
        assert result.exclusion_reason == "TURNOVER_DATA_INCOMPLETE"
        assert any("MISMATCH" in r.message for r in caplog.records)

    def test_all_zero_volumes(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        result = filt.evaluate_stock("DEAD", [100.0, 110.0, 105.0], [0, 0, 0])
        assert result.avg_daily_turnover_cr == pytest.approx(0.0)
        assert result.is_excluded is True
        assert result.exclusion_reason == "LIQUIDITY_TOO_LOW"

    def test_negative_close_price_skipped(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        # One negative price day gets skipped, others counted
        # Day 1: -10 * 1M → skipped
        # Day 2: 2500 * 5M / 1Cr = 1250 Cr
        # Day 3: 2600 * 4M / 1Cr = 1040 Cr
        # avg = (1250 + 1040) / 2 = 1145 Cr
        result = filt.evaluate_stock("MIXED", [-10.0, 2500.0, 2600.0], [1_000_000, 5_000_000, 4_000_000])
        assert result.avg_daily_turnover_cr is not None
        assert result.avg_daily_turnover_cr > 100.0
        assert result.is_excluded is False

    def test_all_negative_prices_excluded(self, caplog):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = filt.evaluate_stock("ALLNEG", [-10.0, -20.0], [1_000_000, 2_000_000])
        assert result.is_excluded is True
        assert result.exclusion_reason == "TURNOVER_DATA_INCOMPLETE"

    def test_single_data_point_valid(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        # 2000 * 3M / 1Cr = 600 Cr — above threshold
        result = filt.evaluate_stock("SINGLE", [2000.0], [3_000_000])
        assert result.avg_daily_turnover_cr == pytest.approx(600.0)
        assert result.is_excluded is False
        assert result.liquidity_score == 15


class TestFilterBatch:
    """Test filter_batch() — multi-stock processing."""

    def test_batch_processes_all_stocks(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        stock_data = {
            "LIQUID": ([2500.0, 2500.0], [5_000_000, 5_000_000]),
            "ILLIQUID": ([15.0, 15.0], [100_000, 100_000]),
        }
        results = filt.filter_batch(stock_data)
        assert len(results) == 2
        liquid = next(r for r in results if r.symbol == "LIQUID")
        illiquid = next(r for r in results if r.symbol == "ILLIQUID")
        assert liquid.is_excluded is False
        assert illiquid.is_excluded is True

    def test_batch_empty_dict(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        results = filt.filter_batch({})
        assert results == []

    def test_batch_skips_bad_stock_processes_rest(self, caplog):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        stock_data = {
            "GOOD": ([2500.0, 2500.0], [5_000_000, 5_000_000]),
            "BAD": ([100.0], []),  # mismatched
        }
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            results = filt.filter_batch(stock_data)
        assert len(results) == 2
        good = next(r for r in results if r.symbol == "GOOD")
        bad = next(r for r in results if r.symbol == "BAD")
        assert good.is_excluded is False
        assert bad.is_excluded is True

    def test_batch_all_excluded(self):
        from backend.core.stock_selector import LiquidityFilter
        filt = LiquidityFilter()
        stock_data = {
            "A": ([15.0, 15.0], [100_000, 100_000]),
            "B": ([10.0, 10.0], [50_000, 50_000]),
        }
        results = filt.filter_batch(stock_data)
        assert len(results) == 2
        assert all(r.is_excluded is True for r in results)


# ═══════════════════════════════════════════════════════════════════════
# Task 3: StockSelectionLog ORM model extension
# ═══════════════════════════════════════════════════════════════════════


class TestStockSelectionLogLiquidityColumns:
    """Test StockSelectionLog model has liquidity columns."""

    def test_model_has_liquidity_turnover_cr(self):
        from backend.models.stock_selection import StockSelectionLog
        record = StockSelectionLog(
            symbol="RELIANCE",
            selection_date=date(2026, 3, 11),
            liquidity_turnover_cr=Decimal("120.5000"),
            liquidity_score=15,
        )
        assert record.liquidity_turnover_cr == Decimal("120.5000")
        assert record.liquidity_score == 15

    def test_model_liquidity_turnover_nullable(self):
        from backend.models.stock_selection import StockSelectionLog
        record = StockSelectionLog(
            symbol="TEST",
            selection_date=date(2026, 3, 11),
            liquidity_score=0,
        )
        assert record.liquidity_turnover_cr is None
        assert record.liquidity_score == 0


class TestLogLiquidityResults:
    """Test log_liquidity_results() function."""

    def test_inserts_new_rows_when_no_existing(self):
        from backend.core.stock_selector import LiquidityResult
        from backend.models.stock_selection import log_liquidity_results

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []
        results = [
            LiquidityResult(symbol="A", avg_daily_turnover_cr=120.0, liquidity_score=15,
                            is_excluded=False, exclusion_reason=None),
            LiquidityResult(symbol="B", avg_daily_turnover_cr=30.0, liquidity_score=0,
                            is_excluded=True, exclusion_reason="LIQUIDITY_TOO_LOW"),
        ]
        log_liquidity_results(mock_session, results, date(2026, 3, 11))
        assert mock_session.add.call_count == 2

    def test_updates_existing_rows(self):
        from backend.core.stock_selector import LiquidityResult
        from backend.models.stock_selection import StockSelectionLog, log_liquidity_results

        existing_record = StockSelectionLog(
            symbol="A",
            selection_date=date(2026, 3, 11),
            rs_value=Decimal("2.86"),
            rs_score=20,
        )
        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [existing_record]

        results = [
            LiquidityResult(symbol="A", avg_daily_turnover_cr=120.0, liquidity_score=15,
                            is_excluded=False, exclusion_reason=None),
        ]
        log_liquidity_results(mock_session, results, date(2026, 3, 11))
        # Should update existing, not add new
        assert mock_session.add.call_count == 0
        assert existing_record.liquidity_turnover_cr == 120.0
        assert existing_record.liquidity_score == 15
        assert existing_record.is_excluded is False
        assert existing_record.exclusion_reason is None

    def test_updates_existing_row_exclusion_fields(self):
        """Update path must also set is_excluded and exclusion_reason (F2)."""
        from backend.core.stock_selector import LiquidityResult
        from backend.models.stock_selection import StockSelectionLog, log_liquidity_results

        existing_record = StockSelectionLog(
            symbol="LOW",
            selection_date=date(2026, 3, 11),
            rs_value=Decimal("1.0"),
            rs_score=10,
            is_excluded=False,
            exclusion_reason=None,
        )
        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [existing_record]

        results = [
            LiquidityResult(symbol="LOW", avg_daily_turnover_cr=5.0, liquidity_score=0,
                            is_excluded=True, exclusion_reason="LIQUIDITY_TOO_LOW"),
        ]
        log_liquidity_results(mock_session, results, date(2026, 3, 11))
        assert existing_record.is_excluded is True
        assert existing_record.exclusion_reason == "LIQUIDITY_TOO_LOW"

    def test_empty_results(self):
        from backend.models.stock_selection import log_liquidity_results

        mock_session = MagicMock()
        log_liquidity_results(mock_session, [], date(2026, 3, 11))
        assert mock_session.add.call_count == 0
        assert mock_session.query.call_count == 0

    def test_inserts_correct_field_values(self):
        from backend.core.stock_selector import LiquidityResult
        from backend.models.stock_selection import StockSelectionLog, log_liquidity_results

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []

        results = [
            LiquidityResult(symbol="RELIANCE", avg_daily_turnover_cr=120.5,
                            liquidity_score=15, is_excluded=False, exclusion_reason=None),
        ]
        log_liquidity_results(mock_session, results, date(2026, 3, 11))
        added = mock_session.add.call_args[0][0]
        assert isinstance(added, StockSelectionLog)
        assert added.symbol == "RELIANCE"
        assert added.selection_date == date(2026, 3, 11)
        assert added.liquidity_turnover_cr == 120.5
        assert added.liquidity_score == 15
        assert added.is_excluded is False
