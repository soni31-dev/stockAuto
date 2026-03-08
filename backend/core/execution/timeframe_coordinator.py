"""Timeframe priority hierarchy enforcement for multi-timeframe coordination.

Resolves conflicts when multiple timeframes detect patterns for the same symbol.
Higher-priority timeframes (1H > 15M > 5M) block lower-priority signals.
Provides an execution_lock for mutual exclusion during order placement (Epic 4).
"""

import logging
import threading
from dataclasses import dataclass

from backend.core.timeframe_scanner import ScanResult

logger = logging.getLogger(__name__)

# Module-level defaults (match database/seeds/timeframe_priority_config.sql)
DEFAULT_PRIORITIES = (("1h", 3), ("15m", 2), ("5m", 1))

# DB parameter names use 'timeframe_priority_' prefix for namespace safety.
_DB_PARAM_MAP: dict[str, str] = {
    "timeframe_priority_1h": "1h",
    "timeframe_priority_15m": "15m",
    "timeframe_priority_5m": "5m",
}


@dataclass(frozen=True)
class TimeframePriorityConfig:
    """Immutable configuration for timeframe priority levels."""

    priorities: tuple[tuple[str, int], ...] = DEFAULT_PRIORITIES

    @classmethod
    def defaults(cls) -> "TimeframePriorityConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "TimeframePriorityConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'timeframe_priority'"
                )
            ).fetchall()
        except Exception:
            logger.warning(
                "Failed to load timeframe priority config from DB, using defaults"
            )
            return cls.defaults()

        if not result:
            return cls.defaults()

        # Build priorities from individual DB params
        priority_map: dict[str, int] = dict(DEFAULT_PRIORITIES)

        for row in result:
            tf = _DB_PARAM_MAP.get(row.parameter_name)
            if tf is None:
                continue
            if row.data_type == "int":
                priority_map[tf] = int(row.parameter_value)

        return cls(
            priorities=tuple(sorted(priority_map.items(), key=lambda x: -x[1]))
        )

    def get_priority(self, timeframe: str) -> int:
        """Get priority level for a timeframe. Returns 0 for unknown timeframes."""
        for tf, priority in self.priorities:
            if tf == timeframe:
                return priority
        return 0


@dataclass(frozen=True)
class PrioritizedSignal:
    """A scan result annotated with priority status after conflict resolution."""

    scan_result: ScanResult
    priority: int
    status: str  # "ACTIVE" or "SKIPPED"
    skip_reason: str  # "" or "Blocked by 1h signal"


class TimeframeCoordinator:
    """Enforces timeframe priority hierarchy for trade signal resolution.

    Resolves conflicts when multiple timeframes detect patterns for the same
    symbol. Higher-priority timeframes block lower-priority signals.

    Provides:
    - resolve_conflicts(): same-cycle + cross-cycle conflict resolution
    - execution_lock: threading.Lock for mutual exclusion (Epic 4)
    - Active signal tracking for cross-cycle persistence
    """

    def __init__(
        self, config: TimeframePriorityConfig | None = None
    ) -> None:
        self.config = config if config is not None else TimeframePriorityConfig.defaults()
        self._execution_lock = threading.Lock()
        self._active_signals: dict[str, str] = {}  # symbol → timeframe
        self._state_lock = threading.Lock()

    @property
    def execution_lock(self) -> threading.Lock:
        """Lock for mutual exclusion during order placement."""
        return self._execution_lock

    def resolve_conflicts(
        self,
        scan_results: dict[str, list[ScanResult]],
    ) -> list[PrioritizedSignal]:
        """Apply priority hierarchy to scan results.

        Groups results by symbol across timeframes. For each symbol, the
        highest-priority timeframe with non-empty patterns blocks all
        lower-priority signals. Also checks registered active signals
        from previous scan cycles.

        Args:
            scan_results: Mapping of timeframe → list of ScanResult
                (output from TimeframeScanner.scan_all_timeframes).

        Returns:
            Flat list of PrioritizedSignal with status ACTIVE or SKIPPED.
        """
        if not scan_results:
            return []

        # Group by symbol: {symbol → [(timeframe, priority, scan_result), ...]}
        symbol_map: dict[str, list[tuple[str, int, ScanResult]]] = {}

        for tf, results in scan_results.items():
            priority = self.config.get_priority(tf)
            for sr in results:
                symbol_map.setdefault(sr.symbol, []).append((tf, priority, sr))

        # Resolve per symbol
        output: list[PrioritizedSignal] = []

        for symbol, entries in symbol_map.items():
            try:
                # Sort by priority DESC
                entries.sort(key=lambda x: -x[1])

                # Find highest-priority entry with non-empty patterns
                blocking_tf: str | None = None
                blocking_priority: int = 0

                for tf, priority, sr in entries:
                    if sr.patterns and priority > blocking_priority:
                        blocking_tf = tf
                        blocking_priority = priority
                        break  # Highest priority with patterns found

                # Check cross-cycle active signals
                with self._state_lock:
                    active_tf = self._active_signals.get(symbol)

                if active_tf is not None:
                    active_priority = self.config.get_priority(active_tf)
                    if active_priority > blocking_priority:
                        blocking_tf = active_tf
                        blocking_priority = active_priority

                # Assign statuses
                for tf, priority, sr in entries:
                    if blocking_tf is not None and priority < blocking_priority:
                        output.append(PrioritizedSignal(
                            scan_result=sr,
                            priority=priority,
                            status="SKIPPED",
                            skip_reason=f"Blocked by {blocking_tf} signal",
                        ))
                    else:
                        output.append(PrioritizedSignal(
                            scan_result=sr,
                            priority=priority,
                            status="ACTIVE",
                            skip_reason="",
                        ))
            except Exception:
                logger.warning(
                    "Error resolving conflicts for symbol %s, skipping", symbol
                )

        return output

    def register_active_signal(self, symbol: str, timeframe: str) -> None:
        """Register an active signal for a symbol (thread-safe).

        Higher-priority signals override lower-priority ones.
        Lower-priority signals do not override existing higher-priority ones.
        """
        with self._state_lock:
            current_tf = self._active_signals.get(symbol)
            if current_tf is not None:
                current_priority = self.config.get_priority(current_tf)
                new_priority = self.config.get_priority(timeframe)
                if new_priority <= current_priority:
                    return  # Don't override higher-priority signal
            self._active_signals[symbol] = timeframe

    def clear_active_signal(self, symbol: str) -> None:
        """Clear active signal for a symbol (thread-safe)."""
        with self._state_lock:
            self._active_signals.pop(symbol, None)

    def clear_all_signals(self) -> None:
        """Clear all active signals (thread-safe)."""
        with self._state_lock:
            self._active_signals.clear()

    def get_active_signals(self) -> dict[str, str]:
        """Get copy of active signals (thread-safe). Returns {symbol → timeframe}."""
        with self._state_lock:
            return dict(self._active_signals)
