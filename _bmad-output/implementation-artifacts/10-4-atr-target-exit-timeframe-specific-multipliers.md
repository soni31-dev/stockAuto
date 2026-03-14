# Story 10.4: ATR Target Exit (Timeframe-Specific Multipliers)

Status: done

## Story

As a trading algorithm,
I want positions to exit at ATR-based targets (1.5x, 2x, 2.5x by timeframe),
so that profit targets match the timeframe's typical range.

## Acceptance Criteria

1. **Given** a position is open and ATR is calculated for the symbol, **When** the ATR target checker evaluates the position, **Then** 5M timeframe uses **1.5x ATR** target, 15M uses **2.0x ATR** target, 1H uses **2.5x ATR** target.

2. **Given** the target price is calculated, **When** the checker computes the target, **Then** LONG: `target_price = entry_price + (atr_value x multiplier)`, SHORT: `target_price = entry_price - (atr_value x multiplier)`.

3. **Given** current price reaches or passes the target, **When** the checker evaluates, **Then** `should_exit=True`, `exit_price=current_price`, `exit_reason="ATR_TARGET"`, `exit_priority=2`.

4. **Given** current price has NOT reached the target, **When** the checker evaluates, **Then** `should_exit=False` and evaluation continues to the next priority level.

5. **Given** ATR target config exists in `system_config`, **When** the config is loaded, **Then** `ATRTargetConfig` reads: `exit_atr_target_multiplier_5m` (float, default 1.5), `exit_atr_target_multiplier_15m` (float, default 2.0), `exit_atr_target_multiplier_1h` (float, default 2.5) — all with frozen-dataclass defaults fallback.

6. **Given** ATR value is unavailable (`market_data["atr_value"]` is None or missing), **When** the checker evaluates, **Then** it returns `should_exit=False` with details `"no_atr_value"` — graceful skip (AC #9 from Story 10.1).

7. **Given** an unknown timeframe is encountered, **When** the multiplier is looked up, **Then** the checker falls back to 5M multiplier (1.5x) as a safe default.

8. **Given** the ATR target check is integrated into the exit framework, **When** stop-loss (Priority 1) triggers, **Then** ATR target (Priority 2) is NOT evaluated (short-circuit, inherited from Story 10.1).

9. **Given** the checker produces a result, **When** details are returned, **Then** the details string includes the target price and the multiplier used for debugging.

## Tasks / Subtasks

- [x] Task 1: Create `ATRTargetConfig` frozen dataclass (AC: #5, #7)
  - [x] 1.1 `ATRTargetConfig` with fields: `multiplier_5m` (float, default 1.5), `multiplier_15m` (float, default 2.0), `multiplier_1h` (float, default 2.5)
  - [x] 1.2 `_ATR_TARGET_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
  - [x] 1.4 Module-level defaults: `_DEFAULT_ATR_TARGET_MULTIPLIER_5M = 1.5`, etc.
  - [x] 1.5 `get_multiplier(timeframe: str) -> float` instance method returning the correct multiplier for a given timeframe string, with fallback to 5M multiplier for unknown timeframes
- [x] Task 2: Integrate `ATRTargetConfig` into `ExitPriorityChecker` (AC: #5)
  - [x] 2.1 Add `atr_target_config: ATRTargetConfig | None = None` parameter to `ExitPriorityChecker.__init__`
  - [x] 2.2 Store as `self.atr_target_config`, defaulting to `ATRTargetConfig.defaults()` if None
- [x] Task 3: Replace `_check_atr_target` stub with real implementation (AC: #1, #2, #3, #4, #6, #9)
  - [x] 3.1 Get `atr_value` from `market_data.get("atr_value")` — return `(False, None, "no_atr_value")` if None
  - [x] 3.2 Get `current_price` from `market_data.get("current_price")` — return `(False, None, "no_current_price")` if None
  - [x] 3.3 Look up multiplier via `self.atr_target_config.get_multiplier(position.timeframe)`
  - [x] 3.4 Calculate `target_distance = Decimal(str(atr_value)) * Decimal(str(multiplier))`
  - [x] 3.5 LONG: `target_price = Decimal(str(position.entry_price)) + target_distance`, trigger if `current_price >= target_price`
  - [x] 3.6 SHORT: `target_price = Decimal(str(position.entry_price)) - target_distance`, trigger if `current_price <= target_price`
  - [x] 3.7 Return details: `f"ATR target hit at {current_price}, target was {target_price} (ATR={atr_value}, mult={multiplier}x)"`
- [x] Task 4: Create database seed for config params (AC: #5)
  - [x] 4.1 `database/seeds/atr_target_config.sql` — 3 config params with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create database migration (AC: #5)
  - [x] 5.1 `database/schemas/migrations/017_add_atr_target_config.sql` — idempotent INSERT (017 is next after 016)
- [x] Task 6: Create comprehensive tests (all ACs)
  - [x] 6.1 ATRTargetConfig tests: defaults, from_database, partial/empty/error, frozen, get_multiplier for all timeframes, unknown timeframe fallback
  - [x] 6.2 LONG ATR target hit: price >= target → exit with reason ATR_TARGET, priority 2
  - [x] 6.3 LONG ATR target not hit: price < target → no exit
  - [x] 6.4 SHORT ATR target hit: price <= target → exit
  - [x] 6.5 SHORT ATR target not hit: price > target → no exit
  - [x] 6.6 5M multiplier (1.5x): verify correct target calculation
  - [x] 6.7 15M multiplier (2.0x): verify correct target calculation
  - [x] 6.8 1H multiplier (2.5x): verify correct target calculation
  - [x] 6.9 No ATR value: market_data missing atr_value → skip gracefully
  - [x] 6.10 No current_price: market_data missing → skip gracefully
  - [x] 6.11 Boundary test: price exactly at target → exit triggered (inclusive)
  - [x] 6.12 Details string includes target price and multiplier used
  - [x] 6.13 Short-circuit: SL triggers at P1, ATR target at P2 not evaluated
  - [x] 6.14 Custom config multipliers work correctly
  - [x] 6.15 Integration: ATR target within full evaluate() pipeline returns correct exit_priority=2

## Dev Notes

### Critical Architecture Constraints

- **File location**: Modify existing `backend/core/exit_manager.py` — add `ATRTargetConfig` class and replace `_check_atr_target` stub. NO new Python source file. The exit framework owns all 6 checker methods.
- **Pure engine pattern**: `_check_atr_target()` receives position and market_data. It does NOT query the database, call ATRCalculator, or place orders. The caller provides `atr_value` in `market_data`.
- **Frozen dataclasses**: `ATRTargetConfig` MUST use `@dataclass(frozen=True)`.
- **Backward compatibility**: `ExitPriorityChecker.__init__` currently takes only `config: ExitPriorityConfig | None`. Adding `atr_target_config` as a keyword-only parameter preserves backward compatibility with existing callers.

### Dependency on Story 10.1 (Exit Priority Framework)

Story 10.4 replaces the `_check_atr_target` stub in `ExitPriorityChecker`. The framework's evaluate loop, short-circuit, and exception handling are already in place. This story ONLY modifies the checker method and adds the config class.

### ATR Value Source

The `atr_value` in `market_data` comes from `ATRCalculator.calculate_for_symbol()` (Story 6.3). The caller is responsible for populating this in the market_data dict:

```python
atr_result = atr_calc.calculate_for_symbol(symbol, timeframe, candles)
market_data["atr_value"] = atr_result.atr_value  # float | None
```

### Target Calculation

```python
def _check_atr_target(self, position, market_data: dict):
    atr_value = market_data.get("atr_value")
    if atr_value is None:
        return (False, None, "no_atr_value")

    current_price = market_data.get("current_price")
    if current_price is None:
        return (False, None, "no_current_price")

    multiplier = self.atr_target_config.get_multiplier(position.timeframe)
    target_distance = Decimal(str(atr_value)) * Decimal(str(multiplier))

    entry = Decimal(str(position.entry_price))
    if position.direction == "LONG":
        target_price = entry + target_distance
        if current_price >= target_price:
            return (True, current_price, f"ATR target hit at {current_price}, target was {target_price} (ATR={atr_value}, mult={multiplier}x)")
    elif position.direction == "SHORT":
        target_price = entry - target_distance
        if current_price <= target_price:
            return (True, current_price, f"ATR target hit at {current_price}, target was {target_price} (ATR={atr_value}, mult={multiplier}x)")

    return (False, None, "")
```

### Config Loading Pattern (Follow Exactly)

```python
_ATR_TARGET_DB_PARAM_MAP: dict[str, str] = {
    "exit_atr_target_multiplier_5m": "multiplier_5m",
    "exit_atr_target_multiplier_15m": "multiplier_15m",
    "exit_atr_target_multiplier_1h": "multiplier_1h",
}
```

Module-level defaults:
```python
_DEFAULT_ATR_TARGET_MULTIPLIER_5M = 1.5
_DEFAULT_ATR_TARGET_MULTIPLIER_15M = 2.0
_DEFAULT_ATR_TARGET_MULTIPLIER_1H = 2.5
```

Query scope: `WHERE category = 'exit_atr_target'`

### get_multiplier() Method

```python
def get_multiplier(self, timeframe: str) -> float:
    """Return the ATR target multiplier for a given timeframe."""
    tf = timeframe.upper()
    if tf == "5M":
        return self.multiplier_5m
    elif tf == "15M":
        return self.multiplier_15m
    elif tf == "1H":
        return self.multiplier_1h
    return self.multiplier_5m  # safe fallback for unknown timeframes
```

### Seed File Config Params

Category: `exit_atr_target`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_atr_target_multiplier_5m', '1.5', 'float', 'exit_atr_target', 0.5, 5.0, '1.5', 'ATR multiplier for 5M profit target exit', TRUE),
    ('exit_atr_target_multiplier_15m', '2.0', 'float', 'exit_atr_target', 0.5, 5.0, '2.0', 'ATR multiplier for 15M profit target exit', TRUE),
    ('exit_atr_target_multiplier_1h', '2.5', 'float', 'exit_atr_target', 0.5, 5.0, '2.5', 'ATR multiplier for 1H profit target exit', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Next migration is `014_add_atr_target_config.sql` (after existing `013_add_exit_priority_config.sql`).

### Existing Stop-Loss Multiplier Pattern (Reference Only)

The risk_manager.py uses timeframe-specific ATR multipliers for SL calculation (`sl_atr_multiplier_5m`, etc.). Story 10.4's target multipliers are SEPARATE config params — different values (1.5/2.0/2.5 vs 1.5/1.5/2.0) and different purpose (profit target vs stop-loss).

### Decimal Precision

All price comparisons use `Decimal` for financial precision. Convert `float` ATR value and multiplier to `Decimal` via `Decimal(str(value))` before arithmetic. This matches the pattern in `risk_manager.py:958` `atr_value * Decimal(str(multiplier))`.

### Testing Pattern

- **Extend existing tests**: Add ATR target tests to `tests/test_exit_priority_framework.py` or create `tests/test_atr_target_exit.py` (separate file preferred for clarity).
- **Use `SimpleNamespace`** for position objects (matches Story 10.1 test pattern).
- **Test all 3 timeframes** with correct multiplier values.
- **Test Decimal precision**: entry_price + ATR * multiplier with realistic values.
- **Test baseline**: Current tests: ~2134 passed. All new tests must be additive.

### Edge Cases to Handle

1. **ATR value is 0.0**: Target equals entry price — any price movement would trigger. Accept this behavior (0 ATR means no volatility, target at entry is correct).
2. **Unknown timeframe**: Falls back to 5M multiplier (1.5x) as safe default.
3. **Missing current_price**: Return `(False, None, "no_current_price")`.
4. **Missing atr_value**: Return `(False, None, "no_atr_value")`.
5. **Price exactly at target**: Triggers exit (inclusive, `>=` for LONG, `<=` for SHORT).

### Project Structure Notes

- `backend/core/exit_manager.py` — MODIFIED: add ATRTargetConfig, replace _check_atr_target stub
- `database/seeds/atr_target_config.sql` — NEW file. 3 config params
- `database/schemas/migrations/014_add_atr_target_config.sql` — NEW file. Idempotent INSERT
- `tests/test_atr_target_exit.py` — NEW file. Comprehensive tests for ATR target checker

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 10 — Story 10.4]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-7.2 — ATR-Based Profit Targets]
- [Source: backend/core/exit_manager.py — ExitPriorityChecker, _check_atr_target stub]
- [Source: backend/core/indicators/atr_engine.py — ATRResult, ATRCalculator]
- [Source: backend/core/risk_manager.py — Timeframe-specific ATR multiplier pattern]
- [Source: backend/models/position.py — Position model with timeframe, entry_price, direction]
- [Source: _bmad-output/implementation-artifacts/10-1-exit-priority-framework-implementation.md — Exit framework spec]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- ATRTargetConfig frozen dataclass with 3 multiplier fields (5M=1.5, 15M=2.0, 1H=2.5)
- get_multiplier() with case-insensitive timeframe matching and 5M fallback for unknown timeframes
- from_database() loads from system_config category='exit_atr_target' with per-param try/except
- ExitPriorityChecker.__init__ extended with keyword-only atr_target_config parameter (backward compatible)
- _check_atr_target replaces stub: Decimal precision for target calculation, LONG/SHORT direction support
- Migration numbered 017 (story spec said 014 but 014-016 were taken by Stories 10.2/10.3)
- 30 tests covering all 9 ACs: config, LONG/SHORT hit/miss, all 3 timeframes, boundaries, graceful skips, short-circuit, custom config, integration pipeline
- Full regression: 2242 passed, 0 failures

### Change Log

- 2026-03-13: Story 10.4 implementation complete — all tasks done, 30 tests passing
- 2026-03-13: Code review passed — fixed stale comment header (M1), removed unused import (M2), added ATR=0.0 edge case test (L2). 31 tests passing

### File List

- backend/core/exit_manager.py — MODIFIED: added ATRTargetConfig, replaced _check_atr_target stub
- database/seeds/atr_target_config.sql — NEW: 3 config params
- database/schemas/migrations/017_add_atr_target_config.sql — NEW: idempotent INSERT
- tests/test_atr_target_exit.py — NEW: 30 comprehensive tests
