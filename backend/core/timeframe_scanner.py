"""Independent timeframe scanning loops for multi-timeframe pattern detection.

Runs pattern detection across 5M, 15M, and 1H timeframes concurrently using
ThreadPoolExecutor. Each timeframe scans all watchlist symbols independently.
"""

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Union

from backend.core.pattern_detector import (
    CandleData,
    ChartPatternResult,
    PatternDetector,
    PatternResult,
)

logger = logging.getLogger(__name__)

# Module-level defaults (match database/seeds/scanner_config.sql)
DEFAULT_TIMEFRAMES = ("5m", "15m", "1h")
DEFAULT_MAX_WORKERS = 3
DEFAULT_SCAN_TIMEOUT = 5

# DB parameter names use 'scanner_' prefix for namespace safety in system_config.
# This mapping converts DB names → field names explicitly.
_DB_PARAM_MAP: dict[str, str] = {
    "scanner_timeframes": "timeframes",
    "scanner_max_workers": "max_workers",
    "scanner_scan_timeout": "scan_timeout_seconds",
}


@dataclass(frozen=True)
class ScannerConfig:
    """Immutable configuration for timeframe scanner."""

    timeframes: tuple[str, ...] = DEFAULT_TIMEFRAMES
    max_workers: int = DEFAULT_MAX_WORKERS
    scan_timeout_seconds: int = DEFAULT_SCAN_TIMEOUT

    @classmethod
    def defaults(cls) -> "ScannerConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ScannerConfig":
        from sqlalchemy import text

        try:
            result = session.execute(
                text(
                    "SELECT parameter_name, parameter_value, data_type "
                    "FROM system_config WHERE category = 'scanner'"
                )
            ).fetchall()
        except Exception:
            logger.warning("Failed to load scanner config from DB, using defaults")
            return cls.defaults()

        if not result:
            return cls.defaults()

        db_values: dict = {}
        field_names = set(cls.__dataclass_fields__.keys())

        for row in result:
            name = _DB_PARAM_MAP.get(row.parameter_name, row.parameter_name)
            if name not in field_names:
                continue
            value = row.parameter_value
            data_type = row.data_type
            if data_type == "int":
                db_values[name] = int(value)
            elif data_type == "string":
                if name == "timeframes":
                    db_values[name] = tuple(
                        v.strip() for v in value.split(",") if v.strip()
                    )
                else:
                    db_values[name] = value

        return cls(**db_values)


@dataclass(frozen=True)
class ScanResult:
    """Result of scanning a single symbol on a single timeframe."""

    timeframe: str
    symbol: str
    patterns: tuple[Union[PatternResult, ChartPatternResult], ...]
    scan_duration_ms: float
    timestamp: datetime


class TimeframeScanner:
    """Concurrent multi-timeframe pattern scanner.

    Uses ThreadPoolExecutor to dispatch each timeframe scan to a separate
    thread. Accepts a PatternDetector and optional ScannerConfig.

    Can be used in two modes:
    - One-shot: call scan_all_timeframes() directly (ad-hoc executor)
    - Managed: call start(), scan_all_timeframes(), stop() for lifecycle control
    """

    # Timeframe priority: higher timeframe takes precedence
    TIMEFRAME_PRIORITY: dict[str, int] = {
        "1h": 3, "60m": 3, "1H": 3, "60M": 3,
        "15m": 2, "15M": 2,
        "5m": 1, "5M": 1,
    }

    def __init__(
        self,
        detector: PatternDetector,
        config: ScannerConfig | None = None,
    ) -> None:
        self.detector = detector
        self.config = config if config is not None else ScannerConfig.defaults()
        self._executor: ThreadPoolExecutor | None = None

    def start(self) -> None:
        """Create the managed ThreadPoolExecutor."""
        if self._executor is not None:
            self._executor.shutdown(wait=True, cancel_futures=True)
        self._executor = ThreadPoolExecutor(max_workers=self.config.max_workers)
        logger.info("TimeframeScanner started with %d workers", self.config.max_workers)

    def stop(self) -> None:
        """Shutdown the managed ThreadPoolExecutor."""
        if self._executor is not None:
            self._executor.shutdown(wait=True, cancel_futures=True)
            self._executor = None
            logger.info("TimeframeScanner stopped")

    def scan_timeframe(
        self,
        timeframe: str,
        candles: dict[str, list[CandleData]],
    ) -> list[ScanResult]:
        """Run pattern detection on all symbols for one timeframe.

        Args:
            timeframe: The timeframe being scanned (e.g. "5m").
            candles: Mapping of symbol → candle history.

        Returns:
            List of ScanResult, one per symbol.
        """
        results: list[ScanResult] = []

        for symbol, symbol_candles in candles.items():
            start_time = time.monotonic()
            try:
                patterns = self._detect_all_patterns(symbol_candles)
            except Exception:
                logger.warning(
                    "Pattern detection failed for %s on %s, skipping",
                    symbol, timeframe,
                )
                patterns = []
            duration_ms = (time.monotonic() - start_time) * 1000

            results.append(ScanResult(
                timeframe=timeframe,
                symbol=symbol,
                patterns=tuple(patterns),
                scan_duration_ms=duration_ms,
                timestamp=datetime.now(timezone.utc),
            ))

        return results

    def scan_all_timeframes(
        self,
        candle_groups: dict[str, dict[str, list[CandleData]]],
    ) -> dict[str, list[ScanResult]]:
        """Dispatch each timeframe to a separate thread for concurrent scanning.

        Args:
            candle_groups: Mapping of timeframe → {symbol → candle history}.

        Returns:
            Dict of timeframe → list of ScanResult.
        """
        if not candle_groups:
            return {}

        # Use managed executor if started, otherwise create ad-hoc
        use_adhoc = self._executor is None
        executor = self._executor if not use_adhoc else ThreadPoolExecutor(
            max_workers=self.config.max_workers,
        )

        try:
            futures = {
                executor.submit(self.scan_timeframe, tf, tf_candles): tf
                for tf, tf_candles in candle_groups.items()
            }

            results: dict[str, list[ScanResult]] = {}
            for future in futures:
                tf = futures[future]
                results[tf] = future.result(timeout=self.config.scan_timeout_seconds)

            return results
        finally:
            if use_adhoc:
                executor.shutdown(wait=False)

    def prioritize_results(
        self,
        all_results: dict[str, list[ScanResult]],
    ) -> list[ScanResult]:
        """Deduplicate scan results by symbol, keeping highest-priority timeframe.

        When multiple timeframes detect patterns for the same symbol at the same
        candle close, only the highest-priority timeframe's results are kept.
        Priority: 1H (3) > 15M (2) > 5M (1).

        Args:
            all_results: Output from scan_all_timeframes(), keyed by timeframe.

        Returns:
            Flat list of ScanResult with only the highest-priority per symbol.
        """
        # Collect all results grouped by symbol, with priority
        symbol_best: dict[str, tuple[int, ScanResult]] = {}

        for tf, results in all_results.items():
            priority = self.TIMEFRAME_PRIORITY.get(tf, 0)
            for sr in results:
                if not sr.patterns:
                    continue  # Skip empty scans
                current = symbol_best.get(sr.symbol)
                if current is None or priority > current[0]:
                    symbol_best[sr.symbol] = (priority, sr)
                    if current is not None:
                        logger.info(
                            "Priority override: %s %s (%s) superseded by %s",
                            sr.symbol, current[1].timeframe,
                            current[1].patterns[0].name if current[1].patterns else "?",
                            tf,
                        )

        return [sr for _, sr in symbol_best.values()]

    def scan_and_prioritize(
        self,
        candle_groups: dict[str, dict[str, list[CandleData]]],
    ) -> list[ScanResult]:
        """Scan all timeframes concurrently, then deduplicate by priority.

        Convenience method: scan_all_timeframes() + prioritize_results().
        """
        raw_results = self.scan_all_timeframes(candle_groups)
        return self.prioritize_results(raw_results)

    def _detect_all_patterns(
        self,
        candles: list[CandleData],
    ) -> list[Union[PatternResult, ChartPatternResult]]:
        """Run all pattern detection methods on a symbol's candle history."""
        all_patterns: list[Union[PatternResult, ChartPatternResult]] = []

        if not candles:
            return all_patterns

        # Single-candle patterns (last candle)
        all_patterns.extend(self.detector.detect_single_patterns(candles[-1]))

        # Dual-candle patterns (need at least 2)
        if len(candles) >= 2:
            all_patterns.extend(
                self.detector.detect_dual_patterns(candles[-2], candles[-1])
            )

        # Triple-candle patterns (need at least 3)
        if len(candles) >= 3:
            all_patterns.extend(
                self.detector.detect_triple_patterns(
                    candles[-3], candles[-2], candles[-1]
                )
            )

        # Chart patterns (need 20-50 candles)
        all_patterns.extend(self.detector.detect_chart_patterns(candles))

        # Fake breakouts (need at least 2 candles, empty S/R if not available)
        if len(candles) >= 2:
            all_patterns.extend(
                self.detector.detect_fake_breakouts(
                    candles[-2], candles[-1], [], []
                )
            )

        return all_patterns
