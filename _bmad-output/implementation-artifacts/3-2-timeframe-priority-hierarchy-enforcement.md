# Story 3.2: Timeframe Priority Hierarchy Enforcement

Status: review

## Story

As a trading algorithm,
I want 1H patterns to override 15M patterns, and 15M to override 5M,
so that higher-timeframe signals take precedence in trade decisions.

## Acceptance Criteria

1. **Given** patterns are detected on multiple timeframes for the same symbol, **when** the system evaluates trade entry, **then** a 1H pattern blocks conflicting 15M and 5M signals for that symbol.
2. **Given** patterns are detected on 15M and 5M for the same symbol, **when** the system evaluates trade entry, **then** a 15M pattern blocks conflicting 5M signals for that symbol.
3. **Given** a symbol has patterns only on lower timeframes, **when** no higher-timeframe pattern exists for that symbol, **then** the lower-timeframe patterns are marked ACTIVE and eligible for trading.
4. **Given** multiple timeframes produce signals simultaneously, **when** the coordinator processes them, **then** the `execution_lock` ensures only one timeframe can acquire the lock for order placement at a time.
5. **Given** a higher-timeframe pattern was detected in a previous scan cycle, **when** a lower-timeframe scan runs before the next higher-timeframe scan, **then** the lower-timeframe signals are still blocked by the registered active signal.
6. **Given** scan results are resolved, **when** signals are categorized, **then** each signal is tagged with status ("ACTIVE" or "SKIPPED") and skip reason (e.g., "Blocked by 1h signal").

## Tasks / Subtasks

- [x] Task 1: Create `TimeframePriorityConfig` frozen dataclass (AC: #1, #2)
  - [x] 1.1: Define frozen dataclass with field: `priorities` mapping timeframe → priority level as `tuple[tuple[str, int], ...]` (frozen dict alternative), default `(("1h", 3), ("15m", 2), ("5m", 1))`
  - [x] 1.2: Add `defaults()` and `from_database(session)` classmethods (follow ScannerConfig pattern from Story 3.1)
  - [x] 1.3: Add `get_priority(timeframe: str) -> int` method returning priority level (0 for unknown timeframes)
  - [x] 1.4: Write TDD tests for defaults, from_database with mock, DB error fallback, frozen immutability, get_priority
- [x] Task 2: Create `PrioritizedSignal` frozen dataclass (AC: #6)
  - [x] 2.1: Define frozen dataclass with fields: scan_result (ScanResult), priority (int), status (str — "ACTIVE" or "SKIPPED"), skip_reason (str — "" or "Blocked by 1h signal")
  - [x] 2.2: Write TDD tests for creation, immutability, status values
- [x] Task 3: Implement `TimeframeCoordinator` class (AC: #1, #2, #3, #4, #5)
  - [x] 3.1: Create `TimeframeCoordinator.__init__(self, config: TimeframePriorityConfig | None = None)` with `_execution_lock` (threading.Lock), `_active_signals` (dict), `_state_lock` (threading.Lock)
  - [x] 3.2: Implement `resolve_conflicts(self, scan_results: dict[str, list[ScanResult]]) -> list[PrioritizedSignal]` — groups results by symbol across timeframes, applies priority hierarchy: highest-priority timeframe with non-empty patterns blocks lower-TF results for same symbol. Also checks `_active_signals` for cross-cycle conflicts.
  - [x] 3.3: Implement `register_active_signal(self, symbol: str, timeframe: str) -> None` — thread-safe registration of active signals (higher priority overrides lower)
  - [x] 3.4: Implement `clear_active_signal(self, symbol: str) -> None` and `clear_all_signals(self) -> None` — thread-safe signal clearing
  - [x] 3.5: Implement `get_active_signals(self) -> dict[str, str]` — thread-safe copy of active signals (symbol → timeframe)
  - [x] 3.6: Expose `execution_lock` property (threading.Lock) for future order placement mutual exclusion (AC: #4)
  - [x] 3.7: Write TDD tests: same-cycle conflict resolution, cross-cycle active signal blocking, no-conflict pass-through, execution_lock mutual exclusion, thread-safe signal registration, empty results
- [x] Task 4: Create priority config seed data (AC: #1)
  - [x] 4.1: Create seed file at `database/seeds/timeframe_priority_config.sql` with priority parameters
- [x] Task 5: Run all tests and verify zero regressions (AC: #1-#6)
  - [x] 5.1: Run full test suite — all 488+ existing tests must pass (522 passed, 0 failed, 2 skipped)
  - [x] 5.2: Verify new tests pass (target: 20+ new tests) — 34 new tests passing

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/execution/timeframe_coordinator.py` — this is the multi-timeframe coordination layer. Must create `backend/core/execution/__init__.py` (empty).
- **Follow Story 3.1 patterns exactly**:
  - Frozen dataclass for config (`TimeframePriorityConfig`) with `defaults()` + `from_database(session)` classmethods
  - Frozen dataclass for result (`PrioritizedSignal`)
  - Thread safety via `_state_lock` for mutable `_active_signals` dict
  - Coordinator class accepts optional config: `TimeframeCoordinator(config=None)`
  - Backward compatible: `TimeframeCoordinator()` with no args uses defaults
- **Import from Story 3.1**: Import `ScanResult` from `backend.core.timeframe_scanner`. Do NOT recreate.
- **Conflict definition**: ANY higher-timeframe pattern for the same symbol blocks ALL lower-timeframe patterns for that symbol. This aligns with architecture: "If higher-timeframe trade is active, lower-timeframe signals are logged but not executed (tagged 'SKIPPED - Higher TF active')". Direction-based filtering is NOT in scope (too complex for base priority system — can be refined later).
- **Priority levels**: 1H=3 (highest), 15M=2, 5M=1 (lowest). Default mapping stored as `tuple[tuple[str, int], ...]` for frozen dataclass compatibility.
- **Two conflict resolution modes**:
  1. **Same-cycle**: `resolve_conflicts()` groups scan results by symbol across timeframes. Highest-priority TF with non-empty patterns wins.
  2. **Cross-cycle**: `_active_signals` dict persists signals across scan cycles. `resolve_conflicts()` checks both current results AND active signals.
- **Thread safety model**:
  - `_execution_lock` (threading.Lock) — for future order placement mutual exclusion. Exposed via property. NOT used internally by the coordinator — provided for Epic 4 consumption.
  - `_state_lock` (threading.Lock) — internal lock protecting `_active_signals` dict. Used by register/clear/get methods.
- **Module-level constants** for defaults (matching seed file):
  ```python
  DEFAULT_PRIORITIES = (("1h", 3), ("15m", 2), ("5m", 1))
  ```
- **`_DB_PARAM_MAP`** pattern for explicit DB name mapping:
  ```python
  _DB_PARAM_MAP: dict[str, str] = {
      "timeframe_priority_1h": "priority_1h",
      "timeframe_priority_15m": "priority_15m",
      "timeframe_priority_5m": "priority_5m",
  }
  ```
  Note: Since priorities is a compound field (tuple of tuples), `from_database` should reconstruct it from individual DB parameters `timeframe_priority_1h=3`, `timeframe_priority_15m=2`, `timeframe_priority_5m=1`.

### Conflict Resolution Algorithm

```
resolve_conflicts(scan_results):
    1. Build symbol_map: {symbol → [(timeframe, priority, scan_result), ...]}
       - From current scan_results (grouped by timeframe → list of ScanResult)
       - Include _active_signals for cross-cycle checking
    2. For each symbol in symbol_map:
       a. Sort by priority DESC
       b. Find highest-priority entry that has patterns (non-empty)
       c. If found:
          - That entry → PrioritizedSignal(status="ACTIVE")
          - All lower-priority entries → PrioritizedSignal(status="SKIPPED",
              skip_reason=f"Blocked by {winning_tf} signal")
       d. If no entry has patterns:
          - All entries → PrioritizedSignal(status="ACTIVE") (no conflict)
    3. Return flat list of PrioritizedSignal
```

### Data Flow

```
scan_all_timeframes() output (from Story 3.1):
{
    "5m": [ScanResult(symbol="RELIANCE", patterns=(...)), ScanResult(symbol="TCS", ...)],
    "15m": [ScanResult(symbol="RELIANCE", patterns=()), ScanResult(symbol="TCS", patterns=(...))],
    "1h": [ScanResult(symbol="RELIANCE", patterns=(...)), ScanResult(symbol="TCS", ...)],
}
    ↓ resolve_conflicts()
    ↓ Group by symbol, apply priority hierarchy
    ↓
[
    PrioritizedSignal(scan_result=RELIANCE/1h, priority=3, status="ACTIVE", skip_reason=""),
    PrioritizedSignal(scan_result=RELIANCE/15m, priority=2, status="SKIPPED", skip_reason="Blocked by 1h signal"),
    PrioritizedSignal(scan_result=RELIANCE/5m, priority=1, status="SKIPPED", skip_reason="Blocked by 1h signal"),
    PrioritizedSignal(scan_result=TCS/15m, priority=2, status="ACTIVE", skip_reason=""),
    PrioritizedSignal(scan_result=TCS/5m, priority=1, status="SKIPPED", skip_reason="Blocked by 15m signal"),
    PrioritizedSignal(scan_result=TCS/1h, priority=3, status="ACTIVE", skip_reason=""),  # no patterns, no blocking
]
```

Note: ScanResults with empty patterns tuples do NOT block lower timeframes — only results WITH detected patterns trigger blocking.

### Seed Data

Create `database/seeds/timeframe_priority_config.sql`:
```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('timeframe_priority_1h', '3', 'int', 'timeframe_priority', 1, 10, '3', 'Priority level for 1H timeframe (highest)', TRUE),
    ('timeframe_priority_15m', '2', 'int', 'timeframe_priority', 1, 10, '2', 'Priority level for 15M timeframe', TRUE),
    ('timeframe_priority_5m', '1', 'int', 'timeframe_priority', 1, 10, '1', 'Priority level for 5M timeframe (lowest)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Testing Standards

- **Separate test file**: `tests/test_timeframe_coordinator.py`
- **TDD approach**: Write tests first (RED), implement (GREEN), refactor
- **Test categories**:
  - TimeframePriorityConfig defaults, from_database, error fallback, frozen immutability, get_priority
  - PrioritizedSignal creation and immutability
  - **Same-cycle conflict resolution**:
    - Single symbol on one TF only → ACTIVE
    - Same symbol on 1H + 5M (both with patterns) → 1H ACTIVE, 5M SKIPPED
    - Same symbol on 15M + 5M (both with patterns) → 15M ACTIVE, 5M SKIPPED
    - Same symbol on 1H + 15M + 5M (all with patterns) → 1H ACTIVE, others SKIPPED
    - Different symbols on different TFs → all ACTIVE (no conflict)
    - Higher TF with empty patterns does NOT block lower TF
    - Multiple symbols with mixed conflicts
  - **Cross-cycle conflict resolution**:
    - Active signal registered from previous cycle blocks current lower-TF scan
    - Cleared active signal no longer blocks
  - **Active signal management**:
    - Register overwrites only if higher priority
    - Clear removes signal
    - clear_all empties everything
    - get_active_signals returns copy (not reference)
    - Thread-safe concurrent registration
  - **execution_lock**:
    - Lock is a threading.Lock instance
    - Lock prevents concurrent acquisition (use threads to verify)
  - Empty scan results return empty list
- **Use real ScanResult from Story 3.1** — import and construct with real data
- **Thread safety test**: Use ThreadPoolExecutor with 3+ workers doing concurrent register/clear to verify no data races

### What NOT To Do

- Do NOT implement order execution or broker integration (Epic 4)
- Do NOT implement exit windows or position duration tracking (Story 3.3)
- Do NOT implement EMA calculation or configuration (Story 3.4)
- Do NOT implement confidence scoring (Stories 3.5-3.7)
- Do NOT modify `backend/core/timeframe_scanner.py` — Story 3.1 is complete
- Do NOT implement direction-based conflict filtering — the base system blocks ALL lower-TF signals when higher-TF has patterns for same symbol
- Do NOT create signal_processor_5m/15m/1h.py files — those are future scope
- Do NOT implement WebSocket or candle formation — upstream concern
- Do NOT implement position tracking — Epic 4 scope
- Do NOT use the execution_lock internally — it's exposed for Epic 4's order placement

### Project Structure Notes

- `backend/core/execution/__init__.py` — New file (empty, creates package)
- `backend/core/execution/timeframe_coordinator.py` — New file (coordinator class + dataclasses)
- `database/seeds/timeframe_priority_config.sql` — New file (config parameters)
- `tests/test_timeframe_coordinator.py` — New file (all tests)
- No modifications to existing files required

### Previous Story Intelligence (Story 3.1)

Key learnings to apply:
- **Frozen dataclass config pattern proven** — `defaults()` + `from_database(session)` with `_DB_PARAM_MAP` for explicit DB name mapping
- **from_database must handle errors** — try/except with logger.warning, return defaults on failure
- **Use `cls(**db_values)`** — dataclass defaults handle missing fields automatically
- **Module-level constants must match seed values** — prevents drift between code and DB
- **Import types from existing modules** — `ScanResult` from `timeframe_scanner`, `CandleData`/`PatternResult` from `pattern_detector`
- **Per-symbol error handling** — wrap operations in try/except to prevent one bad result from crashing everything
- **time.monotonic()** for performance measurement
- **ThreadPoolExecutor pattern** — managed lifecycle with start/stop or ad-hoc creation
- **Test helper `_make_candle_sequence`** — use hour rollover for timestamps: `hour = 10 + (i * 5) // 60, minute = (i * 5) % 60`
- **Use real PatternDetector()** in tests — pure Python, no external dependencies
- **pytest.raises for immutability** — not manual try/except
- **All 488 existing tests must pass** after implementation

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Epic 3, Story 3.2]
- [Source: _bmad-output/planning-artifacts/architecture.md - Multi-Timeframe Coordination, Concurrency Model, execution_lock]
- [Source: _bmad-output/implementation-artifacts/3-1-independent-timeframe-scanning-loops.md - Dev learnings]
- [Source: backend/core/timeframe_scanner.py - ScanResult, ScannerConfig, TimeframeScanner]
- [Source: backend/core/pattern_detector.py - PatternResult, ChartPatternResult, Direction]

## Change Log

- 2026-03-08: Initial TDD implementation of timeframe priority hierarchy enforcement (34 tests)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- No issues encountered during implementation

### Completion Notes List

- TimeframePriorityConfig frozen dataclass with priorities as tuple[tuple[str, int], ...] + defaults() + from_database(session) classmethods
- from_database handles DB errors gracefully with fallback to defaults, uses _DB_PARAM_MAP for param name mapping
- from_database reconstructs priorities tuple from individual DB params (timeframe_priority_1h/15m/5m), sorted by priority DESC
- get_priority() method returns priority level for known timeframes, 0 for unknown
- PrioritizedSignal frozen dataclass wrapping ScanResult with priority, status (ACTIVE/SKIPPED), skip_reason
- TimeframeCoordinator with resolve_conflicts() for same-cycle + cross-cycle conflict resolution
- resolve_conflicts groups scan results by symbol across timeframes, highest-priority TF with non-empty patterns blocks lower
- Cross-cycle active signal tracking via _active_signals dict with _state_lock protection
- register_active_signal enforces higher-priority-wins: lower priority cannot override existing higher
- clear_active_signal and clear_all_signals for signal lifecycle management
- get_active_signals returns copy (not reference) for thread safety
- execution_lock exposed as property (threading.Lock) for Epic 4 order placement mutual exclusion
- 3 seed parameters in system_config with ON CONFLICT DO NOTHING
- 34 new tests covering all 6 ACs: same-cycle conflicts, cross-cycle blocking, no-conflict pass-through, execution_lock mutual exclusion, thread-safe concurrent registration, empty results
- Full suite: 522 passed, 0 failed, 2 skipped — zero regressions

### File List

- backend/core/execution/__init__.py (new)
- backend/core/execution/timeframe_coordinator.py (new)
- database/seeds/timeframe_priority_config.sql (new)
- tests/test_timeframe_coordinator.py (new)
