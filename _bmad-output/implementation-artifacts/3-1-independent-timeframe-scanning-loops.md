# Story 3.1: Independent Timeframe Scanning Loops

Status: done

## Story

As a trading algorithm,
I want separate scanning loops for 5M, 15M, and 1H timeframes,
so that I can detect patterns on multiple timeframes simultaneously.

## Acceptance Criteria

1. **Given** the system is running during market hours, **when** a candle close event is received for any timeframe, **then** the corresponding timeframe scanner (5M/15M/1H) triggers pattern detection for that symbol.
2. **Given** multiple timeframes receive candle close events, **when** scanning runs, **then** each timeframe loop runs independently in its own thread without blocking other timeframes.
3. **Given** a candle close event is received, **when** the scanner processes it, **then** candle close detection has < 2 second latency from event receipt to pattern detection completion (per symbol).
4. **Given** a candle close event is received for a timeframe, **when** all watchlist symbols are processed, **then** the system processes all 20 symbols within 5 seconds per candle close.
5. **Given** pattern detection results are produced, **when** results are collected, **then** each result includes the originating timeframe, symbol, pattern name, direction, and confidence score.
6. **Given** the scanner is stopped, **when** shutdown is called, **then** all threads terminate cleanly within 2 seconds without deadlocks.

## Tasks / Subtasks

- [x] Task 1: Create `ScannerConfig` frozen dataclass (AC: #1, #2)
  - [x] 1.1: Define frozen dataclass with fields: timeframes (tuple[str, ...], default ("5m", "15m", "1h")), max_workers (int, default 3), scan_timeout_seconds (int, default 5)
  - [x] 1.2: Add `defaults()` and `from_database(session)` classmethods
  - [x] 1.3: Write TDD tests for defaults, from_database with mock, DB error fallback, frozen immutability
- [x] Task 2: Create `ScanResult` frozen dataclass (AC: #5)
  - [x] 2.1: Define frozen dataclass with fields: timeframe (str), symbol (str), patterns (tuple of PatternResult/ChartPatternResult), scan_duration_ms (float), timestamp (datetime)
  - [x] 2.2: Write TDD tests for creation and immutability
- [x] Task 3: Implement `TimeframeScanner` class (AC: #1, #2, #3, #4)
  - [x] 3.1: Create `TimeframeScanner.__init__(self, detector: PatternDetector, config: ScannerConfig | None = None)`
  - [x] 3.2: Implement `scan_timeframe(self, timeframe: str, candles: dict[str, list[CandleData]]) -> list[ScanResult]` — runs pattern detection on all symbols for one timeframe, returns results
  - [x] 3.3: Implement `scan_all_timeframes(self, candle_groups: dict[str, dict[str, list[CandleData]]]) -> dict[str, list[ScanResult]]` — dispatches each timeframe to a separate thread via ThreadPoolExecutor, returns {timeframe: results}
  - [x] 3.4: Implement `start(self)` and `stop(self)` for lifecycle management (AC: #6)
  - [x] 3.5: Write TDD tests: single timeframe scan, multi-timeframe concurrent scan, thread independence, performance (<2s per symbol, <5s for 20 symbols), clean shutdown
- [x] Task 4: Create scanner config seed data (AC: #1)
  - [x] 4.1: Create seed file at `database/seeds/scanner_config.sql` with scanner parameters
- [x] Task 5: Run all tests and verify zero regressions (AC: #3, #4)
  - [x] 5.1: Run full test suite — all 451+ existing tests must pass (485 passed, 0 failed, 2 skipped)
  - [x] 5.2: Verify new tests pass (target: 20+ new tests) — 34 new tests passing

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/timeframe_scanner.py` — scanning infrastructure module. NOT in `backend/core/execution/` (signal processors are Epic 3.2+ scope).
- **Follow Story 2.5/2.6 patterns exactly**:
  - Frozen dataclass for config (`ScannerConfig`) with `defaults()` + `from_database(session)` classmethods
  - Frozen dataclass for result (`ScanResult`)
  - Thread safety via frozen dataclasses (no mutable state in results)
  - Scanner class accepts PatternDetector + optional config
  - Backward compatible: `TimeframeScanner(detector)` with no config uses defaults
- **Reuse existing types**: Import `CandleData`, `PatternResult`, `ChartPatternResult`, `PatternDetector` from `backend/core/pattern_detector.py`. Both `CandleData` and `PatternResult` already have `timeframe: str` field — do NOT recreate.
- **Threading model**: Use `concurrent.futures.ThreadPoolExecutor` (not raw `threading.Thread`) for managed lifecycle and Future-based result collection. One thread per timeframe, max 3 workers.
- **Candle input pattern**: Candles are passed as input parameters (same as ORBSetupDetector). The scanner does NOT manage WebSocket connections or candle formation — those are upstream concerns.
  - `scan_timeframe(timeframe, candles)` — candles is `dict[str, list[CandleData]]` mapping symbol → candle history
  - `scan_all_timeframes(candle_groups)` — candle_groups is `dict[str, dict[str, list[CandleData]]]` mapping timeframe → {symbol → candles}
- **Pattern detection call**: For each symbol in a timeframe, call the existing `PatternDetector` methods:
  - `detect_single(candle)` for single-candle patterns
  - `detect_dual(prev, curr)` for dual-candle patterns
  - `detect_triple(first, second, third)` for triple-candle patterns
  - `detect_chart_patterns(candles)` for chart patterns (needs 20+ candles)
  - `detect_fake_breakouts(prev, curr, support_levels, resistance_levels)` for fake breakouts (pass empty S/R if not available)
  - Collect ALL results into `ScanResult.patterns` tuple
- **Module-level constants** for defaults (matching seed file):
  ```python
  DEFAULT_TIMEFRAMES = ("5m", "15m", "1h")
  DEFAULT_MAX_WORKERS = 3
  DEFAULT_SCAN_TIMEOUT = 5
  ```
- **Lifecycle management**: `start()` creates the ThreadPoolExecutor, `stop()` calls `executor.shutdown(wait=True, cancel_futures=True)`. The scanner should be usable without start/stop for one-shot `scan_all_timeframes` calls (executor created ad-hoc if not started).

### Data Flow

```
candle_groups: {
    "5m": {"RELIANCE": [candle1, candle2, ...], "TCS": [...]},
    "15m": {"RELIANCE": [candle1, candle2, ...], "TCS": [...]},
    "1h":  {"RELIANCE": [candle1, candle2, ...], "TCS": [...]},
}
    ↓ scan_all_timeframes()
    ↓ ThreadPoolExecutor dispatches 3 threads
    ↓ Each thread calls scan_timeframe(tf, candles[tf])
    ↓ Each symbol gets pattern detection (single, dual, triple, chart, fake breakout)
    ↓
results: {
    "5m": [ScanResult(symbol="RELIANCE", patterns=(...), ...), ...],
    "15m": [...],
    "1h": [...],
}
```

### Seed Data

Create `database/seeds/scanner_config.sql`:
```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('scanner_timeframes', '5m,15m,1h', 'string', 'scanner', NULL, NULL, '5m,15m,1h', 'Comma-separated list of active scanning timeframes', TRUE),
    ('scanner_max_workers', '3', 'int', 'scanner', 1, 6, '3', 'Max concurrent scanning threads', TRUE),
    ('scanner_scan_timeout', '5', 'int', 'scanner', 1, 30, '5', 'Max seconds per timeframe scan batch', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Testing Standards

- **Separate test file**: `tests/test_timeframe_scanner.py`
- **TDD approach**: Write tests first (RED), implement (GREEN), refactor
- **Test categories**:
  - ScannerConfig defaults, from_database, error fallback, frozen immutability
  - ScanResult creation and immutability
  - Single timeframe scan with PatternDetector (mock or real)
  - Multi-timeframe concurrent scan verifying thread independence
  - Thread independence: verify different timeframes execute concurrently (use timing assertions)
  - Performance: < 2s per symbol, < 5s for 20 symbols across a timeframe
  - Clean shutdown: verify threads terminate within 2s
  - Empty candle groups return empty results
  - Single symbol with insufficient candles (< 3 for triple, < 20 for chart) — partial detection
- **PatternDetector in tests**: Use real `PatternDetector()` (default config) — it's pure Python with no external dependencies. No need to mock it.
- **Thread independence test**: Submit 3 timeframe scans simultaneously with a short sleep in one and verify others complete independently.

### What NOT To Do

- Do NOT implement timeframe priority hierarchy (Story 3.2)
- Do NOT implement execution_lock or conflict prevention (Story 3.2)
- Do NOT implement exit windows or position duration tracking (Story 3.3)
- Do NOT implement EMA calculation or configuration (Story 3.4)
- Do NOT implement confidence scoring (Stories 3.5-3.7)
- Do NOT implement order execution or broker integration (Epic 4)
- Do NOT implement WebSocket candle formation — candles are passed as input
- Do NOT implement market session gating — this is a pure scanning module
- Do NOT create signal_processor_*.py files — those are Epic 3.2+ scope
- Do NOT add APScheduler or candle close timing logic — upstream concern

### Project Structure Notes

- `backend/core/timeframe_scanner.py` — New file (scanner class + dataclasses)
- `database/seeds/scanner_config.sql` — New file (config parameters)
- `tests/test_timeframe_scanner.py` — New file (all tests)
- No modifications to existing files required

### Previous Story Intelligence (Story 2.6)

Key learnings to apply:
- **Frozen dataclass config pattern proven** — `defaults()` + `from_database(session)` with `_DB_PARAM_MAP` for explicit DB name mapping
- **from_database must handle errors** — try/except with logger.warning, return defaults on failure
- **Use `cls(**db_values)`** — dataclass defaults handle missing fields automatically
- **Module-level constants must match seed values** — prevents drift between code and DB
- **CandleData import from pattern_detector** — always import, never recreate
- **Proper type annotations** — use `list[CandleData]`, not bare `"list"`
- **Guard against bad data** — zero/negative checks, malformed config fallbacks
- **pytest.raises for exception tests** — not manual try/except
- **All 451 existing tests must pass** after implementation

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Epic 3, Story 3.1]
- [Source: _bmad-output/planning-artifacts/architecture.md - Multi-Timeframe Coordination, Concurrency Model]
- [Source: _bmad-output/implementation-artifacts/2-6-orb-setup-preparation.md - Dev learnings]
- [Source: backend/core/pattern_detector.py - CandleData, PatternResult, ChartPatternResult, PatternDetector]
- [Source: backend/core/orb_detector.py - ORBConfig, ORBSetupDetector patterns]

## Change Log

- 2026-03-08: Initial TDD implementation of timeframe scanner module (34 tests)
- 2026-03-08: Code review fixes — H1: added actual Doji pattern detection tests; M1: per-symbol error handling in scan_timeframe; M2: start() uses wait=True for safe shutdown; M3: removed unused imports; L1: filter empty timeframe strings; L2: tightened thread independence assertion (37 tests)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed test helper `_make_candle_sequence`: timestamp minute overflow when `i * 5 >= 60` — added hour rollover calculation

### Completion Notes List

- ScannerConfig frozen dataclass with 3 fields (timeframes, max_workers, scan_timeout_seconds) + defaults() + from_database(session) classmethods
- from_database handles DB errors gracefully with fallback to defaults, uses explicit _DB_PARAM_MAP for param name mapping
- Timeframes field parsed from comma-separated string in DB to tuple[str, ...]
- ScanResult frozen dataclass with 5 fields (timeframe, symbol, patterns, scan_duration_ms, timestamp)
- TimeframeScanner with scan_timeframe() for single timeframe and scan_all_timeframes() for concurrent dispatch
- ThreadPoolExecutor with configurable max_workers (default 3), one thread per timeframe
- Lifecycle management: start()/stop() for managed executor, ad-hoc executor for one-shot use
- Pattern detection calls all 5 methods: detect_single_patterns, detect_dual_patterns, detect_triple_patterns, detect_chart_patterns, detect_fake_breakouts
- Graceful handling of insufficient candles (1 candle → single only, 2 → single+dual, 3+ → all, chart needs 20-50)
- Fake breakouts called with empty S/R lists when levels not available
- 3 seed parameters in system_config with ON CONFLICT DO NOTHING
- 37 new tests covering all ACs including performance (<2s per symbol, <5s for 20 symbols), thread independence, clean shutdown, actual pattern detection verification, per-symbol error resilience
- Full suite: 488 passed, 0 failed, 2 skipped — zero regressions

### File List

- backend/core/timeframe_scanner.py (new)
- database/seeds/scanner_config.sql (new)
- tests/test_timeframe_scanner.py (new)
