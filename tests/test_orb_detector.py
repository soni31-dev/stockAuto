"""Tests for ORB (Opening Range Breakout) setup preparation.

Validates:
- ORBRangeData frozen dataclass creation and immutability (AC #4, #5)
- ORBConfig defaults, from_database, error fallback (AC #2, #3)
- Single symbol range capture (AC #1, #2, #3)
- Batch symbol processing (AC #1, #6)
- Empty/insufficient data handling (AC #7)
- Performance and thread safety (AC #6)
"""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock

from backend.core.orb_detector import (
    ORBConfig,
    ORBRangeData,
    ORBSetupDetector,
    ORB_CAPTURE_START,
    ORB_CAPTURE_END,
    ORB_MIN_RANGE_PCT,
)
from backend.core.pattern_detector import CandleData


def _make_candle(
    open_: str,
    high: str,
    low: str,
    close: str,
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
    volume: int = 1000,
    ts: datetime | None = None,
) -> CandleData:
    return CandleData(
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=volume,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=ts or datetime(2026, 3, 8, 9, 20),
    )


# ── ORBRangeData Tests (Task 1) ──────────────────────────────────


class TestORBRangeDataCreation:
    """AC #4, #5: Frozen dataclass with all required fields."""

    def test_create_with_all_fields(self):
        data = ORBRangeData(
            symbol="RELIANCE",
            trade_date=date(2026, 3, 8),
            orb_high=Decimal("2850.50"),
            orb_low=Decimal("2835.25"),
            range_pct=Decimal("0.538"),
            breakout_high_level=Decimal("2850.50"),
            breakout_low_level=Decimal("2835.25"),
            is_valid=True,
            capture_start=datetime(2026, 3, 8, 9, 15),
            capture_end=datetime(2026, 3, 8, 9, 45),
        )
        assert data.symbol == "RELIANCE"
        assert data.trade_date == date(2026, 3, 8)
        assert data.orb_high == Decimal("2850.50")
        assert data.orb_low == Decimal("2835.25")
        assert data.range_pct == Decimal("0.538")
        assert data.breakout_high_level == Decimal("2850.50")
        assert data.breakout_low_level == Decimal("2835.25")
        assert data.is_valid is True
        assert data.capture_start == datetime(2026, 3, 8, 9, 15)
        assert data.capture_end == datetime(2026, 3, 8, 9, 45)

    def test_frozen_immutability(self):
        import pytest

        data = ORBRangeData(
            symbol="TCS",
            trade_date=date(2026, 3, 8),
            orb_high=Decimal("3500.00"),
            orb_low=Decimal("3480.00"),
            range_pct=Decimal("0.575"),
            breakout_high_level=Decimal("3500.00"),
            breakout_low_level=Decimal("3480.00"),
            is_valid=True,
            capture_start=datetime(2026, 3, 8, 9, 15),
            capture_end=datetime(2026, 3, 8, 9, 45),
        )
        with pytest.raises(AttributeError):
            data.symbol = "INFY"  # type: ignore[misc]

    def test_breakout_levels_match_high_low(self):
        """Breakout levels are same as ORB high/low for semantic clarity."""
        data = ORBRangeData(
            symbol="INFY",
            trade_date=date(2026, 3, 8),
            orb_high=Decimal("1500.00"),
            orb_low=Decimal("1485.00"),
            range_pct=Decimal("1.010"),
            breakout_high_level=Decimal("1500.00"),
            breakout_low_level=Decimal("1485.00"),
            is_valid=True,
            capture_start=datetime(2026, 3, 8, 9, 15),
            capture_end=datetime(2026, 3, 8, 9, 45),
        )
        assert data.breakout_high_level == data.orb_high
        assert data.breakout_low_level == data.orb_low


# ── ORBConfig Tests (Task 2) ─────────────────────────────────────


class TestORBConfigDefaults:
    """AC #2, #3: Config defaults match module constants."""

    def test_defaults_classmethod(self):
        config = ORBConfig.defaults()
        assert config.capture_start_time == "09:15"
        assert config.capture_end_time == "09:45"
        assert config.min_range_pct == Decimal("0.5")
        assert config.capture_enabled is True

    def test_defaults_match_module_constants(self):
        config = ORBConfig.defaults()
        assert config.capture_start_time == ORB_CAPTURE_START
        assert config.capture_end_time == ORB_CAPTURE_END
        assert config.min_range_pct == ORB_MIN_RANGE_PCT

    def test_frozen_immutability(self):
        import pytest

        config = ORBConfig.defaults()
        with pytest.raises(AttributeError):
            config.min_range_pct = Decimal("1.0")  # type: ignore[misc]

    def test_custom_config(self):
        config = ORBConfig(
            capture_start_time="09:20",
            capture_end_time="09:50",
            min_range_pct=Decimal("0.75"),
            capture_enabled=False,
        )
        assert config.capture_start_time == "09:20"
        assert config.capture_end_time == "09:50"
        assert config.min_range_pct == Decimal("0.75")
        assert config.capture_enabled is False


class TestORBConfigFromDatabase:
    """Config loading from system_config table."""

    def test_from_database_loads_values(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(
                parameter_name="orb_min_range_pct",
                parameter_value="0.75",
                data_type="float",
            ),
            MagicMock(
                parameter_name="orb_capture_start_time",
                parameter_value="09:20",
                data_type="string",
            ),
        ]
        config = ORBConfig.from_database(mock_session)
        assert config.min_range_pct == Decimal("0.75")
        assert config.capture_start_time == "09:20"
        # Unset fields use defaults
        assert config.capture_end_time == "09:45"
        assert config.capture_enabled is True

    def test_from_database_empty_result_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = ORBConfig.from_database(mock_session)
        assert config == ORBConfig.defaults()

    def test_from_database_error_returns_defaults(self):
        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB connection failed")
        config = ORBConfig.from_database(mock_session)
        assert config == ORBConfig.defaults()

    def test_from_database_ignores_unknown_params(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(
                parameter_name="orb_unknown_param",
                parameter_value="42",
                data_type="int",
            ),
        ]
        config = ORBConfig.from_database(mock_session)
        assert config == ORBConfig.defaults()

    def test_from_database_bool_parsing(self):
        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(
                parameter_name="orb_capture_enabled",
                parameter_value="false",
                data_type="bool",
            ),
        ]
        config = ORBConfig.from_database(mock_session)
        assert config.capture_enabled is False


# ── ORBSetupDetector Tests (Task 3) ──────────────────────────────


class TestORBSetupDetectorInit:
    """Detector init with default and custom config."""

    def test_default_config(self):
        detector = ORBSetupDetector()
        assert detector.config == ORBConfig.defaults()

    def test_custom_config(self):
        config = ORBConfig(min_range_pct=Decimal("1.0"))
        detector = ORBSetupDetector(config=config)
        assert detector.config.min_range_pct == Decimal("1.0")


class TestCaptureRange:
    """AC #1, #2, #3: Single symbol range capture."""

    def test_valid_range_above_threshold(self):
        detector = ORBSetupDetector()
        candles = [
            _make_candle("100.00", "102.00", "99.50", "101.00",
                         ts=datetime(2026, 3, 8, 9, 20)),
            _make_candle("101.00", "103.00", "100.00", "102.50",
                         ts=datetime(2026, 3, 8, 9, 25)),
            _make_candle("102.50", "104.00", "101.50", "103.00",
                         ts=datetime(2026, 3, 8, 9, 30)),
        ]
        result = detector.capture_range(candles, "RELIANCE", date(2026, 3, 8))
        assert result is not None
        assert result.symbol == "RELIANCE"
        assert result.orb_high == Decimal("104.00")
        assert result.orb_low == Decimal("99.50")
        assert result.is_valid is True
        # range_pct = ((104.00 - 99.50) / 99.50) * 100 = 4.522...
        assert result.range_pct > Decimal("4.5")

    def test_range_below_threshold_marked_invalid(self):
        detector = ORBSetupDetector()
        # Very tight range: high=100.30, low=100.10 => ~0.2%
        candles = [
            _make_candle("100.20", "100.30", "100.10", "100.25",
                         ts=datetime(2026, 3, 8, 9, 20)),
        ]
        result = detector.capture_range(candles, "STOCK1", date(2026, 3, 8))
        assert result is not None
        assert result.is_valid is False
        assert result.range_pct < Decimal("0.5")

    def test_empty_candles_returns_none(self):
        detector = ORBSetupDetector()
        result = detector.capture_range([], "RELIANCE", date(2026, 3, 8))
        assert result is None

    def test_range_pct_decimal_precision(self):
        """AC #2: Range % uses Decimal arithmetic."""
        detector = ORBSetupDetector()
        candles = [
            _make_candle("200.00", "201.00", "199.00", "200.50",
                         ts=datetime(2026, 3, 8, 9, 20)),
        ]
        result = detector.capture_range(candles, "INFY", date(2026, 3, 8))
        assert result is not None
        # range_pct = ((201 - 199) / 199) * 100 = 1.005025...
        expected = (Decimal("201.00") - Decimal("199.00")) / Decimal("199.00") * Decimal("100")
        assert result.range_pct == expected

    def test_breakout_levels_equal_high_low(self):
        detector = ORBSetupDetector()
        candles = [
            _make_candle("100.00", "105.00", "98.00", "103.00",
                         ts=datetime(2026, 3, 8, 9, 20)),
        ]
        result = detector.capture_range(candles, "TCS", date(2026, 3, 8))
        assert result is not None
        assert result.breakout_high_level == result.orb_high
        assert result.breakout_low_level == result.orb_low

    def test_capture_timestamps_match_config(self):
        detector = ORBSetupDetector()
        candles = [
            _make_candle("100.00", "105.00", "98.00", "103.00",
                         ts=datetime(2026, 3, 8, 9, 20)),
        ]
        result = detector.capture_range(candles, "TCS", date(2026, 3, 8))
        assert result is not None
        assert result.capture_start == datetime(2026, 3, 8, 9, 15)
        assert result.capture_end == datetime(2026, 3, 8, 9, 45)

    def test_custom_min_range_pct(self):
        """Custom threshold changes detection behavior."""
        config = ORBConfig(min_range_pct=Decimal("5.0"))
        detector = ORBSetupDetector(config=config)
        # Range ~4.5% — below custom 5% threshold
        candles = [
            _make_candle("100.00", "104.00", "99.50", "103.00",
                         ts=datetime(2026, 3, 8, 9, 20)),
        ]
        result = detector.capture_range(candles, "STOCK1", date(2026, 3, 8))
        assert result is not None
        assert result.is_valid is False

    def test_disabled_capture_returns_none(self):
        """AC #7: Capture disabled returns None."""
        config = ORBConfig(capture_enabled=False)
        detector = ORBSetupDetector(config=config)
        candles = [
            _make_candle("100.00", "105.00", "98.00", "103.00",
                         ts=datetime(2026, 3, 8, 9, 20)),
        ]
        result = detector.capture_range(candles, "RELIANCE", date(2026, 3, 8))
        assert result is None

    def test_zero_low_returns_none(self):
        """M1 fix: Zero orb_low must not cause ZeroDivisionError."""
        detector = ORBSetupDetector()
        candles = [
            _make_candle("0.00", "1.00", "0.00", "0.50",
                         ts=datetime(2026, 3, 8, 9, 20)),
        ]
        result = detector.capture_range(candles, "BADSTOCK", date(2026, 3, 8))
        assert result is None

    def test_malformed_time_config_uses_defaults(self):
        """M2 fix: Bad time format falls back to default 09:15/09:45."""
        config = ORBConfig(capture_start_time="invalid", capture_end_time="bad")
        detector = ORBSetupDetector(config=config)
        candles = [
            _make_candle("100.00", "105.00", "98.00", "103.00",
                         ts=datetime(2026, 3, 8, 9, 20)),
        ]
        result = detector.capture_range(candles, "RELIANCE", date(2026, 3, 8))
        assert result is not None
        assert result.capture_start == datetime(2026, 3, 8, 9, 15)
        assert result.capture_end == datetime(2026, 3, 8, 9, 45)


class TestCaptureRanges:
    """AC #1, #6: Batch processing for multiple symbols."""

    def test_batch_processing_multiple_symbols(self):
        detector = ORBSetupDetector()
        candle_groups = {
            "RELIANCE": [
                _make_candle("100.00", "105.00", "98.00", "103.00",
                             symbol="RELIANCE", ts=datetime(2026, 3, 8, 9, 20)),
            ],
            "TCS": [
                _make_candle("200.00", "210.00", "195.00", "208.00",
                             symbol="TCS", ts=datetime(2026, 3, 8, 9, 20)),
            ],
            "INFY": [
                _make_candle("100.00", "100.10", "99.95", "100.05",
                             symbol="INFY", ts=datetime(2026, 3, 8, 9, 20)),
            ],
        }
        results = detector.capture_ranges(candle_groups, date(2026, 3, 8))
        # RELIANCE and TCS have >0.5% range, INFY has <0.5%
        assert len(results) == 3
        symbols = {r.symbol for r in results}
        assert symbols == {"RELIANCE", "TCS", "INFY"}
        valid = [r for r in results if r.is_valid]
        invalid = [r for r in results if not r.is_valid]
        assert len(valid) == 2
        assert len(invalid) == 1
        assert invalid[0].symbol == "INFY"

    def test_batch_with_empty_candle_group(self):
        detector = ORBSetupDetector()
        candle_groups = {
            "RELIANCE": [
                _make_candle("100.00", "105.00", "98.00", "103.00",
                             symbol="RELIANCE", ts=datetime(2026, 3, 8, 9, 20)),
            ],
            "TCS": [],  # No candles
        }
        results = detector.capture_ranges(candle_groups, date(2026, 3, 8))
        # TCS returns None (empty candles), so only RELIANCE in results
        assert len(results) == 1
        assert results[0].symbol == "RELIANCE"

    def test_batch_empty_dict_returns_empty(self):
        """AC #7: No symbols returns empty list."""
        detector = ORBSetupDetector()
        results = detector.capture_ranges({}, date(2026, 3, 8))
        assert results == []


# ── Performance Tests (AC #6) ────────────────────────────────────


class TestORBPerformance:
    """AC #6: <50ms for 50 symbols."""

    def test_under_50ms_for_50_symbols(self):
        detector = ORBSetupDetector()
        candle_groups = {}
        for i in range(50):
            symbol = f"STOCK{i}"
            candle_groups[symbol] = [
                _make_candle("100.00", "105.00", "98.00", "103.00",
                             symbol=symbol, ts=datetime(2026, 3, 8, 9, 20)),
                _make_candle("103.00", "106.00", "102.00", "104.00",
                             symbol=symbol, ts=datetime(2026, 3, 8, 9, 25)),
                _make_candle("104.00", "107.00", "103.00", "105.00",
                             symbol=symbol, ts=datetime(2026, 3, 8, 9, 30)),
            ]
        start = time.perf_counter()
        results = detector.capture_ranges(candle_groups, date(2026, 3, 8))
        elapsed_ms = (time.perf_counter() - start) * 1000

        assert elapsed_ms < 50, f"Batch took {elapsed_ms:.2f}ms, exceeds 50ms"
        assert len(results) == 50


# ── Thread Safety Tests (AC #6) ──────────────────────────────────


class TestORBThreadSafety:
    """AC #6: Thread-safe for multi-symbol scanning."""

    def test_concurrent_capture(self):
        detector = ORBSetupDetector()

        def run_capture(symbol: str) -> ORBRangeData | None:
            candles = [
                _make_candle("100.00", "105.00", "98.00", "103.00",
                             symbol=symbol, ts=datetime(2026, 3, 8, 9, 20)),
            ]
            return detector.capture_range(candles, symbol, date(2026, 3, 8))

        symbols = [f"STOCK{i}" for i in range(10)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(run_capture, s) for s in symbols]
            results = [f.result() for f in futures]

        assert len(results) == 10
        for i, res in enumerate(results):
            assert res is not None
            assert res.symbol == f"STOCK{i}"
            assert res.is_valid is True
