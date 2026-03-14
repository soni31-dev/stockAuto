# Story 10.8: Remaining Position Trailing Stop After Partial Exit

Status: done

## Story

As a trader,
I want the remaining 50% position after partial exit to have enhanced trailing stop,
so that I maximize profit on winning trades.

## Acceptance Criteria

1. **Given** a position's `r_multiple >= trailing_sl_tighten_r` (default 2.0), **When** `evaluate_trailing_sl()` calculates the new SL, **Then** `lock_pct` switches from `trailing_sl_lock_pct` (80%) to `trailing_sl_tighten_lock_pct` (90%), producing a tighter trailing stop.

2. **Given** `r_multiple < trailing_sl_tighten_r`, **When** `evaluate_trailing_sl()` runs, **Then** the standard `trailing_sl_lock_pct` (80%) is used — existing behavior is preserved.

3. **Given** a LONG position at entry=1000, peak_profit=200 (2R), and tightened lock at 90%, **When** new SL is calculated, **Then** `new_sl = 1000 + (200 × 0.90) = 1180`. For SHORT: `new_sl = entry - (peak × 0.90)`.

4. **Given** tightened trailing is applied, **When** `TrailingStopResult` is returned, **Then** the result's `lock_pct` field reflects the effective lock percentage used (0.90, not 0.80), and `update_reason` mentions tightening.

5. **Given** trailing tighten config exists in `system_config`, **When** the config is loaded, **Then** `RiskConfig` reads: `trailing_sl_tighten_r` (float, default 2.0), `trailing_sl_tighten_lock_pct` (float, default 0.90) — with frozen-dataclass defaults fallback.

6. **Given** a new peak is detected with tightened trailing, **When** `audit_trailing_sl_event()` logs the update, **Then** the audit details include whether tightened lock was applied and the effective lock_pct.

7. **Given** `trailing_sl_tighten_r` is set very high (e.g., 999), **When** a position reaches 2R, **Then** tightening never activates — the system falls back to standard 80% lock. This provides a disable mechanism.

8. **Given** the existing trailing stop tests pass before changes, **When** the tighten feature is added, **Then** ALL existing 39 trailing stop tests continue to pass (no regressions). The feature is additive.

## Tasks / Subtasks

- [x] Task 1: Add tighten fields to `RiskConfig` frozen dataclass (AC: #5)
  - [x]1.1 Module-level defaults: `DEFAULT_TRAILING_SL_TIGHTEN_R = 2.0`, `DEFAULT_TRAILING_SL_TIGHTEN_LOCK_PCT = 0.90`
  - [x]1.2 Add to existing `_DB_PARAM_MAP` in risk_manager.py: `"trailing_sl_tighten_r"` → `"trailing_sl_tighten_r"`, `"trailing_sl_tighten_lock_pct"` → `"trailing_sl_tighten_lock_pct"`
  - [x]1.3 Add fields to `RiskConfig`: `trailing_sl_tighten_r: float = DEFAULT_TRAILING_SL_TIGHTEN_R`, `trailing_sl_tighten_lock_pct: float = DEFAULT_TRAILING_SL_TIGHTEN_LOCK_PCT`
  - [x]1.4 Update `from_database()` parsing to handle the new fields (float conversion with try/except)
- [x] Task 2: Modify `evaluate_trailing_sl()` to support dynamic lock_pct (AC: #1, #2, #3, #4)
  - [x]2.1 After computing `r_multiple`, determine `effective_lock_pct`: use `config.trailing_sl_tighten_lock_pct` if `r_multiple >= config.trailing_sl_tighten_r`, else `config.trailing_sl_lock_pct`
  - [x]2.2 Replace all references to `lock_pct` in the SL calculation with `effective_lock_pct`
  - [x]2.3 Update the returned `TrailingStopResult` to set `lock_pct = effective_lock_pct`
  - [x]2.4 If tightened, set `update_reason` to include "tightened at {r_multiple:.1f}R" context
- [x] Task 3: Update `audit_trailing_sl_event()` to include tighten info (AC: #6)
  - [x]3.1 Add `tightened` (bool) and `effective_lock_pct` (float) to the audit event details dict
- [x] Task 4: Create database seed for new config params (AC: #5)
  - [x]4.1 `database/seeds/trailing_tighten_config.sql` — 2 config params with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create database migration (AC: #5)
  - [x]5.1 Migration file — idempotent INSERT (check `database/schemas/migrations/` for next available number; as of Story 10.5, highest is 018)
- [x] Task 6: Create comprehensive tests (all ACs)
  - [x]6.1 RiskConfig tests: new defaults, from_database loads tighten params, partial/error fallback
  - [x]6.2 Below tighten threshold (1.5R): standard 80% lock used (AC #2)
  - [x]6.3 At tighten threshold (2.0R exactly): 90% lock applied (AC #1, boundary inclusive)
  - [x]6.4 Above tighten threshold (2.5R): 90% lock applied (AC #1)
  - [x]6.5 LONG tightened calculation: entry=1000, peak=200, lock=0.90 → new_sl=1180 (AC #3)
  - [x]6.6 SHORT tightened calculation: entry=1000, peak=200, lock=0.90 → new_sl=820 (AC #3)
  - [x]6.7 TrailingStopResult.lock_pct reflects effective value (0.90 when tightened) (AC #4)
  - [x]6.8 update_reason mentions tightening when applicable (AC #4)
  - [x]6.9 Disable mechanism: tighten_r=999 → never tightens, uses 80% (AC #7)
  - [x]6.10 Existing trailing stop tests still pass (AC #8, run full regression)
  - [x]6.11 Custom config: tighten at 1.5R with 95% lock works correctly
  - [x]6.12 Transition: r_multiple goes from 1.9R to 2.1R → lock changes from 80% to 90%

## Dev Notes

### Critical Architecture Constraints

- **File location**: Modify existing `backend/core/risk_manager.py` — add tighten fields to `RiskConfig` and modify `evaluate_trailing_sl()`. NO new Python source file. The trailing stop logic lives in `RiskManager`.
- **NOT an exit priority checker**: Story 10.8 does NOT modify `exit_manager.py`. Trailing stop modifies the SL price, which is then checked by Priority 1 (Stop-Loss) in the exit framework. This story enhances `risk_manager.py` only.
- **Pure engine pattern**: `evaluate_trailing_sl()` receives price data and config. It does NOT query the database or place orders. The caller provides all data.
- **Frozen dataclass**: `RiskConfig` is already `@dataclass(frozen=True)`. Add fields with defaults — backward compatible.
- **Backward compatibility**: The new fields have defaults (2.0 and 0.90). Existing callers that don't pass these params get the default tighten behavior. All existing tests must continue to pass.

### How Trailing Stop + Tightening Fits the Pipeline

The trade lifecycle after 1R:
1. **Story 10.2**: `OneRProfitChecker.check()` detects 1R → exits 50% of position
2. **Story 10.3**: `BreakevenChecker.check()` moves SL to entry price (breakeven)
3. **Story 4.6**: `evaluate_trailing_sl()` continues tracking peak profit, locks 80% of peak
4. **Story 10.8** (this): When `r_multiple >= 2.0`, trailing tightens from 80% to 90% of peak
5. Exit framework P1 checks if SL is hit → triggers stop-loss exit

### Implementation Reference

```python
# In evaluate_trailing_sl(), after computing r_multiple and new_peak:

# Determine effective lock percentage (Story 10.8 enhancement)
effective_lock_pct = config.trailing_sl_lock_pct  # default 80%
tightened = False
if r_multiple >= Decimal(str(config.trailing_sl_tighten_r)):
    effective_lock_pct = config.trailing_sl_tighten_lock_pct  # 90%
    tightened = True

# Use effective_lock_pct in SL calculation (replaces fixed lock_pct)
if direction == "LONG":
    new_sl = entry_price + (new_peak * Decimal(str(effective_lock_pct)))
elif direction == "SHORT":
    new_sl = entry_price - (new_peak * Decimal(str(effective_lock_pct)))
```

### RiskConfig Field Additions

```python
# Module-level defaults (add after existing trailing defaults)
DEFAULT_TRAILING_SL_TIGHTEN_R = 2.0
DEFAULT_TRAILING_SL_TIGHTEN_LOCK_PCT = 0.90

# In RiskConfig class (add after existing trailing fields)
trailing_sl_tighten_r: float = DEFAULT_TRAILING_SL_TIGHTEN_R
trailing_sl_tighten_lock_pct: float = DEFAULT_TRAILING_SL_TIGHTEN_LOCK_PCT
```

### DB Param Map Additions

Add to the existing `_DB_PARAM_MAP` in risk_manager.py:

```python
# Add to existing dict:
"trailing_sl_tighten_r": "trailing_sl_tighten_r",
"trailing_sl_tighten_lock_pct": "trailing_sl_tighten_lock_pct",
```

### from_database() Parsing Additions

Add in the existing for-loop that processes DB rows (after the existing trailing_sl fields):

```python
elif field == "trailing_sl_tighten_r":
    trailing_sl_tighten_r = float(row.parameter_value)
elif field == "trailing_sl_tighten_lock_pct":
    trailing_sl_tighten_lock_pct = float(row.parameter_value)
```

### Seed File Config Params

Category: `risk` (same as existing trailing stop params)

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('trailing_sl_tighten_r', '2.0', 'float', 'risk', 1.0, 5.0, '2.0', 'R-multiple threshold to tighten trailing SL lock percentage', TRUE),
    ('trailing_sl_tighten_lock_pct', '0.90', 'float', 'risk', 0.50, 0.99, '0.90', 'Fraction of peak profit locked when trailing tightens at tighten_r threshold', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Check `database/schemas/migrations/` at implementation time for the next available number. As of Story 10.5, highest is `018_add_sr_zone_config.sql`. Stories 10.6 and 10.7 may add migrations before 10.8.

### TrailingStopResult — lock_pct Field

The `TrailingStopResult` already has a `lock_pct: float` field (line ~265 of risk_manager.py). It currently stores the fixed config value. Story 10.8 changes it to store the **effective** lock_pct (80% or 90% depending on R threshold). No new field needed — just set the right value.

### Audit Enhancement

The `audit_trailing_sl_event()` function at ~line 1512 creates a details dict. Add:

```python
details = {
    ...existing fields...,
    "tightened": tightened,
    "effective_lock_pct": effective_lock_pct,
}
```

This requires passing the tightened flag from evaluate_trailing_sl to the audit function. The simplest approach: include `tightened` info in the `update_reason` string of TrailingStopResult, or add it to the details dict when the caller invokes audit.

### Edge Cases to Handle

1. **r_multiple exactly at tighten_r (2.0)**: Tightening activates (inclusive `>=`).
2. **tighten_r set to 999**: Effectively disables tightening — standard 80% always used.
3. **tighten_lock_pct < lock_pct**: If someone sets tighten to 70% (less than standard 80%), the SL becomes looser at 2R. Allow this — config validation is at the DB level (min/max).
4. **Peak profit = 0 at 2R**: Impossible since 2R requires positive profit. No special handling needed.
5. **Transition from 1.9R to 2.1R**: Lock_pct changes from 80% to 90% mid-evaluation. The new SL jumps to the tighter level. Direction guard prevents SL from moving backwards, so this is safe.

### Testing Pattern

- **Modify existing `tests/test_trailing_sl.py`** — add tests to the existing test file since the trailing stop logic is in risk_manager.py.
- **Use existing test helpers** (e.g., `_make_position` or `SimpleNamespace` patterns).
- **Test both LONG and SHORT** with tightened trailing.
- **Test boundary at exactly 2.0R** — tightening should activate.
- **Test no regression** — all existing 39 tests must pass unchanged.
- **Test custom config** — different tighten thresholds.

### Project Structure Notes

- `backend/core/risk_manager.py` — MODIFIED: add tighten fields to RiskConfig, modify evaluate_trailing_sl, update audit
- `database/seeds/trailing_tighten_config.sql` — NEW file. 2 config params in 'risk' category
- `database/schemas/migrations/NNN_add_trailing_tighten_config.sql` — NEW file. Idempotent INSERT (NNN = next available)
- `tests/test_trailing_sl.py` — MODIFIED: add tighten tests to existing trailing stop test file

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 10 — Story 10.8]
- [Source: _bmad-output/planning-artifacts/prd.md — Trailing Stop After Partial Exit]
- [Source: backend/core/risk_manager.py — RiskConfig, evaluate_trailing_sl, audit_trailing_sl_event]
- [Source: backend/core/risk_manager.py:34-36 — DEFAULT_TRAILING_SL_* constants]
- [Source: backend/core/risk_manager.py:252-270 — TrailingStopResult dataclass]
- [Source: backend/core/risk_manager.py:1019-1165 — evaluate_trailing_sl method]
- [Source: backend/core/risk_manager.py:1512-1573 — audit_trailing_sl_event function]
- [Source: backend/core/one_r_profit.py — OneRProfitChecker (Story 10.2)]
- [Source: backend/core/breakeven_manager.py — BreakevenChecker (Story 10.3)]
- [Source: _bmad-output/implementation-artifacts/10-2-1r-profit-detection-and-partial-exit.md — Partial exit context]
- [Source: _bmad-output/implementation-artifacts/10-3-stop-loss-to-breakeven-after-partial-exit.md — Breakeven context]
- [Source: database/seeds/risk_config.sql — Existing trailing stop config params]
- [Source: tests/test_trailing_sl.py — Existing 39 trailing stop tests]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — all tests passed on first implementation.

### Completion Notes List
- 18 new tighten tests added to existing test_trailing_sl.py (57 total)
- 6 existing tests updated to use 1.5R scenarios (below tighten threshold) to preserve original intent
- 2353 regression tests pass, 0 failures
- Tighten logic inserts after activation check, before SL calculation
- audit_trailing_sl_event includes lock_pct and tightened flag in details

### Change Log
- `backend/core/risk_manager.py`: Added DEFAULT_TRAILING_SL_TIGHTEN_R (2.0), DEFAULT_TRAILING_SL_TIGHTEN_LOCK_PCT (0.90), _DB_PARAM_MAP entries, RiskConfig fields, effective_lock_pct in evaluate_trailing_sl, tighten info in audit
- `tests/test_trailing_sl.py`: 18 new tighten tests, 7 existing tests adjusted for 1.5R scenarios (6 core + 1 per-account override), 57 total
- `database/seeds/trailing_tighten_config.sql`: NEW — 2 config params in 'risk' category
- `database/schemas/migrations/021_add_trailing_tighten_config.sql`: NEW — idempotent INSERT

### Review Change Log
- M1: Added `tightened` field assertion to `test_audit_includes_tighten_info` — verifies `details["tightened"] == "True"`
- M2: Documented that 7 existing tests adjusted from 2R to 1.5R — necessary since default tighten activates at 2R; new tighten tests cover 2R path with 90% lock
- M3: Fixed `test_config_override_lock_pct` to use 1.5R (was 2R) — test now correctly verifies per-account lock_pct override instead of accidentally testing tighten_lock_pct
- L1: Accepted — string-derived `tightened` audit flag is pragmatic; adding a dataclass field would be over-engineering
- L2: Accepted — NO_IMPROVEMENT path with tightened lock_pct is informational, covered by existing direction guard tests

### File List
- backend/core/risk_manager.py (MODIFIED)
- tests/test_trailing_sl.py (MODIFIED)
- database/seeds/trailing_tighten_config.sql (NEW)
- database/schemas/migrations/021_add_trailing_tighten_config.sql (NEW)
