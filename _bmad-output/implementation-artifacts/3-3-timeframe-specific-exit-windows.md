# Story 3.3: Timeframe-Specific Exit Windows

Status: done

## Story

As a trading algorithm,
I want different exit windows for each timeframe (5M=15min, 15M=60min, 1H=4hr),
so that positions match the timeframe's expected duration.

## Acceptance Criteria

1. **Given** a position is opened on a 5M timeframe signal, **when** the position reaches 15 minutes (3 candles) without another exit triggering, **then** the system marks it eligible for MAX_TIME_EXIT.
2. **Given** a position is opened on a 15M timeframe signal, **when** the position reaches 60 minutes (4 candles) without another exit triggering, **then** the system marks it eligible for MAX_TIME_EXIT.
3. **Given** a position is opened on a 1H timeframe signal, **when** the position reaches 4 hours (4 candles) without another exit triggering, **then** the system marks it eligible for MAX_TIME_EXIT.
4. **Given** an exit window check is performed, **when** the position duration exceeds the configured window, **then** the result includes exit reason "MAX_TIME_EXIT" and the timeframe that triggered it.
5. **Given** the exit window durations are stored in the database, **when** the system loads configuration, **then** it reads from `system_config` with fallback to code defaults on DB error.
6. **Given** an exit window check is performed, **when** the position duration is within the configured window, **then** the result indicates no exit is needed (eligible=False).

## Tasks / Subtasks

- [x] Task 1: Create `ExitWindowConfig` frozen dataclass (AC: #1, #2, #3, #5)
  - [x] 1.1: Define frozen dataclass with field: `windows` mapping timeframe → max duration in minutes as `tuple[tuple[str, int], ...]` (frozen dict alternative), default `(("5m", 15), ("15m", 60), ("1h", 240))`
  - [x] 1.2: Add `defaults()` and `from_database(session)` classmethods (follow ScannerConfig/TimeframePriorityConfig pattern from Stories 3.1/3.2)
  - [x] 1.3: Add `get_window_minutes(timeframe: str) -> int` method returning max duration in minutes (0 for unknown timeframes)
  - [x] 1.4: Write TDD tests for defaults, from_database with mock, DB error fallback, frozen immutability, get_window_minutes, custom config
- [x] Task 2: Create `ExitWindowResult` frozen dataclass (AC: #4, #6)
  - [x] 2.1: Define frozen dataclass with fields: `symbol` (str), `timeframe` (str), `eligible` (bool), `exit_reason` (str — "" or "MAX_TIME_EXIT"), `elapsed_minutes` (float), `window_minutes` (int)
  - [x] 2.2: Write TDD tests for creation (eligible and not-eligible), immutability
- [x] Task 3: Implement `ExitWindowChecker` class (AC: #1, #2, #3, #4, #6)
  - [x] 3.1: Create `ExitWindowChecker.__init__(self, config: ExitWindowConfig | None = None)`
  - [x] 3.2: Implement `check_exit_window(self, symbol: str, timeframe: str, entry_time: datetime, current_time: datetime) -> ExitWindowResult` — calculates elapsed minutes, compares against configured window for the timeframe
  - [x] 3.3: Implement `check_multiple(self, positions: list[dict]) -> list[ExitWindowResult]` — batch check for multiple positions, each dict has keys: symbol, timeframe, entry_time. Uses current time internally. Per-position error handling (try/except).
  - [x] 3.4: Write TDD tests: 5m window exceeded, 5m window not exceeded, 15m window exceeded, 15m window not exceeded, 1h window exceeded, 1h window not exceeded, exact boundary (at window = not eligible), unknown timeframe returns 0 window (immediately eligible), multiple positions batch check, per-position error resilience
- [x] Task 4: Create exit window seed data (AC: #5)
  - [x] 4.1: Create seed file at `database/seeds/exit_window_config.sql` with exit window parameters
- [x] Task 5: Run all tests and verify zero regressions (AC: #1-#6)
  - [x] 5.1: Run full test suite — all 522+ existing tests must pass (546 passed, 0 failed, 2 skipped)
  - [x] 5.2: Verify new tests pass (target: 20+ new tests) — 24 new tests passing

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/execution/exit_window.py` — this is the exit window configuration and checking layer. The `backend/core/execution/` package already exists (created by Story 3.2).
- **Follow Stories 3.1/3.2 patterns exactly**:
  - Frozen dataclass for config (`ExitWindowConfig`) with `defaults()` + `from_database(session)` classmethods
  - Frozen dataclass for result (`ExitWindowResult`)
  - Class accepts optional config: `ExitWindowChecker(config=None)`
  - Backward compatible: `ExitWindowChecker()` with no args uses defaults
- **No imports needed from Stories 3.1/3.2** — this module is self-contained. It does NOT depend on `ScanResult`, `PrioritizedSignal`, or `TimeframeCoordinator`. It only needs `datetime` and standard library.
- **This is NOT the exit manager** — `ExitWindowChecker` only checks whether a position has exceeded its time window. It does NOT close positions, place orders, or interact with brokers. The actual exit execution is Epic 4/10 scope (`backend/core/exit_manager.py`).
- **Exit window definition**: The maximum time a position should be held based on the timeframe that triggered the trade signal. After this time, the position becomes eligible for MAX_TIME_EXIT.
- **Module-level constants** for defaults (matching seed file):
  ```python
  DEFAULT_EXIT_WINDOWS = (("5m", 15), ("15m", 60), ("1h", 240))
  ```
- **`_DB_PARAM_MAP`** pattern for explicit DB name mapping:
  ```python
  _DB_PARAM_MAP: dict[str, str] = {
      "exit_window_5m": "5m",
      "exit_window_15m": "15m",
      "exit_window_1h": "1h",
  }
  ```
  Note: Since windows is a compound field (tuple of tuples), `from_database` should reconstruct it from individual DB parameters `exit_window_5m=15`, `exit_window_15m=60`, `exit_window_1h=240`.

### Exit Window Check Algorithm

```
check_exit_window(symbol, timeframe, entry_time, current_time):
    1. Get window_minutes from config for the timeframe
    2. Calculate elapsed_minutes = (current_time - entry_time).total_seconds() / 60
    3. If window_minutes == 0 (unknown TF): return ExitWindowResult(eligible=True, exit_reason="MAX_TIME_EXIT", ...)
    4. If elapsed_minutes > window_minutes: return ExitWindowResult(eligible=True, exit_reason="MAX_TIME_EXIT", ...)
    5. Else: return ExitWindowResult(eligible=False, exit_reason="", ...)
```

**Important**: Use strict greater-than (`>`) for the comparison, NOT greater-than-or-equal. At exactly the window boundary, the position is NOT yet eligible (it needs to exceed the window).

### Data Flow

```
Future integration (NOT in scope for this story):

TradeManager (Epic 4) opens position → records entry_time + timeframe
    ↓
On each candle close, ExitWindowChecker.check_exit_window(symbol, tf, entry_time, now)
    ↓
ExitWindowResult(eligible=True, exit_reason="MAX_TIME_EXIT")
    ↓
ExitManager (Epic 10) executes the close order
```

### Seed Data

Create `database/seeds/exit_window_config.sql`:
```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_window_5m', '15', 'int', 'exit_windows', 5, 60, '15', 'Max position duration in minutes for 5M timeframe signals (3 candles)', TRUE),
    ('exit_window_15m', '60', 'int', 'exit_windows', 15, 240, '60', 'Max position duration in minutes for 15M timeframe signals (4 candles)', TRUE),
    ('exit_window_1h', '240', 'int', 'exit_windows', 60, 480, '240', 'Max position duration in minutes for 1H timeframe signals (4 candles)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Testing Standards

- **Separate test file**: `tests/test_exit_window.py`
- **TDD approach**: Write tests first (RED), implement (GREEN), refactor
- **Test categories**:
  - ExitWindowConfig defaults, from_database, error fallback, frozen immutability, get_window_minutes, custom config
  - ExitWindowResult creation (eligible and not-eligible) and immutability
  - **Exit window checks (core tests)**:
    - 5M position at 14 minutes → not eligible
    - 5M position at 16 minutes → eligible with "MAX_TIME_EXIT"
    - 15M position at 59 minutes → not eligible
    - 15M position at 61 minutes → eligible with "MAX_TIME_EXIT"
    - 1H position at 239 minutes → not eligible
    - 1H position at 241 minutes → eligible with "MAX_TIME_EXIT"
    - Exact boundary: 5M at exactly 15 minutes → NOT eligible (strict >)
    - Unknown timeframe returns window=0 → immediately eligible
    - Multiple positions batch check with mixed results
    - Batch check with one bad position doesn't crash others (per-position error handling)
  - Empty positions list returns empty list
- **Use `datetime` directly** — construct entry_time and current_time with known deltas for deterministic tests. Do NOT use `time.sleep()` or `datetime.now()` in tests.
- **pytest.raises for immutability** — not manual try/except
- **All 522 existing tests must pass** after implementation

### What NOT To Do

- Do NOT implement position opening/closing or order execution (Epic 4)
- Do NOT implement the full 6-priority exit framework (Epic 10 — `backend/core/exit_manager.py`)
- Do NOT implement stop loss, trailing stop, ATR targets, or S/R exits (Epic 4/10)
- Do NOT modify `backend/core/execution/timeframe_coordinator.py` — Story 3.2 is complete
- Do NOT modify `backend/core/timeframe_scanner.py` — Story 3.1 is complete
- Do NOT create position/trade models or DB tables (Epic 4 scope)
- Do NOT use `datetime.now()` in the checker — accept `current_time` as parameter for testability
- Do NOT interact with brokers or WebSockets — this is pure configuration + time math
- Do NOT import from timeframe_scanner or timeframe_coordinator — this module is self-contained

### Project Structure Notes

- `backend/core/execution/exit_window.py` — New file (checker class + dataclasses)
- `database/seeds/exit_window_config.sql` — New file (config parameters)
- `tests/test_exit_window.py` — New file (all tests)
- No modifications to existing files required

### Previous Story Intelligence (Stories 3.1 & 3.2)

Key learnings to apply:
- **Frozen dataclass config pattern proven** — `defaults()` + `from_database(session)` with `_DB_PARAM_MAP` for explicit DB name mapping
- **from_database must handle errors** — try/except with logger.warning, return defaults on failure
- **Use `cls(**db_values)`** — dataclass defaults handle missing fields automatically
- **Module-level constants must match seed values** — prevents drift between code and DB
- **Per-symbol/per-item error handling** — wrap operations in try/except to prevent one bad item from crashing everything (established in Story 3.1 code review, reinforced in Story 3.2 code review)
- **Unused imports cause code review issues** — only import what you actually use
- **from_database should sort output** — Story 3.2 sorts priorities DESC; exit windows should sort by window duration ASC for consistency
- **get_X() method returns 0 for unknown** — established pattern from `get_priority()` returning 0 for unknown timeframes
- **pytest.raises for immutability** — not manual try/except
- **Test helper functions** — keep `_make_*` helpers at module level for reuse across test classes
- **All existing tests must pass** after implementation (current count: 522)

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Epic 3, Story 3.3]
- [Source: _bmad-output/planning-artifacts/architecture.md - Dynamic Exit System, Session State Management, Configuration Manager]
- [Source: _bmad-output/implementation-artifacts/3-1-independent-timeframe-scanning-loops.md - Dev learnings]
- [Source: _bmad-output/implementation-artifacts/3-2-timeframe-priority-hierarchy-enforcement.md - Dev learnings, frozen dataclass pattern]
- [Source: backend/core/execution/timeframe_coordinator.py - Established patterns in execution package]

## Change Log

- 2026-03-08: Initial TDD implementation of timeframe-specific exit windows (24 tests)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- No issues encountered during implementation

### Completion Notes List

- ExitWindowConfig frozen dataclass with windows as tuple[tuple[str, int], ...] + defaults() + from_database(session) classmethods
- from_database handles DB errors gracefully with fallback to defaults, uses _DB_PARAM_MAP for param name mapping
- from_database reconstructs windows tuple from individual DB params (exit_window_5m/15m/1h), sorted by duration ASC
- get_window_minutes() method returns max duration for known timeframes, 0 for unknown
- ExitWindowResult frozen dataclass with symbol, timeframe, eligible, exit_reason, elapsed_minutes, window_minutes
- ExitWindowChecker with check_exit_window() for single position checks and check_multiple() for batch checks
- check_exit_window uses strict greater-than (>) — at exactly the window boundary, position is NOT yet eligible
- Unknown timeframe returns window=0, making position immediately eligible for MAX_TIME_EXIT
- check_multiple accepts current_time as parameter for testability (no datetime.now() usage)
- Per-position error handling in check_multiple — bad positions skipped with logger.warning
- 3 seed parameters in system_config with ON CONFLICT DO NOTHING
- 24 new tests covering all 6 ACs: config defaults/DB/error, result creation/immutability, all 3 TF window checks (exceeded/not), exact boundary, unknown TF, batch check, error resilience
- Full suite: 546 passed, 0 failed, 2 skipped — zero regressions

### File List

- backend/core/execution/exit_window.py (new)
- database/seeds/exit_window_config.sql (new)
- tests/test_exit_window.py (new)
