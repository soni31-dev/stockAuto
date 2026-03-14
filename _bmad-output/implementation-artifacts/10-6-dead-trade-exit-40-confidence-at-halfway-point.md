# Story 10.6: Dead Trade Exit (<40% Confidence at Halfway Point)

Status: done

## Story

As a trading algorithm,
I want positions closed if confidence score drops below 40% at halfway point,
so that weak trades are cut early.

## Acceptance Criteria

1. **Given** a position is open and market data includes `current_confidence` and time data, **When** the dead trade checker evaluates at or past 50% of the max time window, **Then** it checks if `current_confidence < 40`.

2. **Given** the re-evaluated confidence is below the threshold at the halfway point, **When** the checker evaluates, **Then** `should_exit=True`, `exit_price=current_price`, `exit_reason="DEAD_TRADE"`, `exit_priority=5`.

3. **Given** the re-evaluated confidence is at or above the threshold, **When** the checker evaluates at the halfway point, **Then** `should_exit=False` and evaluation continues to the next priority level.

4. **Given** the position has NOT yet reached the halfway point of its max time window, **When** the checker evaluates, **Then** `should_exit=False` — the check is skipped entirely until the halfway mark.

5. **Given** dead trade config exists in `system_config`, **When** the config is loaded, **Then** `DeadTradeConfig` reads: `exit_dead_trade_confidence_threshold` (int, default 40), `exit_dead_trade_halfway_pct` (float, default 0.5) — with frozen-dataclass defaults fallback.

6. **Given** `market_data["current_confidence"]` is None or missing, **When** the checker evaluates, **Then** it returns `should_exit=False` with details `"no_current_confidence"` — graceful skip.

7. **Given** `market_data["current_time"]` is None or `position.entry_time` is None, **When** the checker evaluates, **Then** it returns `should_exit=False` with details indicating the missing time data.

8. **Given** `market_data["max_time_minutes"]` is None or missing, **When** the checker evaluates, **Then** it returns `should_exit=False` with details `"no_max_time_minutes"`.

9. **Given** the checker produces a result, **When** details are returned, **Then** the details string includes the current confidence, the threshold, elapsed minutes, and halfway point for debugging.

10. **Given** the dead trade check is integrated into the exit framework, **When** any higher-priority exit (P1-P4) triggers, **Then** dead trade (P5) is NOT evaluated (short-circuit, inherited from Story 10.1).

## Tasks / Subtasks

- [x] Task 1: Create `DeadTradeConfig` frozen dataclass (AC: #5)
  - [x]1.1 Module-level defaults: `_DEFAULT_DEAD_TRADE_CONFIDENCE_THRESHOLD = 40`, `_DEFAULT_DEAD_TRADE_HALFWAY_PCT = 0.5`
  - [x]1.2 `_DEAD_TRADE_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x]1.3 `DeadTradeConfig` frozen dataclass with fields: `confidence_threshold` (int, default 40), `halfway_pct` (float, default 0.5)
  - [x]1.4 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
- [x] Task 2: Integrate `DeadTradeConfig` into `ExitPriorityChecker` (AC: #5)
  - [x]2.1 Add `dead_trade_config: DeadTradeConfig | None = None` keyword parameter to `ExitPriorityChecker.__init__`
  - [x]2.2 Store as `self.dead_trade_config`, defaulting to `DeadTradeConfig.defaults()` if None
- [x] Task 3: Replace `_check_dead_trade` stub with real implementation (AC: #1, #2, #3, #4, #6, #7, #8, #9)
  - [x]3.1 Get `current_confidence` from `market_data.get("current_confidence")` — return `(False, None, "no_current_confidence")` if None
  - [x]3.2 Get `current_time` from `market_data.get("current_time")` — return `(False, None, "no_current_time")` if None
  - [x]3.3 Get `entry_time` from `getattr(position, "entry_time", None)` — return `(False, None, "no_entry_time")` if None
  - [x]3.4 Get `max_time_minutes` from `market_data.get("max_time_minutes")` — return `(False, None, "no_max_time_minutes")` if None
  - [x]3.5 Calculate `elapsed_minutes = (current_time - entry_time).total_seconds() / 60`
  - [x]3.6 Calculate `halfway_minutes = max_time_minutes * self.dead_trade_config.halfway_pct`
  - [x]3.7 If `elapsed_minutes < halfway_minutes` → return `(False, None, "")` (not yet at halfway)
  - [x]3.8 If `current_confidence < self.dead_trade_config.confidence_threshold` → return `(True, current_price, details)`
  - [x]3.9 Otherwise → return `(False, None, "")` (confidence above threshold)
- [x] Task 4: Create database seed for config params (AC: #5)
  - [x]4.1 `database/seeds/dead_trade_config.sql` — 2 config params with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create database migration (AC: #5)
  - [x]5.1 Migration file — idempotent INSERT (check `database/schemas/migrations/` for next available number)
- [x] Task 6: Create comprehensive tests (all ACs)
  - [x]6.1 DeadTradeConfig tests: defaults, from_database, partial/empty/error, frozen immutability
  - [x]6.2 Confidence below threshold at halfway → exit triggered (AC #1, #2)
  - [x]6.3 Confidence at threshold (exactly 40) → no exit (AC #3, uses strict `<`)
  - [x]6.4 Confidence above threshold at halfway → no exit (AC #3)
  - [x]6.5 Before halfway point → no exit regardless of confidence (AC #4)
  - [x]6.6 Exactly at halfway point → check is performed (inclusive, `>=`)
  - [x]6.7 Past halfway point → check is performed (AC #1)
  - [x]6.8 No current_confidence in market_data → graceful skip (AC #6)
  - [x]6.9 No current_time in market_data → graceful skip (AC #7)
  - [x]6.10 No entry_time on position → graceful skip (AC #7)
  - [x]6.11 No max_time_minutes in market_data → graceful skip (AC #8)
  - [x]6.12 Details string includes confidence, threshold, elapsed, halfway (AC #9)
  - [x]6.13 Short-circuit: higher priority exit triggers first, dead trade not evaluated (AC #10)
  - [x]6.14 Custom config threshold (e.g., 50) works correctly
  - [x]6.15 Custom halfway_pct (e.g., 0.3) works correctly
  - [x]6.16 Integration: dead trade within full evaluate() pipeline returns exit_priority=5
  - [x]6.17 All three timeframes: 5M (halfway=7.5min), 15M (halfway=30min), 1H (halfway=120min)

## Dev Notes

### Critical Architecture Constraints

- **File location**: Modify existing `backend/core/exit_manager.py` — add `DeadTradeConfig` class and replace `_check_dead_trade` stub. NO new Python source file. The exit framework owns all 6 checker methods.
- **Pure engine pattern**: `_check_dead_trade()` receives position and market_data. It does NOT query the database, re-calculate confidence, or place orders. The caller provides `current_confidence` (pre-calculated) and time data in `market_data`.
- **Frozen dataclasses**: `DeadTradeConfig` MUST use `@dataclass(frozen=True)`.
- **Backward compatibility**: `ExitPriorityChecker.__init__` may already have additional parameters from Stories 10.4/10.5 (ATR target, S/R zone). Adding `dead_trade_config` as a keyword-only parameter preserves backward compatibility. Check current `__init__` signature at implementation time.

### Dependency on Story 10.1 (Exit Priority Framework)

Story 10.6 replaces the `_check_dead_trade` stub in `ExitPriorityChecker` at `exit_manager.py:331-335`. The framework's evaluate loop, short-circuit, and exception handling are already in place. This story ONLY modifies the checker method and adds the config class.

### Confidence Re-evaluation Source

The `current_confidence` in `market_data` comes from the caller (trade_manager/orchestrator). The caller re-evaluates confidence using `BaseConfidenceScorer.calculate()` from `backend/core/confidence_engine.py` with live market indicators (pattern validity, EMA alignment, volume, RSI, MACD). The dead trade checker does NOT call the confidence engine — it receives the pre-calculated score.

```python
# Caller populates market_data before calling evaluate():
confidence_result = confidence_scorer.calculate(pattern, ema, candles, rsi, macd)
market_data["current_confidence"] = confidence_result.total_score
```

### Time Data Source

The caller provides time-related data in market_data:
- `current_time`: `datetime.now(tz)` — current market time
- `max_time_minutes`: From `ExitWindowConfig.get_window_minutes(timeframe)` — the exit window for this timeframe (5M=15, 15M=60, 1H=240)

The position object provides `entry_time` (when the trade was entered).

### Implementation Reference

```python
def _check_dead_trade(self, position, market_data: dict):
    current_confidence = market_data.get("current_confidence")
    if current_confidence is None:
        return (False, None, "no_current_confidence")

    current_time = market_data.get("current_time")
    if current_time is None:
        return (False, None, "no_current_time")

    entry_time = getattr(position, "entry_time", None)
    if entry_time is None:
        return (False, None, "no_entry_time")

    max_time_minutes = market_data.get("max_time_minutes")
    if max_time_minutes is None:
        return (False, None, "no_max_time_minutes")

    elapsed_minutes = (current_time - entry_time).total_seconds() / 60
    halfway_minutes = max_time_minutes * self.dead_trade_config.halfway_pct

    # Only evaluate at or past the halfway point
    if elapsed_minutes < halfway_minutes:
        return (False, None, "")

    threshold = self.dead_trade_config.confidence_threshold
    if current_confidence < threshold:
        current_price = market_data.get("current_price")
        return (
            True,
            current_price,
            f"Dead trade: confidence {current_confidence} < {threshold} "
            f"at {elapsed_minutes:.1f}min (halfway={halfway_minutes:.1f}min)"
        )

    return (False, None, "")
```

### Config Loading Pattern (Follow Exactly)

```python
_DEAD_TRADE_DB_PARAM_MAP: dict[str, str] = {
    "exit_dead_trade_confidence_threshold": "confidence_threshold",
    "exit_dead_trade_halfway_pct": "halfway_pct",
}
```

Module-level defaults:
```python
_DEFAULT_DEAD_TRADE_CONFIDENCE_THRESHOLD = 40
_DEFAULT_DEAD_TRADE_HALFWAY_PCT = 0.5
```

Query scope: `WHERE category = 'exit_dead_trade'`

### Seed File Config Params

Category: `exit_dead_trade`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_dead_trade_confidence_threshold', '40', 'int', 'exit_dead_trade', 0, 100, '40', 'Minimum confidence to keep position alive at halfway point', TRUE),
    ('exit_dead_trade_halfway_pct', '0.5', 'float', 'exit_dead_trade', 0.1, 0.9, '0.5', 'Fraction of max time window to evaluate dead trade (0.5 = halfway)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Check `database/schemas/migrations/` at implementation time for the next available number. As of Story 10.3 completion, the highest is `016_add_breakeven_config.sql`. Stories 10.4 and 10.5 may add migrations before 10.6 is implemented.

### Existing Checker Pattern (Reference)

The stop-loss checker at `exit_manager.py:283-307` and the stubs at `exit_manager.py:313-341` show the exact interface: `(self, position, market_data: dict) -> tuple[bool, Decimal | None, str]`. Note the return type uses `Decimal | None` for exit_price — for dead trade, `current_price` from market_data is the exit price.

### Halfway Point Calculation

The exit window defaults from `backend/core/execution/exit_window.py:16`:
- 5M timeframe: 15 minutes → halfway at 7.5 minutes
- 15M timeframe: 60 minutes → halfway at 30 minutes
- 1H timeframe: 240 minutes → halfway at 120 minutes

The `halfway_pct` (default 0.5) determines the fraction. The check uses `>=` (inclusive): position is evaluated from the halfway point onward, not only at the exact halfway moment.

### Confidence Threshold Semantics

The threshold uses strict `<` (less than): confidence of exactly 40 does NOT trigger the dead trade exit. This means 39 and below = dead trade, 40 and above = alive. This matches the epic's wording: "confidence <40".

### Decimal Precision for exit_price

The `exit_price` returned is `market_data.get("current_price")`, which should already be a `Decimal`. If the caller provides it as a float, the existing framework handles it. The dead trade checker does NOT convert — it passes through whatever the caller provides in `current_price`.

### Edge Cases to Handle

1. **No current_confidence**: Return `(False, None, "no_current_confidence")`.
2. **No current_time**: Return `(False, None, "no_current_time")`.
3. **No entry_time on position**: Return `(False, None, "no_entry_time")`. Use `getattr(position, "entry_time", None)`.
4. **No max_time_minutes**: Return `(False, None, "no_max_time_minutes")`.
5. **Before halfway**: Return `(False, None, "")` — silent skip.
6. **Exactly at halfway**: Triggers check (inclusive `>=`).
7. **Confidence exactly at threshold (40)**: Does NOT trigger exit (strict `<`).
8. **No current_price in market_data**: Exit triggers but `exit_price` is None. The framework handles None exit_price.
9. **max_time_minutes is 0**: halfway = 0, so check triggers immediately. Accept this edge case.

### Testing Pattern

- **Create `tests/test_dead_trade_exit.py`** (separate file, matches 10.4/10.5 pattern).
- **Use `SimpleNamespace`** for position objects with `entry_time`, `timeframe`, `symbol`, `account_id`, `direction`.
- **Use `datetime`** objects for `entry_time` and `current_time`.
- **Test all timeframes** with correct halfway calculations.
- **Test boundary conditions** precisely (at halfway, before halfway, at threshold).
- **Test baseline**: All new tests must be additive — no regressions.

### Project Structure Notes

- `backend/core/exit_manager.py` — MODIFIED: add DeadTradeConfig, replace _check_dead_trade stub
- `database/seeds/dead_trade_config.sql` — NEW file. 2 config params
- `database/schemas/migrations/NNN_add_dead_trade_config.sql` — NEW file. Idempotent INSERT (NNN = next available)
- `tests/test_dead_trade_exit.py` — NEW file. Comprehensive tests for dead trade checker

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 10 — Story 10.6]
- [Source: backend/core/exit_manager.py — ExitPriorityChecker, _check_dead_trade stub at line 331]
- [Source: backend/core/confidence_engine.py — BaseConfidenceScorer, ConfidenceResult.total_score]
- [Source: backend/core/execution/exit_window.py — ExitWindowConfig, DEFAULT_EXIT_WINDOWS (5M=15, 15M=60, 1H=240)]
- [Source: _bmad-output/implementation-artifacts/10-1-exit-priority-framework-implementation.md — Exit framework spec]
- [Source: _bmad-output/implementation-artifacts/10-4-atr-target-exit-timeframe-specific-multipliers.md — Closest parallel: config + stub replacement pattern]
- [Source: _bmad-output/implementation-artifacts/10-5-s-r-zone-exit-0-3-tolerance.md — Parallel pattern: config + stub replacement]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- DeadTradeConfig frozen dataclass with confidence_threshold (int, default 40) and halfway_pct (float, default 0.5)
- from_database() loads from system_config category='exit_dead_trade' with per-param try/except
- ExitPriorityChecker.__init__ extended with keyword-only dead_trade_config parameter (backward compatible)
- _check_dead_trade replaces stub: checks elapsed >= halfway, then confidence < threshold (strict <)
- Halfway uses inclusive >= : check performed from halfway onward
- Threshold uses strict < : confidence exactly at 40 does NOT trigger exit
- Exit price is current_price from market_data (passthrough)
- Migration numbered 019 (after 018 for S/R zone config)
- 31 tests covering all 10 ACs: config, thresholds, timing boundaries, graceful skips, short-circuit, custom config, all timeframes, SHORT direction, max_time=0 edge case, missing current_price, integration pipeline
- Full regression: 2299 passed, 0 failures

### Change Log

- 2026-03-13: Story 10.6 implementation complete — all tasks done, 27 tests passing
- 2026-03-13: Code review passed — added SHORT test (M1), removed unused import (M2), added max_time=0 test (M3), added missing current_price test (M4), added explicit None confidence test (L1), improved before_halfway details string (L2). 31 tests passing

### File List

- backend/core/exit_manager.py — MODIFIED: added DeadTradeConfig, replaced _check_dead_trade stub, improved before_halfway details
- database/seeds/dead_trade_config.sql — NEW: 2 config params
- database/schemas/migrations/019_add_dead_trade_config.sql — NEW: idempotent INSERT
- tests/test_dead_trade_exit.py — NEW: 31 comprehensive tests
