"""Tests for Market Cap classification engine (Story 7.4)."""

import logging
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest


# ═══════════════════════════════════════════════════════════════════════
# Task 1: MarketCapConfig
# ═══════════════════════════════════════════════════════════════════════


class TestMarketCapConfigDefaults:
    """Test MarketCapConfig default values and construction."""

    def test_defaults_large_cap_threshold(self):
        from backend.core.stock_selector import MarketCapConfig
        config = MarketCapConfig.defaults()
        assert config.large_cap_threshold_cr == 20000.0

    def test_defaults_mid_cap_threshold(self):
        from backend.core.stock_selector import MarketCapConfig
        config = MarketCapConfig.defaults()
        assert config.mid_cap_threshold_cr == 5000.0

    def test_defaults_scoring_points(self):
        from backend.core.stock_selector import MarketCapConfig
        config = MarketCapConfig.defaults()
        assert config.scoring_points == (("large_cap", 5), ("mid_cap", 0), ("small_cap", -100))

    def test_defaults_allow_small_cap(self):
        from backend.core.stock_selector import MarketCapConfig
        config = MarketCapConfig.defaults()
        assert config.allow_small_cap is False

    def test_frozen(self):
        from backend.core.stock_selector import MarketCapConfig
        config = MarketCapConfig.defaults()
        with pytest.raises(AttributeError):
            config.large_cap_threshold_cr = 30000.0

    def test_custom_values(self):
        from backend.core.stock_selector import MarketCapConfig
        config = MarketCapConfig(
            large_cap_threshold_cr=30000.0,
            mid_cap_threshold_cr=8000.0,
            scoring_points=(("large_cap", 10), ("mid_cap", 5), ("small_cap", -50)),
            allow_small_cap=True,
        )
        assert config.large_cap_threshold_cr == 30000.0
        assert config.mid_cap_threshold_cr == 8000.0
        assert config.allow_small_cap is True


class TestMarketCapConfigFromDatabase:
    """Test MarketCapConfig.from_database() loading."""

    def test_loads_all_params(self):
        from backend.core.stock_selector import MarketCapConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="mc_large_cap_threshold_cr", parameter_value="30000.0", data_type="float"),
            MagicMock(parameter_name="mc_mid_cap_threshold_cr", parameter_value="8000.0", data_type="float"),
            MagicMock(parameter_name="mc_scoring_points",
                      parameter_value='{"large_cap": 10, "mid_cap": 5, "small_cap": -50}', data_type="json"),
            MagicMock(parameter_name="mc_allow_small_cap", parameter_value="true", data_type="boolean"),
        ]
        config = MarketCapConfig.from_database(mock_session)
        assert config.large_cap_threshold_cr == 30000.0
        assert config.mid_cap_threshold_cr == 8000.0
        assert config.scoring_points == (("large_cap", 10), ("mid_cap", 5), ("small_cap", -50))
        assert config.allow_small_cap is True

    def test_db_error_returns_defaults(self):
        from backend.core.stock_selector import MarketCapConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        config = MarketCapConfig.from_database(mock_session)
        assert config == MarketCapConfig.defaults()

    def test_empty_result_returns_defaults(self):
        from backend.core.stock_selector import MarketCapConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = MarketCapConfig.from_database(mock_session)
        assert config == MarketCapConfig.defaults()

    def test_partial_params_uses_defaults_for_missing(self):
        from backend.core.stock_selector import MarketCapConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="mc_large_cap_threshold_cr", parameter_value="25000.0", data_type="float"),
        ]
        config = MarketCapConfig.from_database(mock_session)
        assert config.large_cap_threshold_cr == 25000.0
        assert config.mid_cap_threshold_cr == 5000.0  # default
        assert config.allow_small_cap is False  # default

    def test_invalid_json_uses_default(self, caplog):
        from backend.core.stock_selector import MarketCapConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="mc_scoring_points", parameter_value="not valid json", data_type="json"),
        ]
        with caplog.at_level(logging.WARNING):
            config = MarketCapConfig.from_database(mock_session)
        assert config.scoring_points == MarketCapConfig.defaults().scoring_points
        assert "Invalid value for market cap config param" in caplog.text

    def test_invalid_float_uses_default(self, caplog):
        from backend.core.stock_selector import MarketCapConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="mc_large_cap_threshold_cr", parameter_value="not_a_number", data_type="float"),
        ]
        with caplog.at_level(logging.WARNING):
            config = MarketCapConfig.from_database(mock_session)
        assert config.large_cap_threshold_cr == 20000.0
        assert "Invalid value for market cap config param" in caplog.text

    def test_allow_small_cap_false_string(self):
        from backend.core.stock_selector import MarketCapConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="mc_allow_small_cap", parameter_value="false", data_type="boolean"),
        ]
        config = MarketCapConfig.from_database(mock_session)
        assert config.allow_small_cap is False

    def test_null_boolean_value_uses_default(self, caplog):
        from backend.core.stock_selector import MarketCapConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="mc_allow_small_cap", parameter_value=None, data_type="boolean"),
        ]
        with caplog.at_level(logging.WARNING):
            config = MarketCapConfig.from_database(mock_session)
        assert config.allow_small_cap is False  # default
        assert "Invalid value for market cap config param" in caplog.text

    def test_unknown_param_ignored(self):
        from backend.core.stock_selector import MarketCapConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="mc_unknown_param", parameter_value="123", data_type="int"),
        ]
        config = MarketCapConfig.from_database(mock_session)
        assert config == MarketCapConfig.defaults()


# ═══════════════════════════════════════════════════════════════════════
# Task 2: MarketCapClassifier
# ═══════════════════════════════════════════════════════════════════════


class TestMarketCapClassifierClassification:
    """Test stock classification by market cap thresholds."""

    def test_large_cap_above_threshold(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("RELIANCE", 1650000.0)
        assert result.market_cap_category == "large_cap"
        assert result.is_excluded is False

    def test_large_cap_well_above_threshold(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("TCS", 50000.0)
        assert result.market_cap_category == "large_cap"

    def test_mid_cap_in_range(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("BRIGADE", 15000.0)
        assert result.market_cap_category == "mid_cap"
        assert result.is_excluded is False

    def test_small_cap_below_mid_threshold(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("SMALLFIRM", 2000.0)
        assert result.market_cap_category == "small_cap"

    def test_small_cap_blocked_by_default(self, caplog):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        with caplog.at_level(logging.WARNING):
            result = classifier.classify_stock("SMALLFIRM", 2000.0)
        assert result.is_excluded is True
        assert result.exclusion_reason == "SMALL_CAP_BLOCKED"
        assert "SMALL_CAP_BLOCKED" in caplog.text

    def test_small_cap_allowed_when_configured(self):
        from backend.core.stock_selector import MarketCapClassifier, MarketCapConfig
        config = MarketCapConfig(allow_small_cap=True)
        classifier = MarketCapClassifier(config=config)
        result = classifier.classify_stock("SMALLFIRM", 2000.0)
        assert result.market_cap_category == "small_cap"
        assert result.is_excluded is False
        assert result.exclusion_reason is None

    # Boundary tests
    def test_exactly_at_large_threshold_is_mid_cap(self):
        """Strict > for large threshold: exactly 20000 Cr is Mid Cap."""
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("BOUNDARY", 20000.0)
        assert result.market_cap_category == "mid_cap"

    def test_just_above_large_threshold_is_large_cap(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("BOUNDARY", 20000.01)
        assert result.market_cap_category == "large_cap"

    def test_exactly_at_mid_threshold_is_mid_cap(self):
        """Inclusive >= for mid threshold: exactly 5000 Cr is Mid Cap."""
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("BOUNDARY", 5000.0)
        assert result.market_cap_category == "mid_cap"

    def test_just_below_mid_threshold_is_small_cap(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("BOUNDARY", 4999.99)
        assert result.market_cap_category == "small_cap"


class TestMarketCapClassifierScoring:
    """Test scoring adjustment points per category."""

    def test_large_cap_score(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("RELIANCE", 1650000.0)
        assert result.market_cap_score == 5

    def test_mid_cap_score(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("BRIGADE", 15000.0)
        assert result.market_cap_score == 0

    def test_small_cap_score_blocked(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("SMALLFIRM", 2000.0)
        assert result.market_cap_score == -100

    def test_small_cap_score_allowed(self):
        from backend.core.stock_selector import MarketCapClassifier, MarketCapConfig
        config = MarketCapConfig(allow_small_cap=True)
        classifier = MarketCapClassifier(config=config)
        result = classifier.classify_stock("SMALLFIRM", 2000.0)
        assert result.market_cap_score == -100  # Still penalized

    def test_custom_scoring_points(self):
        from backend.core.stock_selector import MarketCapClassifier, MarketCapConfig
        config = MarketCapConfig(
            scoring_points=(("large_cap", 10), ("mid_cap", 5), ("small_cap", -50)),
            allow_small_cap=True,
        )
        classifier = MarketCapClassifier(config=config)

        large = classifier.classify_stock("L", 50000.0)
        mid = classifier.classify_stock("M", 10000.0)
        small = classifier.classify_stock("S", 1000.0)

        assert large.market_cap_score == 10
        assert mid.market_cap_score == 5
        assert small.market_cap_score == -50


class TestMarketCapClassifierMetadata:
    """Test confidence threshold and position size metadata fields."""

    def test_large_cap_metadata(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("RELIANCE", 1650000.0)
        assert result.confidence_threshold_adjustment == 0
        assert result.position_size_pct == 100

    def test_mid_cap_metadata(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("BRIGADE", 15000.0)
        assert result.confidence_threshold_adjustment == 5
        assert result.position_size_pct == 80

    def test_small_cap_metadata(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("SMALLFIRM", 2000.0)
        assert result.confidence_threshold_adjustment == 0
        assert result.position_size_pct == 0


class TestMarketCapClassifierErrorHandling:
    """Test error handling for invalid market cap data."""

    def test_none_market_cap_defaults_to_mid(self, caplog):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        with caplog.at_level(logging.WARNING):
            result = classifier.classify_stock("UNKNOWN", None)
        assert result.market_cap_category == "mid_cap"
        assert result.market_cap_cr is None
        assert result.is_excluded is False
        assert "MARKET_CAP_DATA_UNAVAILABLE" in caplog.text

    def test_zero_market_cap_defaults_to_mid(self, caplog):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        with caplog.at_level(logging.WARNING):
            result = classifier.classify_stock("ZERO", 0.0)
        assert result.market_cap_category == "mid_cap"
        assert result.market_cap_cr is None

    def test_negative_market_cap_defaults_to_mid(self, caplog):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        with caplog.at_level(logging.WARNING):
            result = classifier.classify_stock("NEGATIVE", -500.0)
        assert result.market_cap_category == "mid_cap"
        assert result.market_cap_cr is None

    def test_none_market_cap_score_is_zero(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        result = classifier.classify_stock("UNKNOWN", None)
        assert result.market_cap_score == 0  # mid_cap score


class TestMarketCapClassifierBatch:
    """Test batch classification."""

    def test_empty_batch(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        results = classifier.classify_batch({})
        assert results == []

    def test_single_stock_batch(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        results = classifier.classify_batch({"RELIANCE": 1650000.0})
        assert len(results) == 1
        assert results[0].symbol == "RELIANCE"
        assert results[0].market_cap_category == "large_cap"

    def test_mixed_categories_batch(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        stock_data = {
            "RELIANCE": 1650000.0,
            "BRIGADE": 15000.0,
            "SMALLFIRM": 2000.0,
            "UNKNOWN": None,
        }
        results = classifier.classify_batch(stock_data)
        assert len(results) == 4

        by_symbol = {r.symbol: r for r in results}
        assert by_symbol["RELIANCE"].market_cap_category == "large_cap"
        assert by_symbol["BRIGADE"].market_cap_category == "mid_cap"
        assert by_symbol["SMALLFIRM"].market_cap_category == "small_cap"
        assert by_symbol["SMALLFIRM"].is_excluded is True
        assert by_symbol["UNKNOWN"].market_cap_category == "mid_cap"

    def test_all_small_cap_all_excluded(self):
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        stock_data = {"A": 1000.0, "B": 2000.0, "C": 3000.0}
        results = classifier.classify_batch(stock_data)
        assert all(r.is_excluded for r in results)
        assert all(r.exclusion_reason == "SMALL_CAP_BLOCKED" for r in results)

    def test_batch_per_stock_error_handling(self, caplog):
        """Unexpected error in one stock shouldn't crash the batch."""
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        # Use a normal batch — errors are handled via None check, no exceptions expected
        stock_data = {"GOOD": 50000.0, "BAD": None, "ALSO_GOOD": 10000.0}
        with caplog.at_level(logging.WARNING):
            results = classifier.classify_batch(stock_data)
        assert len(results) == 3
        by_symbol = {r.symbol: r for r in results}
        assert by_symbol["GOOD"].market_cap_category == "large_cap"
        assert by_symbol["BAD"].market_cap_category == "mid_cap"
        assert by_symbol["ALSO_GOOD"].market_cap_category == "mid_cap"

    def test_batch_unexpected_exception_continues(self, caplog):
        """Unexpected exception in classify_stock triggers fallback to mid_cap."""
        from backend.core.stock_selector import MarketCapClassifier
        classifier = MarketCapClassifier()
        original_classify = classifier.classify_stock

        call_count = 0

        def exploding_classify(symbol, market_cap_cr):
            nonlocal call_count
            call_count += 1
            if symbol == "EXPLODE":
                raise RuntimeError("Unexpected error")
            return original_classify(symbol, market_cap_cr)

        with patch.object(classifier, "classify_stock", side_effect=exploding_classify):
            results = classifier.classify_batch({"OK": 50000.0, "EXPLODE": 10000.0, "ALSO_OK": 15000.0})

        assert len(results) == 3
        by_symbol = {r.symbol: r for r in results}
        assert by_symbol["OK"].market_cap_category == "large_cap"
        assert by_symbol["EXPLODE"].market_cap_category == "mid_cap"  # fallback
        assert by_symbol["EXPLODE"].market_cap_cr is None
        assert by_symbol["ALSO_OK"].market_cap_category == "mid_cap"


# ═══════════════════════════════════════════════════════════════════════
# Task 3: StockSelectionLog ORM + log_market_cap_results
# ═══════════════════════════════════════════════════════════════════════


class TestStockSelectionLogMarketCapColumns:
    """Test that StockSelectionLog has market cap columns."""

    def test_market_cap_cr_column_exists(self):
        from backend.models.stock_selection import StockSelectionLog
        log = StockSelectionLog(symbol="TEST", selection_date=date(2026, 3, 11))
        log.market_cap_cr = Decimal("50000.00")
        assert log.market_cap_cr == Decimal("50000.00")

    def test_market_cap_category_column_exists(self):
        from backend.models.stock_selection import StockSelectionLog
        log = StockSelectionLog(symbol="TEST", selection_date=date(2026, 3, 11))
        log.market_cap_category = "large_cap"
        assert log.market_cap_category == "large_cap"

    def test_market_cap_score_column_exists(self):
        from backend.models.stock_selection import StockSelectionLog
        log = StockSelectionLog(symbol="TEST", selection_date=date(2026, 3, 11))
        log.market_cap_score = 5
        assert log.market_cap_score == 5

    def test_market_cap_score_default_on_explicit_set(self):
        from backend.models.stock_selection import StockSelectionLog
        log = StockSelectionLog(symbol="TEST", selection_date=date(2026, 3, 11), market_cap_score=0)
        assert log.market_cap_score == 0


class TestLogMarketCapResults:
    """Test log_market_cap_results function."""

    def _make_result(self, symbol="TEST", market_cap_cr=50000.0, category="large_cap",
                     score=5, is_excluded=False, exclusion_reason=None):
        from backend.core.stock_selector import MarketCapResult
        return MarketCapResult(
            symbol=symbol,
            market_cap_cr=market_cap_cr,
            market_cap_category=category,
            market_cap_score=score,
            confidence_threshold_adjustment=0,
            position_size_pct=100,
            is_excluded=is_excluded,
            exclusion_reason=exclusion_reason,
        )

    def test_inserts_new_row_when_no_existing(self):
        from backend.models.stock_selection import log_market_cap_results

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []

        results = [self._make_result("RELIANCE", 1650000.0, "large_cap", 5)]
        log_market_cap_results(mock_session, results, date(2026, 3, 11))
        mock_session.add.assert_called_once()

    def test_updates_existing_row(self):
        from backend.models.stock_selection import StockSelectionLog, log_market_cap_results

        existing_row = StockSelectionLog(
            symbol="RELIANCE",
            selection_date=date(2026, 3, 11),
            rs_value=Decimal("5.0"),
            rs_score=30,
        )

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [existing_row]

        results = [self._make_result("RELIANCE", 1650000.0, "large_cap", 5)]
        log_market_cap_results(mock_session, results, date(2026, 3, 11))

        assert existing_row.market_cap_cr == 1650000.0
        assert existing_row.market_cap_category == "large_cap"
        assert existing_row.market_cap_score == 5
        assert existing_row.is_excluded is False
        assert existing_row.exclusion_reason is None
        mock_session.add.assert_not_called()

    def test_updates_excluded_fields(self):
        from backend.models.stock_selection import StockSelectionLog, log_market_cap_results

        existing_row = StockSelectionLog(
            symbol="SMALL",
            selection_date=date(2026, 3, 11),
        )

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [existing_row]

        results = [self._make_result("SMALL", 2000.0, "small_cap", -100, True, "SMALL_CAP_BLOCKED")]
        log_market_cap_results(mock_session, results, date(2026, 3, 11))

        assert existing_row.is_excluded is True
        assert existing_row.exclusion_reason == "SMALL_CAP_BLOCKED"

    def test_empty_results_no_op(self):
        from backend.models.stock_selection import log_market_cap_results

        mock_session = MagicMock()
        log_market_cap_results(mock_session, [], date(2026, 3, 11))
        mock_session.add.assert_not_called()

    def test_multiple_results_batch(self):
        from backend.models.stock_selection import StockSelectionLog, log_market_cap_results

        existing_row = StockSelectionLog(
            symbol="RELIANCE",
            selection_date=date(2026, 3, 11),
        )

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = [existing_row]

        results = [
            self._make_result("RELIANCE", 1650000.0, "large_cap", 5),
            self._make_result("NEWSTOCK", 15000.0, "mid_cap", 0),
        ]
        log_market_cap_results(mock_session, results, date(2026, 3, 11))

        # RELIANCE updated, NEWSTOCK inserted
        assert existing_row.market_cap_cr == 1650000.0
        mock_session.add.assert_called_once()

    def test_none_market_cap_logged(self):
        from backend.models.stock_selection import log_market_cap_results

        mock_session = MagicMock()
        mock_session.query.return_value.filter.return_value.all.return_value = []

        results = [self._make_result("UNKNOWN", None, "mid_cap", 0)]
        log_market_cap_results(mock_session, results, date(2026, 3, 11))
        mock_session.add.assert_called_once()
