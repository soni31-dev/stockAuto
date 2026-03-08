"""Tests for timeframe priority hierarchy enforcement.

TDD tests for TimeframePriorityConfig, PrioritizedSignal, and TimeframeCoordinator.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from backend.core.pattern_detector import (
    Direction,
    PatternResult,
)
from backend.core.timeframe_scanner import ScanResult


# --- Helpers ---

def _make_scan_result(
    timeframe: str = "5m",
    symbol: str = "RELIANCE",
    patterns: tuple = (),
) -> ScanResult:
    return ScanResult(
        timeframe=timeframe,
        symbol=symbol,
        patterns=patterns,
        scan_duration_ms=1.0,
        timestamp=datetime(2026, 3, 8, 10, 0),
    )


def _make_pattern(
    name: str = "Hammer",
    direction: Direction = Direction.LONG,
    confidence: int = 55,
    symbol: str = "RELIANCE",
    timeframe: str = "5m",
) -> PatternResult:
    return PatternResult(
        name=name,
        direction=direction,
        confidence=confidence,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=datetime(2026, 3, 8, 10, 0),
    )


# ================================
# TimeframePriorityConfig Tests
# ================================

class TestTimeframePriorityConfig:
    def test_defaults_returns_expected_values(self):
        from backend.core.execution.timeframe_coordinator import (
            DEFAULT_PRIORITIES,
            TimeframePriorityConfig,
        )

        config = TimeframePriorityConfig.defaults()
        assert config.priorities == DEFAULT_PRIORITIES
        assert config.priorities == (("1h", 3), ("15m", 2), ("5m", 1))

    def test_frozen_immutability(self):
        from backend.core.execution.timeframe_coordinator import TimeframePriorityConfig

        config = TimeframePriorityConfig.defaults()
        with pytest.raises(AttributeError):
            config.priorities = (("1m", 0),)

    def test_get_priority_known_timeframes(self):
        from backend.core.execution.timeframe_coordinator import TimeframePriorityConfig

        config = TimeframePriorityConfig.defaults()
        assert config.get_priority("1h") == 3
        assert config.get_priority("15m") == 2
        assert config.get_priority("5m") == 1

    def test_get_priority_unknown_timeframe_returns_zero(self):
        from backend.core.execution.timeframe_coordinator import TimeframePriorityConfig

        config = TimeframePriorityConfig.defaults()
        assert config.get_priority("1m") == 0
        assert config.get_priority("unknown") == 0

    def test_custom_priorities(self):
        from backend.core.execution.timeframe_coordinator import TimeframePriorityConfig

        config = TimeframePriorityConfig(priorities=(("1d", 5), ("4h", 4), ("1h", 3)))
        assert config.get_priority("1d") == 5
        assert config.get_priority("4h") == 4
        assert config.get_priority("1h") == 3

    def test_from_database_loads_values(self):
        from backend.core.execution.timeframe_coordinator import TimeframePriorityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = [
            MagicMock(parameter_name="timeframe_priority_1h", parameter_value="5", data_type="int"),
            MagicMock(parameter_name="timeframe_priority_15m", parameter_value="3", data_type="int"),
            MagicMock(parameter_name="timeframe_priority_5m", parameter_value="1", data_type="int"),
        ]
        config = TimeframePriorityConfig.from_database(mock_session)
        assert config.get_priority("1h") == 5
        assert config.get_priority("15m") == 3
        assert config.get_priority("5m") == 1
        # Verify priorities sorted DESC by value
        assert config.priorities == (("1h", 5), ("15m", 3), ("5m", 1))

    def test_from_database_error_returns_defaults(self):
        from backend.core.execution.timeframe_coordinator import TimeframePriorityConfig

        mock_session = MagicMock()
        mock_session.execute.side_effect = Exception("DB down")
        config = TimeframePriorityConfig.from_database(mock_session)
        assert config == TimeframePriorityConfig.defaults()

    def test_from_database_empty_result_returns_defaults(self):
        from backend.core.execution.timeframe_coordinator import TimeframePriorityConfig

        mock_session = MagicMock()
        mock_session.execute.return_value.fetchall.return_value = []
        config = TimeframePriorityConfig.from_database(mock_session)
        assert config == TimeframePriorityConfig.defaults()


# ================================
# PrioritizedSignal Tests
# ================================

class TestPrioritizedSignal:
    def test_creation_active(self):
        from backend.core.execution.timeframe_coordinator import PrioritizedSignal

        sr = _make_scan_result("5m", "RELIANCE", (_make_pattern(),))
        signal = PrioritizedSignal(
            scan_result=sr,
            priority=1,
            status="ACTIVE",
            skip_reason="",
        )
        assert signal.scan_result == sr
        assert signal.priority == 1
        assert signal.status == "ACTIVE"
        assert signal.skip_reason == ""

    def test_creation_skipped(self):
        from backend.core.execution.timeframe_coordinator import PrioritizedSignal

        sr = _make_scan_result("5m", "RELIANCE", (_make_pattern(),))
        signal = PrioritizedSignal(
            scan_result=sr,
            priority=1,
            status="SKIPPED",
            skip_reason="Blocked by 1h signal",
        )
        assert signal.status == "SKIPPED"
        assert signal.skip_reason == "Blocked by 1h signal"

    def test_frozen_immutability(self):
        from backend.core.execution.timeframe_coordinator import PrioritizedSignal

        sr = _make_scan_result()
        signal = PrioritizedSignal(
            scan_result=sr, priority=1, status="ACTIVE", skip_reason="",
        )
        with pytest.raises(AttributeError):
            signal.status = "SKIPPED"
        with pytest.raises(AttributeError):
            signal.priority = 5


# ================================
# TimeframeCoordinator Tests
# ================================

class TestTimeframeCoordinatorInit:
    def test_default_config(self):
        from backend.core.execution.timeframe_coordinator import (
            TimeframeCoordinator,
            TimeframePriorityConfig,
        )

        coord = TimeframeCoordinator()
        assert coord.config == TimeframePriorityConfig.defaults()

    def test_custom_config(self):
        from backend.core.execution.timeframe_coordinator import (
            TimeframeCoordinator,
            TimeframePriorityConfig,
        )

        config = TimeframePriorityConfig(priorities=(("1h", 10),))
        coord = TimeframeCoordinator(config=config)
        assert coord.config == config

    def test_has_execution_lock(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        assert isinstance(coord.execution_lock, type(threading.Lock()))


class TestResolveConflictsSameCycle:
    """Test same-cycle conflict resolution from scan_all_timeframes results."""

    def test_single_symbol_single_tf_active(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        scan_results = {
            "5m": [_make_scan_result("5m", "RELIANCE", (_make_pattern(),))],
        }
        signals = coord.resolve_conflicts(scan_results)
        assert len(signals) == 1
        assert signals[0].status == "ACTIVE"
        assert signals[0].scan_result.symbol == "RELIANCE"

    def test_1h_blocks_5m_same_symbol(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        scan_results = {
            "1h": [_make_scan_result("1h", "RELIANCE", (_make_pattern(timeframe="1h"),))],
            "5m": [_make_scan_result("5m", "RELIANCE", (_make_pattern(timeframe="5m"),))],
        }
        signals = coord.resolve_conflicts(scan_results)
        assert len(signals) == 2
        active = [s for s in signals if s.status == "ACTIVE"]
        skipped = [s for s in signals if s.status == "SKIPPED"]
        assert len(active) == 1
        assert active[0].scan_result.timeframe == "1h"
        assert len(skipped) == 1
        assert skipped[0].scan_result.timeframe == "5m"
        assert "1h" in skipped[0].skip_reason

    def test_15m_blocks_5m_same_symbol(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        scan_results = {
            "15m": [_make_scan_result("15m", "RELIANCE", (_make_pattern(timeframe="15m"),))],
            "5m": [_make_scan_result("5m", "RELIANCE", (_make_pattern(timeframe="5m"),))],
        }
        signals = coord.resolve_conflicts(scan_results)
        active = [s for s in signals if s.status == "ACTIVE"]
        skipped = [s for s in signals if s.status == "SKIPPED"]
        assert len(active) == 1
        assert active[0].scan_result.timeframe == "15m"
        assert len(skipped) == 1
        assert skipped[0].scan_result.timeframe == "5m"

    def test_1h_blocks_15m_and_5m_same_symbol(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        scan_results = {
            "1h": [_make_scan_result("1h", "RELIANCE", (_make_pattern(timeframe="1h"),))],
            "15m": [_make_scan_result("15m", "RELIANCE", (_make_pattern(timeframe="15m"),))],
            "5m": [_make_scan_result("5m", "RELIANCE", (_make_pattern(timeframe="5m"),))],
        }
        signals = coord.resolve_conflicts(scan_results)
        active = [s for s in signals if s.status == "ACTIVE"]
        skipped = [s for s in signals if s.status == "SKIPPED"]
        assert len(active) == 1
        assert active[0].scan_result.timeframe == "1h"
        assert len(skipped) == 2
        skipped_tfs = {s.scan_result.timeframe for s in skipped}
        assert skipped_tfs == {"15m", "5m"}

    def test_different_symbols_no_conflict(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        scan_results = {
            "1h": [_make_scan_result("1h", "RELIANCE", (_make_pattern(symbol="RELIANCE", timeframe="1h"),))],
            "5m": [_make_scan_result("5m", "TCS", (_make_pattern(symbol="TCS", timeframe="5m"),))],
        }
        signals = coord.resolve_conflicts(scan_results)
        assert all(s.status == "ACTIVE" for s in signals)

    def test_higher_tf_empty_patterns_no_block(self):
        """1H scan ran but found no patterns — should NOT block 5M."""
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        scan_results = {
            "1h": [_make_scan_result("1h", "RELIANCE", ())],  # empty patterns
            "5m": [_make_scan_result("5m", "RELIANCE", (_make_pattern(timeframe="5m"),))],
        }
        signals = coord.resolve_conflicts(scan_results)
        active = [s for s in signals if s.status == "ACTIVE"]
        assert len(active) == 2  # Both active, 1h has no patterns so no blocking

    def test_multiple_symbols_mixed_conflicts(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        scan_results = {
            "1h": [
                _make_scan_result("1h", "RELIANCE", (_make_pattern(symbol="RELIANCE", timeframe="1h"),)),
                _make_scan_result("1h", "TCS", ()),  # no patterns for TCS
            ],
            "5m": [
                _make_scan_result("5m", "RELIANCE", (_make_pattern(symbol="RELIANCE", timeframe="5m"),)),
                _make_scan_result("5m", "TCS", (_make_pattern(symbol="TCS", timeframe="5m"),)),
            ],
        }
        signals = coord.resolve_conflicts(scan_results)
        # RELIANCE: 1h ACTIVE, 5m SKIPPED
        # TCS: 1h ACTIVE (no patterns), 5m ACTIVE (no blocker)
        reliance_signals = [s for s in signals if s.scan_result.symbol == "RELIANCE"]
        tcs_signals = [s for s in signals if s.scan_result.symbol == "TCS"]

        rel_active = [s for s in reliance_signals if s.status == "ACTIVE"]
        rel_skipped = [s for s in reliance_signals if s.status == "SKIPPED"]
        assert len(rel_active) == 1
        assert rel_active[0].scan_result.timeframe == "1h"
        assert len(rel_skipped) == 1

        assert all(s.status == "ACTIVE" for s in tcs_signals)

    def test_empty_scan_results_returns_empty(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        signals = coord.resolve_conflicts({})
        assert signals == []


class TestResolveConflictsCrossCycle:
    """Test cross-cycle conflict resolution using active signal tracking."""

    def test_registered_active_signal_blocks_lower_tf(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        coord.register_active_signal("RELIANCE", "1h")

        # Only 5m scan in this cycle
        scan_results = {
            "5m": [_make_scan_result("5m", "RELIANCE", (_make_pattern(timeframe="5m"),))],
        }
        signals = coord.resolve_conflicts(scan_results)
        assert len(signals) == 1
        assert signals[0].status == "SKIPPED"
        assert "1h" in signals[0].skip_reason

    def test_cleared_active_signal_no_longer_blocks(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        coord.register_active_signal("RELIANCE", "1h")
        coord.clear_active_signal("RELIANCE")

        scan_results = {
            "5m": [_make_scan_result("5m", "RELIANCE", (_make_pattern(timeframe="5m"),))],
        }
        signals = coord.resolve_conflicts(scan_results)
        assert len(signals) == 1
        assert signals[0].status == "ACTIVE"


class TestActiveSignalManagement:
    def test_register_and_get(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        coord.register_active_signal("RELIANCE", "1h")
        active = coord.get_active_signals()
        assert active == {"RELIANCE": "1h"}

    def test_higher_priority_overrides(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        coord.register_active_signal("RELIANCE", "5m")
        coord.register_active_signal("RELIANCE", "1h")
        active = coord.get_active_signals()
        assert active["RELIANCE"] == "1h"

    def test_lower_priority_does_not_override(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        coord.register_active_signal("RELIANCE", "1h")
        coord.register_active_signal("RELIANCE", "5m")
        active = coord.get_active_signals()
        assert active["RELIANCE"] == "1h"  # 5m did not override

    def test_clear_removes_signal(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        coord.register_active_signal("RELIANCE", "1h")
        coord.clear_active_signal("RELIANCE")
        assert coord.get_active_signals() == {}

    def test_clear_nonexistent_is_safe(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        coord.clear_active_signal("RELIANCE")  # Should not raise

    def test_clear_all_signals(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        coord.register_active_signal("RELIANCE", "1h")
        coord.register_active_signal("TCS", "15m")
        coord.clear_all_signals()
        assert coord.get_active_signals() == {}

    def test_get_active_signals_returns_copy(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        coord.register_active_signal("RELIANCE", "1h")
        copy = coord.get_active_signals()
        copy["TCS"] = "5m"  # Modify the copy
        assert "TCS" not in coord.get_active_signals()  # Original unchanged

    def test_thread_safe_concurrent_registration(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        symbols = [f"STOCK_{i}" for i in range(50)]

        def register_batch(batch):
            for s in batch:
                coord.register_active_signal(s, "5m")

        with ThreadPoolExecutor(max_workers=4) as executor:
            batches = [symbols[i::4] for i in range(4)]
            list(executor.map(register_batch, batches))

        active = coord.get_active_signals()
        assert len(active) == 50


class TestExecutionLock:
    def test_lock_is_threading_lock(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        assert isinstance(coord.execution_lock, type(threading.Lock()))

    def test_lock_prevents_concurrent_access(self):
        from backend.core.execution.timeframe_coordinator import TimeframeCoordinator

        coord = TimeframeCoordinator()
        results = []

        def worker(worker_id):
            with coord.execution_lock:
                results.append(f"start_{worker_id}")
                time.sleep(0.05)
                results.append(f"end_{worker_id}")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)

        # Verify no interleaving — each start/end pair is consecutive
        for i in range(0, len(results), 2):
            worker_id = results[i].split("_")[1]
            assert results[i + 1] == f"end_{worker_id}"
