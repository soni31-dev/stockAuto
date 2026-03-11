"""Tests for relative strength calculation engine (Story 7.1)."""

import json
import logging
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest


# ─── Test Helpers ───────────────────────────────────────────────────────

SAMPLE_STOCK_PRICES = [100.0, 102.0, 104.0, 106.0, 108.0]  # +8%
SAMPLE_NIFTY_PRICES = [1000.0, 1010.0, 1020.0, 1030.0, 1050.0]  # +5%


# ═══════════════════════════════════════════════════════════════════════
# Task 1: RSConfig
# ═══════════════════════════════════════════════════════════════════════

class TestRSConfigDefaults:
    """Test RSConfig default values and construction."""

    def test_defaults_lookback_days(self):
        from backend.core.stock_selector import RSConfig
        config = RSConfig.defaults()
        assert config.lookback_days == 5

    def test_defaults_exclude_threshold(self):
        from backend.core.stock_selector import RSConfig
        config = RSConfig.defaults()
        assert config.exclude_threshold == -5.0

    def test_defaults_scoring_thresholds(self):
        from backend.core.stock_selector import RSConfig
        config = RSConfig.defaults()
        assert config.scoring_thresholds == (("high", 5.0), ("medium", 3.0), ("low", 1.0))

    def test_defaults_scoring_points(self):
        from backend.core.stock_selector import RSConfig
        config = RSConfig.defaults()
        assert config.scoring_points == (("high", 30), ("medium", 25), ("low", 20), ("minimal", 10))

    def test_frozen(self):
        from backend.core.stock_selector import RSConfig
        config = RSConfig.defaults()
        with pytest.raises(AttributeError):
            config.lookback_days = 10

    def test_custom_values(self):
        from backend.core.stock_selector import RSConfig
        config = RSConfig(
            lookback_days=10,
            exclude_threshold=-10.0,
            scoring_thresholds=(("high", 8.0), ("medium", 5.0), ("low", 2.0)),
            scoring_points=(("high", 40), ("medium", 30), ("low", 20), ("minimal", 10)),
        )
        assert config.lookback_days == 10
        assert config.exclude_threshold == -10.0


class TestRSConfigFromDatabase:
    """Test RSConfig.from_database() loading."""

    def test_loads_all_params(self):
        from backend.core.stock_selector import RSConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="rs_lookback_days", parameter_value="7", data_type="int"),
            MagicMock(parameter_name="rs_exclude_threshold", parameter_value="-8.0", data_type="float"),
            MagicMock(parameter_name="rs_scoring_thresholds",
                      parameter_value='{"high": 6.0, "medium": 4.0, "low": 2.0}', data_type="json"),
            MagicMock(parameter_name="rs_scoring_points",
                      parameter_value='{"high": 35, "medium": 28, "low": 18, "minimal": 8}', data_type="json"),
        ]

        config = RSConfig.from_database(mock_session)
        assert config.lookback_days == 7
        assert config.exclude_threshold == -8.0
        assert config.scoring_thresholds == (("high", 6.0), ("medium", 4.0), ("low", 2.0))
        assert config.scoring_points == (("high", 35), ("medium", 28), ("low", 18), ("minimal", 8))

    def test_empty_result_returns_defaults(self):
        from backend.core.stock_selector import RSConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []

        config = RSConfig.from_database(mock_session)
        assert config.lookback_days == 5
        assert config.exclude_threshold == -5.0

    def test_db_error_returns_defaults(self):
        from backend.core.stock_selector import RSConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB connection error")

        config = RSConfig.from_database(mock_session)
        assert config.lookback_days == 5

    def test_partial_result_uses_defaults_for_missing(self):
        from backend.core.stock_selector import RSConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="rs_lookback_days", parameter_value="8", data_type="int"),
        ]

        config = RSConfig.from_database(mock_session)
        assert config.lookback_days == 8
        assert config.exclude_threshold == -5.0
        assert config.scoring_thresholds == (("high", 5.0), ("medium", 3.0), ("low", 1.0))

    def test_unknown_db_param_ignored(self):
        from backend.core.stock_selector import RSConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="rs_lookback_days", parameter_value="5", data_type="int"),
            MagicMock(parameter_name="rs_unknown_future_param", parameter_value="42", data_type="int"),
        ]

        config = RSConfig.from_database(mock_session)
        assert config.lookback_days == 5

    def test_invalid_json_uses_default(self, caplog):
        from backend.core.stock_selector import RSConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="rs_lookback_days", parameter_value="7", data_type="int"),
            MagicMock(parameter_name="rs_scoring_thresholds", parameter_value="NOT_VALID_JSON", data_type="json"),
        ]

        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            config = RSConfig.from_database(mock_session)
        assert config.lookback_days == 7
        assert config.scoring_thresholds == (("high", 5.0), ("medium", 3.0), ("low", 1.0))
        assert any("Invalid value" in r.message for r in caplog.records)


# ═══════════════════════════════════════════════════════════════════════
# Task 2: RS Calculation and Scoring Engine
# ═══════════════════════════════════════════════════════════════════════

class TestRSResult:
    """Test RSResult frozen dataclass."""

    def test_creation(self):
        from backend.core.stock_selector import RSResult
        result = RSResult(
            symbol="RELIANCE",
            rs_value=2.86,
            rs_score=20,
            rs_rank=1,
            is_excluded=False,
            exclusion_reason=None,
        )
        assert result.symbol == "RELIANCE"
        assert result.rs_value == 2.86
        assert result.rs_score == 20
        assert result.rs_rank == 1
        assert result.is_excluded is False

    def test_frozen(self):
        from backend.core.stock_selector import RSResult
        result = RSResult(symbol="X", rs_value=1.0, rs_score=10, rs_rank=1,
                          is_excluded=False, exclusion_reason=None)
        with pytest.raises(AttributeError):
            result.rs_score = 99


class TestCalculateReturn:
    """Test calculate_return() helper."""

    def test_positive_return(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        ret = calc.calculate_return([100.0, 108.0])
        assert ret == pytest.approx(0.08)

    def test_negative_return(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        ret = calc.calculate_return([100.0, 92.0])
        assert ret == pytest.approx(-0.08)

    def test_zero_return(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        ret = calc.calculate_return([100.0, 100.0])
        assert ret == pytest.approx(0.0)

    def test_uses_first_and_last_only(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        ret = calc.calculate_return([100.0, 50.0, 200.0, 108.0])
        assert ret == pytest.approx(0.08)

    def test_single_price_returns_none(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.calculate_return([100.0]) is None

    def test_empty_prices_returns_none(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.calculate_return([]) is None

    def test_zero_first_price_returns_none(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.calculate_return([0.0, 100.0]) is None

    def test_negative_first_price_returns_none(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.calculate_return([-10.0, 100.0]) is None


class TestCalculateRS:
    """Test calculate_rs() — PRD ratio-based formula."""

    def test_prd_example(self):
        """Stock +8%, Nifty +5% => RS = +2.86%."""
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        rs = calc.calculate_rs(0.08, 0.05)
        assert rs == pytest.approx(2.857, abs=0.01)

    def test_stock_outperforms(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        rs = calc.calculate_rs(0.10, 0.02)
        assert rs > 0

    def test_stock_underperforms(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        rs = calc.calculate_rs(0.02, 0.10)
        assert rs < 0

    def test_equal_returns_zero_rs(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        rs = calc.calculate_rs(0.05, 0.05)
        assert rs == pytest.approx(0.0)

    def test_nifty_flat_rs_equals_stock_return(self):
        """When Nifty return is 0, RS = stock_return."""
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        rs = calc.calculate_rs(0.08, 0.0)
        assert rs == pytest.approx(8.0)

    def test_nifty_return_minus_100_raises(self):
        """Guard against division by zero when 1 + nifty_return <= 0."""
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        with pytest.raises(ValueError):
            calc.calculate_rs(0.05, -1.0)

    def test_nifty_return_below_minus_100_raises(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        with pytest.raises(ValueError):
            calc.calculate_rs(0.05, -1.5)

    def test_both_negative_returns(self):
        """Stock -5%, Nifty -10% => stock outperforms."""
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        rs = calc.calculate_rs(-0.05, -0.10)
        assert rs > 0


class TestScoreRS:
    """Test score_rs() — scoring based on thresholds."""

    def test_high_outperformance(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.score_rs(6.0) == 30

    def test_medium_outperformance(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.score_rs(4.0) == 25

    def test_low_outperformance(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.score_rs(2.0) == 20

    def test_minimal_outperformance(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.score_rs(0.5) == 10

    def test_negative_rs_zero_points(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.score_rs(-1.0) == 0

    def test_boundary_exactly_5_goes_lower(self):
        """RS exactly at 5.0 goes to medium bucket (strict >)."""
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.score_rs(5.0) == 25

    def test_boundary_exactly_3_goes_lower(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.score_rs(3.0) == 20

    def test_boundary_exactly_1_goes_lower(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.score_rs(1.0) == 10

    def test_boundary_exactly_0_goes_to_zero(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        assert calc.score_rs(0.0) == 0

    def test_custom_scoring_config(self):
        """Custom thresholds and points from DB affect scoring."""
        from backend.core.stock_selector import RSConfig, RelativeStrengthCalculator
        config = RSConfig(
            scoring_thresholds=(("high", 8.0), ("medium", 4.0), ("low", 2.0)),
            scoring_points=(("high", 40), ("medium", 30), ("low", 20), ("minimal", 5)),
        )
        calc = RelativeStrengthCalculator(config=config)
        assert calc.score_rs(9.0) == 40   # > 8.0 → high
        assert calc.score_rs(5.0) == 30   # > 4.0 → medium
        assert calc.score_rs(3.0) == 20   # > 2.0 → low
        assert calc.score_rs(1.0) == 5    # > 0 → minimal
        assert calc.score_rs(-1.0) == 0   # negative → 0


class TestEvaluateStock:
    """Test evaluate_stock() — full pipeline for single stock."""

    def test_outperforming_stock(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        result = calc.evaluate_stock("RELIANCE", SAMPLE_STOCK_PRICES, SAMPLE_NIFTY_PRICES)
        assert result.symbol == "RELIANCE"
        assert result.rs_value is not None
        assert result.rs_value == pytest.approx(2.857, abs=0.01)
        assert result.rs_score == 20
        assert result.is_excluded is False

    def test_underperforming_stock_excluded(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        # Stock drops 10%, Nifty up 5% => RS very negative
        stock_prices = [100.0, 90.0]
        nifty_prices = [1000.0, 1050.0]
        result = calc.evaluate_stock("WEAK", stock_prices, nifty_prices)
        assert result.is_excluded is True
        assert result.exclusion_reason == "RS_TOO_LOW"
        assert result.rs_score == 0

    def test_stock_with_insufficient_data(self, caplog):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = calc.evaluate_stock("BAD", [100.0], SAMPLE_NIFTY_PRICES)
        assert result.rs_value is None
        assert result.rs_score == 0
        assert result.is_excluded is True
        assert "data" in (result.exclusion_reason or "").lower()
        assert any("BAD" in r.message and "unavailable" in r.message for r in caplog.records)

    def test_nifty_data_unavailable(self, caplog):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            result = calc.evaluate_stock("STOCK", SAMPLE_STOCK_PRICES, [1000.0])
        assert result.rs_value is None
        assert result.is_excluded is True
        assert any("Nifty" in r.message and "unavailable" in r.message for r in caplog.records)


class TestCalculateBatch:
    """Test calculate_batch() — multi-stock processing."""

    def test_batch_sorts_by_rs_descending(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        stock_prices = {
            "LOW": [100.0, 101.0],     # +1%, low RS
            "HIGH": [100.0, 115.0],    # +15%, high RS
            "MED": [100.0, 108.0],     # +8%, medium RS
        }
        nifty_prices = [1000.0, 1050.0]  # +5%
        results = calc.calculate_batch(stock_prices, nifty_prices)
        assert len(results) == 3
        assert results[0].symbol == "HIGH"
        assert results[1].symbol == "MED"
        assert results[2].symbol == "LOW"

    def test_batch_assigns_ranks(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        stock_prices = {
            "A": [100.0, 110.0],
            "B": [100.0, 108.0],
            "C": [100.0, 106.0],
        }
        nifty_prices = [1000.0, 1050.0]
        results = calc.calculate_batch(stock_prices, nifty_prices)
        assert results[0].rs_rank == 1
        assert results[1].rs_rank == 2
        assert results[2].rs_rank == 3

    def test_batch_empty_stocks(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        results = calc.calculate_batch({}, [1000.0, 1050.0])
        assert results == []

    def test_batch_nifty_insufficient_data_aborts_all(self, caplog):
        """AC#4: Bad Nifty data aborts for ALL stocks with single WARNING."""
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        stock_prices = {"A": [100.0, 108.0], "B": [100.0, 110.0], "C": [100.0, 105.0]}
        with caplog.at_level(logging.WARNING, logger="backend.core.stock_selector"):
            results = calc.calculate_batch(stock_prices, [1000.0])
        assert len(results) == 3
        assert all(r.rs_value is None for r in results)
        assert all(r.is_excluded is True for r in results)
        assert all(r.exclusion_reason == "NIFTY_DATA_UNAVAILABLE" for r in results)
        # Single WARNING, not N warnings
        nifty_warnings = [r for r in caplog.records if "Nifty" in r.message]
        assert len(nifty_warnings) == 1
        assert "aborting" in nifty_warnings[0].message.lower()

    def test_batch_skips_bad_stock_processes_rest(self):
        from backend.core.stock_selector import RelativeStrengthCalculator
        calc = RelativeStrengthCalculator()
        stock_prices = {
            "GOOD": [100.0, 108.0],
            "BAD": [100.0],  # insufficient data
        }
        nifty_prices = [1000.0, 1050.0]
        results = calc.calculate_batch(stock_prices, nifty_prices)
        assert len(results) == 2
        good = next(r for r in results if r.symbol == "GOOD")
        bad = next(r for r in results if r.symbol == "BAD")
        assert good.rs_value is not None
        assert bad.rs_value is None
        assert bad.is_excluded is True

    def test_batch_excluded_stock_still_ranked(self):
        """Excluded stocks still get rank but are marked excluded."""
        from backend.core.stock_selector import RSConfig, RelativeStrengthCalculator
        config = RSConfig(
            lookback_days=5,
            exclude_threshold=-2.0,
            scoring_thresholds=(("high", 5.0), ("medium", 3.0), ("low", 1.0)),
            scoring_points=(("high", 30), ("medium", 25), ("low", 20), ("minimal", 10)),
        )
        calc = RelativeStrengthCalculator(config=config)
        stock_prices = {
            "STRONG": [100.0, 115.0],  # +15%, strong RS
            "WEAK": [100.0, 90.0],     # -10%, weak RS, should be excluded
        }
        nifty_prices = [1000.0, 1050.0]
        results = calc.calculate_batch(stock_prices, nifty_prices)
        weak = next(r for r in results if r.symbol == "WEAK")
        assert weak.is_excluded is True
        assert weak.rs_rank is not None


# ═══════════════════════════════════════════════════════════════════════
# Task 3: StockSelectionLog ORM model
# ═══════════════════════════════════════════════════════════════════════

class TestStockSelectionLogModel:
    """Test StockSelectionLog ORM model."""

    def test_model_creation(self):
        from backend.models.stock_selection import StockSelectionLog
        record = StockSelectionLog(
            symbol="RELIANCE",
            selection_date=date(2026, 3, 11),
            rs_value=Decimal("2.8571"),
            rs_score=20,
            rs_rank=1,
            is_excluded=False,
        )
        assert record.symbol == "RELIANCE"
        assert record.rs_score == 20
        assert record.is_excluded is False

    def test_model_tablename(self):
        from backend.models.stock_selection import StockSelectionLog
        assert StockSelectionLog.__tablename__ == "stock_selection_log"

    def test_model_excluded_with_reason(self):
        from backend.models.stock_selection import StockSelectionLog
        record = StockSelectionLog(
            symbol="WEAK",
            selection_date=date(2026, 3, 11),
            rs_value=Decimal("-6.5000"),
            rs_score=0,
            rs_rank=10,
            is_excluded=True,
            exclusion_reason="RS_TOO_LOW",
        )
        assert record.is_excluded is True
        assert record.exclusion_reason == "RS_TOO_LOW"


class TestLogRSResults:
    """Test log_rs_results() function."""

    def test_logs_results_to_session(self):
        from backend.core.stock_selector import RSResult
        from backend.models.stock_selection import log_rs_results

        mock_session = MagicMock()
        results = [
            RSResult(symbol="A", rs_value=5.0, rs_score=25, rs_rank=1,
                     is_excluded=False, exclusion_reason=None),
            RSResult(symbol="B", rs_value=-6.0, rs_score=0, rs_rank=2,
                     is_excluded=True, exclusion_reason="RS_TOO_LOW"),
        ]
        log_rs_results(mock_session, results, date(2026, 3, 11))
        assert mock_session.add.call_count == 2

    def test_logs_empty_results(self):
        from backend.models.stock_selection import log_rs_results

        mock_session = MagicMock()
        log_rs_results(mock_session, [], date(2026, 3, 11))
        assert mock_session.add.call_count == 0

    def test_logs_correct_field_values(self):
        from backend.core.stock_selector import RSResult
        from backend.models.stock_selection import StockSelectionLog, log_rs_results

        mock_session = MagicMock()
        results = [
            RSResult(symbol="RELIANCE", rs_value=2.86, rs_score=20, rs_rank=1,
                     is_excluded=False, exclusion_reason=None),
        ]
        log_rs_results(mock_session, results, date(2026, 3, 11))
        added = mock_session.add.call_args[0][0]
        assert isinstance(added, StockSelectionLog)
        assert added.symbol == "RELIANCE"
        assert added.selection_date == date(2026, 3, 11)
        assert added.rs_score == 20
        assert added.rs_rank == 1
        assert added.is_excluded is False
