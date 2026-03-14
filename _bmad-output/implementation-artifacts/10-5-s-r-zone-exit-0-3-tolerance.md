# Story 10.5: S/R Zone Exit (0.3% Tolerance)

Status: done

## Story

As a trading algorithm,
I want positions to exit near major support/resistance zones,
so that I take profit before potential reversals.

## Acceptance Criteria

1. **Given** a position is open and S/R zones are provided in `market_data["sr_levels"]`, **When** the S/R zone checker evaluates the position, **Then** it checks if `current_price` is within **0.3%** of ANY S/R level.

2. **Given** the current price is within tolerance of an S/R level, **When** the checker evaluates, **Then** `should_exit=True`, `exit_price=current_price`, `exit_reason="SR_ZONE"`, `exit_priority=3`.

3. **Given** the current price is NOT within tolerance of any S/R level, **When** the checker evaluates, **Then** `should_exit=False` and evaluation continues to the next priority level.

4. **Given** multiple S/R levels are provided, **When** the checker evaluates, **Then** the first level within tolerance triggers the exit (short-circuit through the list), and the details string includes which specific S/R level triggered.

5. **Given** S/R zone config exists in `system_config`, **When** the config is loaded, **Then** `SRZoneConfig` reads: `exit_sr_zone_tolerance_pct` (float, default 0.003) — with frozen-dataclass defaults fallback.

6. **Given** `market_data["sr_levels"]` is None or empty, **When** the checker evaluates, **Then** it returns `should_exit=False` with details `"no_sr_levels"` — graceful skip (AC #9 from Story 10.1).

7. **Given** `market_data["current_price"]` is None, **When** the checker evaluates, **Then** it returns `should_exit=False` with details `"no_current_price"`.

8. **Given** the S/R zone check is integrated into the exit framework, **When** stop-loss (Priority 1) or ATR target (Priority 2) triggers, **Then** S/R zone (Priority 3) is NOT evaluated (short-circuit, inherited from Story 10.1).

9. **Given** the checker produces a result, **When** details are returned, **Then** the details string includes the S/R level that triggered, the current price, and the distance percentage for debugging.

## Tasks / Subtasks

- [x] Task 1: Create `SRZoneConfig` frozen dataclass (AC: #5)
  - [x] 1.1 Module-level defaults: `_DEFAULT_SR_ZONE_TOLERANCE_PCT = 0.003`
  - [x] 1.2 `_SR_ZONE_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `SRZoneConfig` frozen dataclass with field: `tolerance_pct` (float, default 0.003)
  - [x] 1.4 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
- [x] Task 2: Integrate `SRZoneConfig` into `ExitPriorityChecker` (AC: #5)
  - [x] 2.1 Add `sr_zone_config: SRZoneConfig | None = None` keyword parameter to `ExitPriorityChecker.__init__`
  - [x] 2.2 Store as `self.sr_zone_config`, defaulting to `SRZoneConfig.defaults()` if None
- [x] Task 3: Replace `_check_sr_zone` stub with real implementation (AC: #1, #2, #3, #4, #6, #7, #9)
  - [x] 3.1 Get `sr_levels` from `market_data.get("sr_levels")` — return `(False, None, "no_sr_levels")` if None or empty
  - [x] 3.2 Get `current_price` from `market_data.get("current_price")` — return `(False, None, "no_current_price")` if None
  - [x] 3.3 For each S/R level: compute `distance_pct = abs(current_price - sr_level) / sr_level`
  - [x] 3.4 If `distance_pct <= self.sr_zone_config.tolerance_pct` → return `(True, current_price, details)` with S/R level and distance
  - [x] 3.5 If no level within tolerance → return `(False, None, "")`
- [x] Task 4: Create database seed for config params (AC: #5)
  - [x] 4.1 `database/seeds/sr_zone_config.sql` — 1 config param with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create database migration (AC: #5)
  - [x] 5.1 Migration file — idempotent INSERT (018_add_sr_zone_config.sql)
- [x] Task 6: Create comprehensive tests (all ACs)
  - [x] 6.1 SRZoneConfig tests: defaults, from_database, partial/empty/error, frozen immutability
  - [x] 6.2 Price exactly at S/R level (distance=0) → exit triggered
  - [x] 6.3 Price just within tolerance (0.29%) → exit triggered
  - [x] 6.4 Price just outside tolerance (0.31%) → no exit
  - [x] 6.5 Price exactly at tolerance boundary (0.3%) → exit triggered (inclusive, <=)
  - [x] 6.6 Multiple S/R levels: first match triggers, details include correct level
  - [x] 6.7 No sr_levels: market_data missing or empty list → skip gracefully
  - [x] 6.8 No current_price: market_data missing → skip gracefully
  - [x] 6.9 Short-circuit: SL triggers at P1, S/R at P3 not evaluated
  - [x] 6.10 Details string includes S/R level, current price, and distance pct
  - [x] 6.11 Custom config tolerance (e.g., 0.5%) works correctly
  - [x] 6.12 Decimal precision: realistic price values with small tolerances
  - [x] 6.13 Integration: S/R zone within full evaluate() pipeline returns correct exit_priority=3
  - [x] 6.14 S/R level of 0 or negative: handled gracefully (skip level, avoid division by zero)

## Dev Notes

### Critical Architecture Constraints

- **File location**: Modify existing `backend/core/exit_manager.py` — add `SRZoneConfig` class and replace `_check_sr_zone` stub. NO new Python source file. The exit framework owns all 6 checker methods.
- **Pure engine pattern**: `_check_sr_zone()` receives position and market_data. It does NOT query the database, calculate S/R levels, or place orders. The caller provides `sr_levels` in `market_data`.
- **Frozen dataclasses**: `SRZoneConfig` MUST use `@dataclass(frozen=True)`.
- **Backward compatibility**: `ExitPriorityChecker.__init__` may already have additional parameters from Story 10.4 (ATR target). Adding `sr_zone_config` as a keyword-only parameter preserves backward compatibility with all existing callers. Check current `__init__` signature at implementation time.

### Dependency on Story 10.1 (Exit Priority Framework)

Story 10.5 replaces the `_check_sr_zone` stub in `ExitPriorityChecker`. The framework's evaluate loop, short-circuit, and exception handling are already in place. This story ONLY modifies the checker method and adds the config class.

### S/R Level Source

The `sr_levels` in `market_data` comes from the caller (trade_manager/orchestrator). S/R levels are calculated from pivot points, previous day high/low, and swing levels. The caller populates this before calling `evaluate()`:

```python
market_data["sr_levels"] = [
    Decimal("1060.00"),  # Previous day high
    Decimal("1020.00"),  # Pivot point
    Decimal("980.00"),   # Previous day low
]
```

### Tolerance Calculation

```python
def _check_sr_zone(self, position, market_data: dict):
    sr_levels = market_data.get("sr_levels")
    if not sr_levels:
        return (False, None, "no_sr_levels")

    current_price = market_data.get("current_price")
    if current_price is None:
        return (False, None, "no_current_price")

    tolerance_pct = Decimal(str(self.sr_zone_config.tolerance_pct))

    for sr_level in sr_levels:
        sr_level_d = Decimal(str(sr_level))
        if sr_level_d <= 0:
            continue  # Skip invalid levels

        distance_pct = abs(current_price - sr_level_d) / sr_level_d
        if distance_pct <= tolerance_pct:
            return (
                True,
                current_price,
                f"S/R zone hit at {current_price}, level {sr_level_d} "
                f"(distance {distance_pct:.4%}, tolerance {tolerance_pct:.1%})"
            )

    return (False, None, "")
```

### Config Loading Pattern (Follow Exactly)

```python
_SR_ZONE_DB_PARAM_MAP: dict[str, str] = {
    "exit_sr_zone_tolerance_pct": "tolerance_pct",
}
```

Module-level defaults:
```python
_DEFAULT_SR_ZONE_TOLERANCE_PCT = 0.003
```

Query scope: `WHERE category = 'exit_sr_zone'`

### Seed File Config Params

Category: `exit_sr_zone`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('exit_sr_zone_tolerance_pct', '0.003', 'float', 'exit_sr_zone', 0.0001, 0.1, '0.003', 'Price distance tolerance for S/R zone exit (0.3% default)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Check `database/schemas/migrations/` at implementation time for the next available number. As of Story 10.2 completion, the highest is `015_add_one_r_profit_config.sql`. Stories 10.3 and 10.4 may add more migrations before 10.5 is implemented.

### Existing Exit Checker Pattern (Reference Only)

The stop-loss checker (`_check_stop_loss`) at `exit_manager.py:283-307` and the ATR target stub at `exit_manager.py:313-317` show the exact interface. Story 10.4's ATR target implementation (when done) will be the closest parallel — both use threshold/tolerance logic with Decimal precision.

### Decimal Precision

All price comparisons use `Decimal` for financial precision. Convert `float` tolerance to `Decimal` via `Decimal(str(value))` before arithmetic. The distance calculation `abs(current_price - sr_level) / sr_level` must be done entirely in Decimal.

### Edge Cases to Handle

1. **S/R level is 0 or negative**: Skip the level (avoid division by zero). Continue checking remaining levels.
2. **Empty sr_levels list**: Return `(False, None, "no_sr_levels")`.
3. **Price exactly at S/R level**: Distance = 0, which is <= tolerance → exit triggered.
4. **Price at boundary (exactly 0.3%)**: Triggers exit (inclusive, `<=`).
5. **Missing current_price**: Return `(False, None, "no_current_price")`.
6. **Single S/R level**: Works identically to multiple levels.
7. **All levels out of range**: Return `(False, None, "")`.

### Testing Pattern

- **Extend or create**: Create `tests/test_sr_zone_exit.py` (separate file preferred for clarity).
- **Use `SimpleNamespace`** for position objects (matches Story 10.1 test pattern).
- **Test tolerance boundaries** with extreme precision (0.29%, 0.30%, 0.31%).
- **Test Decimal precision**: Use realistic Indian stock prices (e.g., ₹1523.45).
- **Test baseline**: All new tests must be additive — no regressions.

### Project Structure Notes

- `backend/core/exit_manager.py` — MODIFIED: add SRZoneConfig, replace _check_sr_zone stub
- `database/seeds/sr_zone_config.sql` — NEW file. 1 config param
- `database/schemas/migrations/NNN_add_sr_zone_config.sql` — NEW file. Idempotent INSERT (NNN = next available)
- `tests/test_sr_zone_exit.py` — NEW file. Comprehensive tests for S/R zone checker

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 10 — Story 10.5]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-7.3 — S/R Zone Exit (0.3% tolerance)]
- [Source: _bmad-output/planning-artifacts/architecture.md#Phase 2 — Support/Resistance Detection]
- [Source: _bmad-output/planning-artifacts/architecture.md#Phase 7 — Dynamic Exit System]
- [Source: backend/core/exit_manager.py — ExitPriorityChecker, _check_sr_zone stub]
- [Source: backend/core/indicators/vwap_pullback_scorer.py — S/R confluence tolerance pattern]
- [Source: _bmad-output/implementation-artifacts/10-1-exit-priority-framework-implementation.md — Exit framework spec]
- [Source: _bmad-output/implementation-artifacts/10-4-atr-target-exit-timeframe-specific-multipliers.md — Closest parallel implementation]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- SRZoneConfig frozen dataclass with tolerance_pct field (default 0.003 = 0.3%)
- from_database() loads from system_config category='exit_sr_zone' with per-param try/except
- ExitPriorityChecker.__init__ extended with keyword-only sr_zone_config parameter (backward compatible)
- _check_sr_zone replaces stub: Decimal precision for distance calculation, iterates S/R levels, skips invalid (<=0)
- Tolerance is inclusive (<=): distance exactly at 0.3% triggers exit
- Migration numbered 018 (after 017 for ATR target config)
- 23 tests covering all 9 ACs: config, tolerance boundaries, multiple levels, graceful skips, short-circuit, custom config, Decimal precision, invalid levels, integration pipeline
- Full regression: 2266 passed, 0 failures

### Change Log

- 2026-03-13: Story 10.5 implementation complete — all tasks done, 23 tests passing
- 2026-03-13: Code review passed — added sr_levels=None test (M1), SHORT direction test (M2), improved tolerance format precision to .2% (L1). 25 tests passing

### File List

- backend/core/exit_manager.py — MODIFIED: added SRZoneConfig, replaced _check_sr_zone stub
- database/seeds/sr_zone_config.sql — NEW: 1 config param
- database/schemas/migrations/018_add_sr_zone_config.sql — NEW: idempotent INSERT
- tests/test_sr_zone_exit.py — NEW: 23 comprehensive tests
