# Story 10.7: Max Time Exit with 2-Candle Buffer

Status: done

## Story

As a trading algorithm,
I want positions closed at max time + 2 candles if no other exit triggered,
so that positions don't overstay their intended duration.

## Acceptance Criteria

1. **Given** a position is open past its max time window + 2-candle buffer, **When** the max time checker evaluates, **Then** it triggers exit: `should_exit=True`, `exit_price=current_price`, `exit_reason="MAX_TIME"`, `exit_priority=6`.

2. **Given** the total allowed time is `max_time_minutes + buffer_candles × candle_duration`, **When** the checker calculates the deadline, **Then** candle durations are: 5M→5min, 15M→15min, 1H→60min. Total: 5M=15+10=25min, 15M=60+30=90min, 1H=240+120=360min (with default 2-candle buffer).

3. **Given** elapsed time has NOT reached max_time + buffer, **When** the checker evaluates, **Then** `should_exit=False` and evaluation continues (this is P6 — lowest priority, so it only runs if P1-P5 all returned False).

4. **Given** elapsed time is exactly at max_time + buffer, **When** the checker evaluates, **Then** exit IS triggered (inclusive `>=`). The buffer candles have fully closed at this point.

5. **Given** max time config exists in `system_config`, **When** the config is loaded, **Then** `MaxTimeConfig` reads: `exit_max_time_buffer_candles` (int, default 2) — with frozen-dataclass defaults fallback.

6. **Given** `market_data["current_time"]` is None or missing, **When** the checker evaluates, **Then** it returns `should_exit=False` with details `"no_current_time"` — graceful skip.

7. **Given** `position.entry_time` is None or missing, **When** the checker evaluates, **Then** it returns `should_exit=False` with details `"no_entry_time"` — graceful skip.

8. **Given** `market_data["max_time_minutes"]` is None or missing, **When** the checker evaluates, **Then** it returns `should_exit=False` with details `"no_max_time_minutes"` — graceful skip.

9. **Given** an unknown timeframe is encountered (buffer cannot be calculated), **When** the checker evaluates, **Then** it returns `should_exit=False` with details `"unknown_timeframe"` — graceful skip rather than crash.

10. **Given** the max time check is integrated into the exit framework, **When** any higher-priority exit (P1-P5) triggers, **Then** max time (P6) is NOT evaluated (short-circuit, inherited from Story 10.1).

11. **Given** the checker produces a result, **When** details are returned, **Then** the details string includes elapsed minutes, total allowed time, max_time_minutes, and buffer minutes for debugging.

## Tasks / Subtasks

- [x] Task 1: Create `MaxTimeConfig` frozen dataclass (AC: #5, #9)
  - [x] 1.1 Module-level defaults: `_DEFAULT_MAX_TIME_BUFFER_CANDLES = 2`
  - [x] 1.2 `_MAX_TIME_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `_CANDLE_DURATION_MINUTES` dict mapping uppercase timeframe strings to candle duration in minutes: `{"5M": 5, "15M": 15, "1H": 60}`
  - [x] 1.4 `MaxTimeConfig` frozen dataclass with field: `buffer_candles` (int, default 2)
  - [x] 1.5 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
  - [x] 1.6 `get_buffer_minutes(timeframe: str) -> int | None` instance method: returns `buffer_candles × candle_duration` for the timeframe, or `None` for unknown timeframes
- [x] Task 2: Integrate `MaxTimeConfig` into `ExitPriorityChecker` (AC: #5)
  - [x] 2.1 Add `max_time_config: MaxTimeConfig | None = None` keyword parameter to `ExitPriorityChecker.__init__`
  - [x] 2.2 Store as `self.max_time_config`, defaulting to `MaxTimeConfig.defaults()` if None
- [x] Task 3: Replace `_check_max_time` stub with real implementation (AC: #1, #2, #3, #4, #6, #7, #8, #9, #11)
  - [x] 3.1 Get `current_time` from `market_data.get("current_time")` — return `(False, None, "no_current_time")` if None
  - [x] 3.2 Get `entry_time` from `getattr(position, "entry_time", None)` — return `(False, None, "no_entry_time")` if None
  - [x] 3.3 Get `max_time_minutes` from `market_data.get("max_time_minutes")` — return `(False, None, "no_max_time_minutes")` if None
  - [x] 3.4 Get `buffer_minutes` from `self.max_time_config.get_buffer_minutes(position.timeframe)` — return `(False, None, "unknown_timeframe")` if None
  - [x] 3.5 Calculate `total_allowed = max_time_minutes + buffer_minutes`
  - [x] 3.6 Calculate `elapsed_minutes = (current_time - entry_time).total_seconds() / 60`
  - [x] 3.7 If `elapsed_minutes >= total_allowed` → return `(True, current_price, details)`
  - [x] 3.8 Otherwise → return `(False, None, "")`
- [x] Task 4: Create database seed for config params (AC: #5)
  - [x] 4.1 `database/seeds/max_time_config.sql` — 1 config param with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create database migration (AC: #5)
  - [x] 5.1 Migration file 020_add_max_time_config.sql — idempotent INSERT
- [x] Task 6: Create comprehensive tests (all ACs)
  - [x] 6.1 MaxTimeConfig tests: defaults, from_database, partial/empty/error, frozen immutability
  - [x] 6.2 get_buffer_minutes for all 3 timeframes (5M=10, 15M=30, 1H=120 with default buffer=2)
  - [x] 6.3 get_buffer_minutes for unknown timeframe → None
  - [x] 6.4 5M max time exit: elapsed >= 25min → exit triggered (AC #1, #2)
  - [x] 6.5 15M max time exit: elapsed >= 90min → exit triggered (AC #1, #2)
  - [x] 6.6 1H max time exit: elapsed >= 360min → exit triggered (AC #1, #2)
  - [x] 6.7 Elapsed below total allowed → no exit (AC #3)
  - [x] 6.8 Elapsed exactly at total allowed → exit triggered (AC #4, inclusive >=)
  - [x] 6.9 No current_time in market_data → graceful skip (AC #6)
  - [x] 6.10 No entry_time on position → graceful skip (AC #7)
  - [x] 6.11 No max_time_minutes in market_data → graceful skip (AC #8)
  - [x] 6.12 Unknown timeframe → graceful skip (AC #9)
  - [x] 6.13 Short-circuit: higher priority exit triggers first, max time not evaluated (AC #10)
  - [x] 6.14 Details string includes elapsed, total_allowed, max_time, buffer (AC #11)
  - [x] 6.15 Custom buffer_candles (e.g., 3) works correctly
  - [x] 6.16 Integration: max time within full evaluate() pipeline returns exit_priority=6
  - [x] 6.17 Both LONG and SHORT positions trigger max time exit

## Dev Notes

### Critical Architecture Constraints

- **File location**: Modify existing `backend/core/exit_manager.py` — add `MaxTimeConfig` class and replace `_check_max_time` stub. NO new Python source file. The exit framework owns all 6 checker methods.
- **Pure engine pattern**: `_check_max_time()` receives position and market_data. It does NOT query the database, call ExitWindowChecker, or place orders. The caller provides `current_time` and `max_time_minutes` in `market_data`.
- **Frozen dataclasses**: `MaxTimeConfig` MUST use `@dataclass(frozen=True)`.
- **Backward compatibility**: `ExitPriorityChecker.__init__` currently has `config: ExitPriorityConfig | None = None` and `*, atr_target_config: ATRTargetConfig | None = None`. Stories 10.5 and 10.6 may add more keyword params before 10.7 is implemented. Adding `max_time_config` as a keyword-only parameter preserves backward compatibility. Check current `__init__` signature at implementation time.

### Dependency on Story 10.1 (Exit Priority Framework)

Story 10.7 replaces the `_check_max_time` stub in `ExitPriorityChecker`. The framework's evaluate loop, short-circuit, and exception handling are already in place. This story ONLY modifies the checker method and adds the config class.

### Relationship to ExitWindowChecker (Story 3.3)

The `ExitWindowChecker` in `backend/core/execution/exit_window.py` (Story 3.3) provides base exit window durations per timeframe (5M=15min, 15M=60min, 1H=240min). It is a SEPARATE module. The `_check_max_time` method in the exit priority framework adds the **2-candle buffer** on top of that base window.

The **caller** (trade_manager/orchestrator) bridges these by:
```python
# Caller populates market_data before calling evaluate():
exit_window_config = ExitWindowConfig.from_database(session)
max_time_minutes = exit_window_config.get_window_minutes(position.timeframe)
market_data["max_time_minutes"] = max_time_minutes
market_data["current_time"] = datetime.now(tz)
```

The `_check_max_time` checker does NOT import or call `ExitWindowChecker` — it receives `max_time_minutes` as a pre-resolved value.

### 2-Candle Buffer Calculation

The buffer adds extra time after the base exit window, calculated from the candle duration of the position's timeframe:

| Timeframe | Base Window | Candle Duration | Buffer (2 candles) | Total Allowed |
|-----------|-------------|-----------------|--------------------|--------------:|
| 5M        | 15 min      | 5 min           | 10 min             | 25 min        |
| 15M       | 60 min      | 15 min          | 30 min             | 90 min        |
| 1H        | 240 min     | 60 min          | 120 min            | 360 min       |

### Candle Duration Mapping

Candle durations are deterministic from the timeframe string — no DB config needed:

```python
_CANDLE_DURATION_MINUTES: dict[str, int] = {
    "5M": 5,
    "15M": 15,
    "1H": 60,
}
```

### Implementation Reference

```python
def _check_max_time(self, position, market_data: dict):
    current_time = market_data.get("current_time")
    if current_time is None:
        return (False, None, "no_current_time")

    entry_time = getattr(position, "entry_time", None)
    if entry_time is None:
        return (False, None, "no_entry_time")

    max_time_minutes = market_data.get("max_time_minutes")
    if max_time_minutes is None:
        return (False, None, "no_max_time_minutes")

    buffer_minutes = self.max_time_config.get_buffer_minutes(position.timeframe)
    if buffer_minutes is None:
        return (False, None, "unknown_timeframe")

    total_allowed = max_time_minutes + buffer_minutes
    elapsed_minutes = (current_time - entry_time).total_seconds() / 60

    if elapsed_minutes >= total_allowed:
        current_price = market_data.get("current_price")
        return (
            True, current_price,
            f"Max time exit: {elapsed_minutes:.1f}min elapsed, "
            f"allowed={total_allowed}min (max={max_time_minutes}min + buffer={buffer_minutes}min)"
        )

    return (False, None, "")
```

### Config Loading Pattern (Follow Exactly)

```python
_MAX_TIME_DB_PARAM_MAP: dict[str, str] = {
    "exit_max_time_buffer_candles": "buffer_candles",
}
```

Module-level defaults:
```python
_DEFAULT_MAX_TIME_BUFFER_CANDLES = 2
```

Query scope: `WHERE category = 'exit_max_time'`

### get_buffer_minutes() Method

```python
def get_buffer_minutes(self, timeframe: str) -> int | None:
    """Return buffer duration in minutes for a given timeframe."""
    tf = timeframe.upper()
    candle_duration = _CANDLE_DURATION_MINUTES.get(tf)
    if candle_duration is None:
        return None
    return self.buffer_candles * candle_duration
```

### Seed File Config Params

Category: `exit_max_time`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_max_time_buffer_candles', '2', 'int', 'exit_max_time', 0, 10, '2', 'Number of extra candles to wait after max time window before forced exit', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Check `database/schemas/migrations/` at implementation time for the next available number. As of Story 10.4 completion, the highest is `017_add_atr_target_config.sql`. Stories 10.5 and 10.6 may add migrations before 10.7 is implemented.

### Time Comparison Semantics

The total allowed time uses inclusive `>=`: at exactly the total allowed time, the buffer candles have fully closed, so exit triggers. This matches the ATR target pattern (`>=` for LONG). The `elapsed_minutes` calculation uses `(current_time - entry_time).total_seconds() / 60`, same as Story 10.6.

### Existing Checker Pattern (Reference)

The stop-loss checker at `exit_manager.py:373-397`, ATR target at `exit_manager.py:403-440`, and stubs at `exit_manager.py:446-468` show the exact interface: `(self, position, market_data: dict) -> tuple[bool, Decimal | None, str]`. Note the return type uses `Decimal | None` for exit_price — for max time, `current_price` from market_data is the exit price.

### Decimal Precision for exit_price

The `exit_price` returned is `market_data.get("current_price")`, which should already be a `Decimal`. The max time checker does NOT convert — it passes through whatever the caller provides. This matches the dead trade exit pattern (Story 10.6).

### Edge Cases to Handle

1. **No current_time**: Return `(False, None, "no_current_time")`.
2. **No entry_time on position**: Return `(False, None, "no_entry_time")`. Use `getattr(position, "entry_time", None)`.
3. **No max_time_minutes**: Return `(False, None, "no_max_time_minutes")`.
4. **Unknown timeframe**: Buffer cannot be calculated → return `(False, None, "unknown_timeframe")`.
5. **Elapsed exactly at total allowed**: Triggers exit (inclusive `>=`).
6. **Buffer candles = 0**: No buffer, exit at max_time_minutes exactly. Accept this edge case.
7. **max_time_minutes = 0**: Total = buffer only. Rare but valid.
8. **No current_price in market_data**: Exit triggers but `exit_price` is None. The framework handles None exit_price.

### Testing Pattern

- **Create `tests/test_max_time_exit.py`** (separate file, matches 10.4/10.6 pattern).
- **Use `SimpleNamespace`** for position objects with `entry_time`, `timeframe`, `symbol`, `account_id`, `sl_price`, `direction`.
- **Use `datetime`** objects for `entry_time` and `current_time`.
- **Test all 3 timeframes** with correct total allowed calculations.
- **Test boundary conditions** precisely (at total allowed, just below).
- **Test baseline**: All new tests must be additive — no regressions.

### Project Structure Notes

- `backend/core/exit_manager.py` — MODIFIED: add MaxTimeConfig, _CANDLE_DURATION_MINUTES, replace _check_max_time stub
- `database/seeds/max_time_config.sql` — NEW file. 1 config param
- `database/schemas/migrations/NNN_add_max_time_config.sql` — NEW file. Idempotent INSERT (NNN = next available)
- `tests/test_max_time_exit.py` — NEW file. Comprehensive tests for max time checker

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 10 — Story 10.7]
- [Source: _bmad-output/planning-artifacts/prd.md — Max Time Exit requirements]
- [Source: backend/core/exit_manager.py — ExitPriorityChecker, _check_max_time stub]
- [Source: backend/core/execution/exit_window.py — ExitWindowConfig, DEFAULT_EXIT_WINDOWS (5M=15, 15M=60, 1H=240)]
- [Source: _bmad-output/implementation-artifacts/10-1-exit-priority-framework-implementation.md — Exit framework spec]
- [Source: _bmad-output/implementation-artifacts/10-4-atr-target-exit-timeframe-specific-multipliers.md — Closest parallel: config + stub replacement pattern]
- [Source: _bmad-output/implementation-artifacts/10-6-dead-trade-exit-40-confidence-at-halfway-point.md — Parallel pattern: time-based checker with entry_time/current_time]
- [Source: _bmad-output/implementation-artifacts/3-3-timeframe-specific-exit-windows.md — Exit window design]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — all tests passed on first run.

### Completion Notes List
- 36 new tests in `tests/test_max_time_exit.py` (34 initial + 2 review fixes)
- Full regression: 2335 passed, 0 failed, 2 skipped
- All 11 ACs covered, all 6 tasks complete
- TDD: RED (import error confirmed) → GREEN (34/34 pass) → REVIEW (+2 tests)

### Change Log
- `backend/core/exit_manager.py`: Added `MaxTimeConfig` frozen dataclass, `_CANDLE_DURATION_MINUTES`, `_DEFAULT_MAX_TIME_BUFFER_CANDLES`, `_MAX_TIME_DB_PARAM_MAP`; integrated `max_time_config` into `ExitPriorityChecker.__init__`; replaced `_check_max_time` stub with real implementation; updated module docstring
- `tests/test_max_time_exit.py`: NEW — 36 tests covering config, buffer calculation, all 3 timeframes, boundary conditions, graceful skips, short-circuit, edge cases
- `database/seeds/max_time_config.sql`: NEW — 1 config param (exit_max_time_buffer_candles)
- `database/schemas/migrations/020_add_max_time_config.sql`: NEW — idempotent INSERT

### Review Change Log
- **M1**: Added `test_current_time_none` — explicit `None` value test for AC #6 parity with dead trade pattern
- **M2**: Added `TestMissingTimeframeAttribute` — verifies framework exception handling when `position.timeframe` is absent
- **M3**: Downgraded to informational — pass-through of `current_price` type is by design per story dev notes
- **L1**: Changed non-exit return from `""` to `"within_allowed_time"` for debuggability consistency

### File List
- `backend/core/exit_manager.py` — MODIFIED
- `tests/test_max_time_exit.py` — NEW
- `database/seeds/max_time_config.sql` — NEW
- `database/schemas/migrations/020_add_max_time_config.sql` — NEW
