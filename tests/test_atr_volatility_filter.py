"""Tests for ATR% volatility filter engine (Story 7.3)."""

import logging
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest


# ═══════════════════════════════════════════════════════════════════════
# Task 1: ATRVolatilityConfig
# ═══════════════════════════════════════════════════════════════════════


class TestATRVolatilityConfigDefaults:
    """Test ATRVolatilityConfig default values and construction."""

    def test_defaults_period_days(self):
        from backend.core.stock_selector import ATRVolatilityConfig
        config = ATRVolatilityConfig.defaults()
        assert config.period_days == 14

    def test_defaults_min_pct(self):
        from backend.core.stock_selector import ATRVolatilityConfig
        config = ATRVolatilityConfig.defaults()
        assert config.min_pct == 0.5

    def test_defaults_max_pct(self):
        from backend.core.stock_selector import ATRVolatilityConfig
        config = ATRVolatilityConfig.defaults()
        assert config.max_pct == 5.0

    def test_defaults_scoring_thresholds(self):
        from backend.core.stock_selector import ATRVolatilityConfig
        config = ATRVolatilityConfig.defaults()
        assert config.scoring_thresholds == (("high", 1.5), ("medium", 1.0), ("low", 0.5))

    def test_defaults_scoring_points(self):
        from backend.core.stock_selector import ATRVolatilityConfig
        config = ATRVolatilityConfig.defaults()
        assert config.scoring_points == (("high", 15), ("medium", 10), ("low", 5))

    def test_frozen(self):
        from backend.core.stock_selector import ATRVolatilityConfig
        config = ATRVolatilityConfig.defaults()
        with pytest.raises(AttributeError):
            config.period_days = 20

    def test_custom_values(self):
        from backend.core.stock_selector import ATRVolatilityConfig
        config = ATRVolatilityConfig(
            period_days=20,
            min_pct=1.0,
            max_pct=8.0,
            scoring_thresholds=(("high", 3.0), ("medium", 2.0), ("low", 1.0)),
            scoring_points=(("high", 20), ("medium", 15), ("low", 10)),
        )
        assert config.period_days == 20
        assert config.min_pct == 1.0
        assert config.max_pct == 8.0


class TestATRVolatilityConfigFromDatabase:
    """Test ATRVolatilityConfig.from_database() loading."""

    def test_loads_all_params(self):
        from backend.core.stock_selector import ATRVolatilityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="atr_vol_period_days", parameter_value="20", data_type="int"),
            MagicMock(parameter_name="atr_vol_min_pct", parameter_value="0.8", data_type="float"),
            MagicMock(parameter_name="atr_vol_max_pct", parameter_value="7.0", data_type="float"),
            MagicMock(parameter_name="atr_vol_scoring_thresholds",
                      parameter_value='{"high": 2.0, "medium": 1.5, "low": 0.8}', data_type="json"),
            MagicMock(parameter_name="atr_vol_scoring_points",
                      parameter_value='{"high": 20, "medium": 12, "low": 8}', data_type="json"),
        ]

        config = ATRVolatilityConfig.from_database(mock_session)
        assert config.period_days == 20
        assert config.min_pct == 0.8
        assert config.max_pct == 7.0
        assert config.scoring_thresholds == (("high", 2.0), ("medium", 1.5), ("low", 0.8))
        assert config.scoring_points == (("high", 20), ("medium", 12), ("low", 8))

    def test_empty_result_returns_defaults(self):
        from backend.core.stock_selector import ATRVolatilityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []

        config = ATRVolatilityConfig.from_database(mock_session)
        assert config.period_days == 14
        assert config.min_pct == 0.5

    def test_db_error_returns_defaults(self):
        from backend.core.stock_selector import ATRVolatilityConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB connection error")

        config = ATRVolatilityConfig.from_database(mock_session)
        assert config.period_days == 14

    def test_partial_result_uses_defaults_for_missing(self):
        from backend.core.stock_selector import ATRVolatilityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="atr_vol_period_days", parameter_value="10", data_type="int"),
        ]

        config = ATRVolatilityConfig.from_database(mock_session)
        assert config.period_days == 10
        assert config.min_pct == 0.5
        assert config.max_pct == 5.0
        assert config.scoring_thresholds == (("high", 1.5), ("medium", 1.0), ("low", 0.5))

    def test_unknown_db_param_ignored(self):
        from backend.core.stock_selector import ATRVolatilityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="atr_vol_period_days", parameter_value="14", data_type="int"),
            MagicMock(parameter_name="atr_vol_unknown_future_param", parameter_value="42", data_type="int"),
        ]

        config = ATRVolatilityConfig.from_database(mock_session)
        assert config.period_days == 14

    def test_invalid_json_uses_default(self, caplog):
        from backend.core.stock_selector import ATRVolatilityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="atr_vol_period_days", parameter_value="10", data_type="int"),
            MagicMock(parameter_name="atr_vol_scoring_thresholds", parameter_value="NOT_VALID_JSON", data_type="json"),
        ]

        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            config = ATRVolatilityConfig.from_database(mock_session)
        assert config.period_days == 10
        assert config.scoring_thresholds == (("high", 1.5), ("medium", 1.0), ("low", 0.5))
        assert any("Invalid value" in r.message for r in caplog.records)


# ═══════════════════════════════════════════════════════════════════════
# Task 2: ATR% Volatility Calculation and Scoring Engine
# ═══════════════════════════════════════════════════════════════════════


class TestATRVolatilityResult:
    """Test ATRVolatilityResult frozen dataclass."""

    def test_creation(self):
        from backend.core.stock_selector import ATRVolatilityResult
        result = ATRVolatilityResult(
            symbol="RELIANCE",
            atr_pct=1.8,
            atr_volatility_score=15,
            is_excluded=False,
            exclusion_reason=None,
        )
        assert result.symbol == "RELIANCE"
        assert result.atr_pct == 1.8
        assert result.atr_volatility_score == 15
        assert result.is_excluded is False

    def test_frozen(self):
        from backend.core.stock_selector import ATRVolatilityResult
        result = ATRVolatilityResult(symbol="X", atr_pct=1.0,
                                     atr_volatility_score=10, is_excluded=False,
                                     exclusion_reason=None)
        with pytest.raises(AttributeError):
            result.atr_volatility_score = 99


class TestScoreATRVolatility:
    """Test score_atr_volatility() — scoring based on thresholds."""

    def test_high_volatility(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        assert filt.score_atr_volatility(2.0) == 15

    def test_medium_volatility(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        assert filt.score_atr_volatility(1.2) == 10

    def test_low_volatility(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        assert filt.score_atr_volatility(0.7) == 5

    def test_below_threshold_zero_points(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        assert filt.score_atr_volatility(0.3) == 0

    def test_boundary_exactly_1_5_goes_lower(self):
        """ATR% exactly at 1.5% goes to medium bucket (strict >)."""
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        assert filt.score_atr_volatility(1.5) == 10

    def test_boundary_exactly_1_0_goes_lower(self):
        """ATR% exactly at 1.0% goes to low bucket (strict >)."""
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        assert filt.score_atr_volatility(1.0) == 5

    def test_boundary_exactly_0_5_goes_zero(self):
        """ATR% exactly at 0.5% gets 0 points (strict >)."""
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        assert filt.score_atr_volatility(0.5) == 0

    def test_just_above_1_5(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        assert filt.score_atr_volatility(1.51) == 15

    def test_just_above_1_0(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        assert filt.score_atr_volatility(1.01) == 10

    def test_just_above_0_5(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        assert filt.score_atr_volatility(0.51) == 5

    def test_custom_scoring_config(self):
        """Custom thresholds and points from DB affect scoring."""
        from backend.core.stock_selector import ATRVolatilityConfig, ATRVolatilityFilter
        config = ATRVolatilityConfig(
            scoring_thresholds=(("high", 3.0), ("medium", 2.0), ("low", 1.0)),
            scoring_points=(("high", 20), ("medium", 12), ("low", 8)),
        )
        filt = ATRVolatilityFilter(config=config)
        assert filt.score_atr_volatility(3.5) == 20   # > 3.0 → high
        assert filt.score_atr_volatility(2.5) == 12   # > 2.0 → medium
        assert filt.score_atr_volatility(1.5) == 8    # > 1.0 → low
        assert filt.score_atr_volatility(0.8) == 0    # <= 1.0 → 0


# Helper: generate realistic OHLCV data for ATR calculation
def _make_ohlcv(n: int, base_price: float = 1000.0, volatility: float = 0.02):
    """Generate n days of OHLCV data with given volatility (ATR/price ratio)."""
    import random
    random.seed(42)
    highs, lows, closes = [], [], []
    price = base_price
    for _ in range(n):
        daily_range = price * volatility
        high = price + daily_range / 2
        low = price - daily_range / 2
        close = price + random.uniform(-daily_range / 4, daily_range / 4)
        highs.append(high)
        lows.append(low)
        closes.append(close)
        price = close
    return highs, lows, closes


class TestEvaluateStockATRVolatility:
    """Test evaluate_stock() — full pipeline for single stock."""

    def test_normal_volatility_stock(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        # 20 days of data with ~2% volatility → ATR% should be around 2%
        highs, lows, closes = _make_ohlcv(20, base_price=1000.0, volatility=0.02)
        result = filt.evaluate_stock("RELIANCE", highs, lows, closes)
        assert result.symbol == "RELIANCE"
        assert result.atr_pct is not None
        assert result.atr_pct > 0.5
        assert result.is_excluded is False
        assert result.exclusion_reason is None
        assert result.atr_volatility_score > 0

    def test_low_volatility_stock_excluded(self, caplog):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        # 20 days with ~0.1% volatility — very dead stock
        highs, lows, closes = _make_ohlcv(20, base_price=1000.0, volatility=0.001)
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = filt.evaluate_stock("DEADSTOCK", highs, lows, closes)
        assert result.is_excluded is True
        assert result.exclusion_reason == "VOLATILITY_TOO_LOW"
        assert result.atr_volatility_score == 0
        assert any("DEADSTOCK" in r.message and "below min" in r.message for r in caplog.records)

    def test_extreme_volatility_stock_excluded(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        # 20 days with ~10% volatility — penny stock madness
        highs, lows, closes = _make_ohlcv(20, base_price=50.0, volatility=0.10)
        result = filt.evaluate_stock("PENNYSTOCK", highs, lows, closes)
        assert result.is_excluded is True
        assert result.exclusion_reason == "VOLATILITY_TOO_HIGH"
        assert result.atr_volatility_score == 0

    def test_insufficient_data(self, caplog):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        # Only 5 data points, need 15 (period=14 + 1)
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = filt.evaluate_stock("SHORT", [100, 101, 102, 103, 104],
                                          [99, 100, 101, 102, 103],
                                          [100, 100.5, 101, 101.5, 102])
        assert result.is_excluded is True
        assert result.exclusion_reason == "ATR_DATA_INSUFFICIENT"
        assert any("SHORT" in r.message for r in caplog.records)

    def test_empty_data(self, caplog):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = filt.evaluate_stock("EMPTY", [], [], [])
        assert result.is_excluded is True
        assert result.exclusion_reason == "ATR_DATA_INSUFFICIENT"

    def test_zero_close_price(self, caplog):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        # 20 days of data but last close price is 0
        highs, lows, closes = _make_ohlcv(20, base_price=1000.0, volatility=0.02)
        closes[-1] = 0.0
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = filt.evaluate_stock("ZEROCLZ", highs, lows, closes)
        assert result.is_excluded is True
        assert result.exclusion_reason == "ATR_CALCULATION_ERROR"

    def test_atr_pct_at_exactly_min_excluded(self):
        """ATR% exactly at min_pct should be excluded (strict > convention, <= means excluded)."""
        from backend.core.stock_selector import ATRVolatilityConfig, ATRVolatilityFilter
        config = ATRVolatilityConfig(min_pct=1.0, max_pct=10.0,
                                      scoring_thresholds=(("high", 3.0),),
                                      scoring_points=(("high", 15),))
        filt = ATRVolatilityFilter(config=config)
        highs, lows, closes = _make_ohlcv(20, base_price=1000.0, volatility=0.02)
        # Mock ATRCalculator to return exact ATR that produces ATR% = 1.0 (boundary)
        with patch.object(filt._atr_calculator, "calculate_atr", return_value=[10.0]):
            with patch.object(filt._atr_calculator, "calculate_atr_pct", return_value=1.0):
                result = filt.evaluate_stock("BOUNDARY", highs, lows, closes)
        assert result.atr_pct == 1.0
        assert result.is_excluded is True
        assert result.exclusion_reason == "VOLATILITY_TOO_LOW"

    def test_atr_pct_at_exactly_max_not_excluded(self):
        """ATR% exactly at max_pct should NOT be excluded — only > max is excluded."""
        from backend.core.stock_selector import ATRVolatilityConfig, ATRVolatilityFilter
        config = ATRVolatilityConfig(min_pct=0.5, max_pct=5.0)
        filt = ATRVolatilityFilter(config=config)
        highs, lows, closes = _make_ohlcv(20, base_price=100.0, volatility=0.05)
        # Mock ATRCalculator to return exact ATR that produces ATR% = 5.0 (boundary)
        with patch.object(filt._atr_calculator, "calculate_atr", return_value=[5.0]):
            with patch.object(filt._atr_calculator, "calculate_atr_pct", return_value=5.0):
                result = filt.evaluate_stock("EDGEMAX", highs, lows, closes)
        assert result.atr_pct == 5.0
        assert result.is_excluded is False
        assert result.exclusion_reason is None

    def test_negative_close_price(self, caplog):
        """Negative close price should be excluded with ATR_CALCULATION_ERROR (AC#6)."""
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        highs, lows, closes = _make_ohlcv(20, base_price=1000.0, volatility=0.02)
        closes[-1] = -10.0
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = filt.evaluate_stock("NEGCLZ", highs, lows, closes)
        assert result.is_excluded is True
        assert result.exclusion_reason == "ATR_CALCULATION_ERROR"
        assert result.atr_pct is None


class TestFilterBatchATRVolatility:
    """Test filter_batch() — multi-stock processing."""

    def test_batch_processes_all_stocks(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        h1, l1, c1 = _make_ohlcv(20, 1000.0, 0.02)  # ~2% ATR
        h2, l2, c2 = _make_ohlcv(20, 1000.0, 0.001)  # ~0.1% ATR (excluded)
        stock_data = {
            "VOLATILE": (h1, l1, c1),
            "DEAD": (h2, l2, c2),
        }
        results = filt.filter_batch(stock_data)
        assert len(results) == 2
        volatile = next(r for r in results if r.symbol == "VOLATILE")
        dead = next(r for r in results if r.symbol == "DEAD")
        assert volatile.is_excluded is False
        assert dead.is_excluded is True

    def test_batch_empty_dict(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        results = filt.filter_batch({})
        assert results == []

    def test_batch_skips_bad_stock_processes_rest(self, caplog):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        h1, l1, c1 = _make_ohlcv(20, 1000.0, 0.02)
        stock_data = {
            "GOOD": (h1, l1, c1),
            "BAD": ([100], [99], [100]),  # insufficient data
        }
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            results = filt.filter_batch(stock_data)
        assert len(results) == 2
        good = next(r for r in results if r.symbol == "GOOD")
        bad = next(r for r in results if r.symbol == "BAD")
        assert good.is_excluded is False
        assert bad.is_excluded is True

    def test_batch_unexpected_error_continues(self, caplog):
        """If evaluate_stock raises unexpected error, batch continues with remaining stocks."""
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        h1, l1, c1 = _make_ohlcv(20, 1000.0, 0.02)
        stock_data = {
            "GOOD": (h1, l1, c1),
            "CRASH": (h1, l1, c1),  # valid data, but we'll mock evaluate_stock to raise
        }
        original_evaluate = filt.evaluate_stock

        def patched_evaluate(symbol, highs, lows, closes):
            if symbol == "CRASH":
                raise RuntimeError("Simulated unexpected failure")
            return original_evaluate(symbol, highs, lows, closes)

        with patch.object(filt, "evaluate_stock", side_effect=patched_evaluate):
            with caplog.at_level(logging.ERROR, logger="backend.core.stock_selector"):
                results = filt.filter_batch(stock_data)
        assert len(results) == 2
        good = next(r for r in results if r.symbol == "GOOD")
        crash = next(r for r in results if r.symbol == "CRASH")
        assert good.is_excluded is False
        assert crash.is_excluded is True
        assert crash.exclusion_reason == "ATR_CALCULATION_ERROR"

    def test_batch_all_excluded(self):
        from backend.core.stock_selector import ATRVolatilityFilter
        filt = ATRVolatilityFilter()
        h1, l1, c1 = _make_ohlcv(20, 1000.0, 0.001)
        h2, l2, c2 = _make_ohlcv(20, 500.0, 0.001)
        stock_data = {
            "A": (h1, l1, c1),
            "B": (h2, l2, c2),
        }
        results = filt.filter_batch(stock_data)
        assert len(results) == 2
        assert all(r.is_excluded is True for r in results)


# ═══════════════════════════════════════════════════════════════════════
# Task 3: StockSelectionLog ORM model extension
# ═══════════════════════════════════════════════════════════════════════


class TestStockSelectionLogATRColumns:
    """Test StockSelectionLog model has ATR volatility columns."""

    def test_model_has_atr_pct(self):
        from backend.models.stock_selection import StockSelectionLog
        record = StockSelectionLog(
            symbol="RELIANCE",
            selection_date=date(2026, 3, 11),
            atr_pct=Decimal("1.8000"),
            atr_volatility_score=15,
        )
        assert record.atr_pct == Decimal("1.8000")
        assert record.atr_volatility_score == 15

    def test_model_atr_pct_nullable(self):
        from backend.models.stock_selection import StockSelectionLog
        record = StockSelectionLog(
            symbol="TEST",
            selection_date=date(2026, 3, 11),
            atr_volatility_score=0,
        )
        assert record.atr_pct is None
        assert record.atr_volatility_score == 0


class TestLogATRVolatilityResults:
    """Test log_atr_volatility_results() function."""

    def test_inserts_new_rows_when_no_existing(self):
        from backend.core.stock_selector import ATRVolatilityResult
        from backend.models.stock_selection import log_atr_volatility_results

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []
        results = [
            ATRVolatilityResult(symbol="A", atr_pct=1.8, atr_volatility_score=15,
                                is_excluded=False, exclusion_reason=None),
            ATRVolatilityResult(symbol="B", atr_pct=0.3, atr_volatility_score=0,
                                is_excluded=True, exclusion_reason="VOLATILITY_TOO_LOW"),
        ]
        log_atr_volatility_results(mock_session, results, date(2026, 3, 11))
        assert mock_session.add.call_count == 2

    def test_updates_existing_rows(self):
        from backend.core.stock_selector import ATRVolatilityResult
        from backend.models.stock_selection import StockSelectionLog, log_atr_volatility_results

        existing_record = StockSelectionLog(
            symbol="A",
            selection_date=date(2026, 3, 11),
            rs_value=Decimal("2.86"),
            rs_score=20,
        )
        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [existing_record]

        results = [
            ATRVolatilityResult(symbol="A", atr_pct=1.8, atr_volatility_score=15,
                                is_excluded=False, exclusion_reason=None),
        ]
        log_atr_volatility_results(mock_session, results, date(2026, 3, 11))
        assert mock_session.add.call_count == 0
        assert existing_record.atr_pct == 1.8
        assert existing_record.atr_volatility_score == 15
        assert existing_record.is_excluded is False
        assert existing_record.exclusion_reason is None

    def test_updates_existing_row_exclusion_fields(self):
        from backend.core.stock_selector import ATRVolatilityResult
        from backend.models.stock_selection import StockSelectionLog, log_atr_volatility_results

        existing_record = StockSelectionLog(
            symbol="LOW",
            selection_date=date(2026, 3, 11),
            is_excluded=False,
            exclusion_reason=None,
        )
        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [existing_record]

        results = [
            ATRVolatilityResult(symbol="LOW", atr_pct=0.2, atr_volatility_score=0,
                                is_excluded=True, exclusion_reason="VOLATILITY_TOO_LOW"),
        ]
        log_atr_volatility_results(mock_session, results, date(2026, 3, 11))
        assert existing_record.is_excluded is True
        assert existing_record.exclusion_reason == "VOLATILITY_TOO_LOW"

    def test_empty_results(self):
        from backend.models.stock_selection import log_atr_volatility_results

        mock_session = MagicMock()
        log_atr_volatility_results(mock_session, [], date(2026, 3, 11))
        assert mock_session.add.call_count == 0

    def test_inserts_correct_field_values(self):
        from backend.core.stock_selector import ATRVolatilityResult
        from backend.models.stock_selection import StockSelectionLog, log_atr_volatility_results

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []

        results = [
            ATRVolatilityResult(symbol="RELIANCE", atr_pct=1.8,
                                atr_volatility_score=15, is_excluded=False, exclusion_reason=None),
        ]
        log_atr_volatility_results(mock_session, results, date(2026, 3, 11))
        added = mock_session.add.call_args[0][0]
        assert isinstance(added, StockSelectionLog)
        assert added.symbol == "RELIANCE"
        assert added.selection_date == date(2026, 3, 11)
        assert added.atr_pct == 1.8
        assert added.atr_volatility_score == 15
        assert added.is_excluded is False
