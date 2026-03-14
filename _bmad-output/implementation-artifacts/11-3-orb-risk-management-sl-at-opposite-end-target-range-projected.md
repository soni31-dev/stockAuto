# Story 11.3: ORB Risk Management (SL at Opposite End, Target = Range Projected)

Status: done

## Story

As a trading algorithm,
I want ORB trades to have stop-loss at the opposite end of the range and target = range projected,
so that risk/reward is optimal for breakout trades.

## Acceptance Criteria

1. **Given** an ORB breakout is confirmed (from Story 11.2) with `breakout_type="LONG"`, **When** `calculate_orb_risk()` is called with the ORB range data, **Then** `sl_price = orb_range.orb_low` (opposite end of range).

2. **Given** an ORB breakout is confirmed with `breakout_type="SHORT"`, **When** `calculate_orb_risk()` is called, **Then** `sl_price = orb_range.orb_high` (opposite end of range).

3. **Given** a LONG breakout at `breakout_price`, **When** target is calculated, **Then** `target_price = breakout_price + (orb_high - orb_low)` (range projected upward).

4. **Given** a SHORT breakout at `breakout_price`, **When** target is calculated, **Then** `target_price = breakout_price - (orb_high - orb_low)` (range projected downward).

5. **Given** ORB risk is calculated, **When** `ORBRiskResult` is returned, **Then** it includes: `sl_price`, `target_price`, `entry_price`, `sl_distance`, `target_distance`, `range_value`, `risk_reward_ratio`, `time_valid`, `is_valid`, `reason` — for full auditability.

6. **Given** ORB risk is calculated with valid parameters, **When** position size is needed, **Then** the caller passes `sl_price` from `ORBRiskResult` directly to existing `RiskManager.calculate_position_size(entry_price, sl_price, ...)` — standard 1% risk calculation is reused, NOT reimplemented.

7. **Given** the current time is before `orb_entry_cutoff_time` (default 11:00 AM IST), **When** `calculate_orb_risk()` runs, **Then** `time_valid=True` and the trade is eligible for entry.

8. **Given** the current time is at or after `orb_entry_cutoff_time`, **When** `calculate_orb_risk()` runs, **Then** `time_valid=False`, `is_valid=False`, and `reason="past_entry_cutoff"` — no ORB entries after 11:00 AM.

9. **Given** `ORBRiskConfig` exists in `system_config`, **When** config is loaded, **Then** it reads: `orb_entry_cutoff_time` (str, default "11:00") — with frozen-dataclass defaults fallback.

10. **Given** `breakout_type` is `"NONE"` or invalid, **When** `calculate_orb_risk()` is called, **Then** `is_valid=False`, `reason="invalid_breakout_type"` — graceful rejection.

11. **Given** ORB trades follow the standard exit priority framework (Epic 10), **When** an ORB position is opened, **Then** it uses the same exit priority chain (P1-P6) as all other positions. No special exit logic is needed — this story only handles entry risk parameters.

## Tasks / Subtasks

- [x] Task 1: Create `ORBRiskConfig` frozen dataclass (AC: #9)
  - [x] 1.1 Module-level default: `_DEFAULT_ORB_ENTRY_CUTOFF_TIME = "11:00"`
  - [x] 1.2 `_ORB_RISK_DB_PARAM_MAP` dict mapping DB param name to class field
  - [x] 1.3 `ORBRiskConfig` frozen dataclass with field: `entry_cutoff_time: str`
  - [x] 1.4 `defaults()` and `from_database(session)` classmethods with try/except per-param parsing
- [x] Task 2: Create `ORBRiskResult` frozen dataclass (AC: #5)
  - [x] 2.1 Fields: `symbol` (str), `breakout_type` (str), `entry_price` (Decimal), `sl_price` (Decimal), `target_price` (Decimal), `sl_distance` (Decimal), `target_distance` (Decimal), `range_value` (Decimal), `risk_reward_ratio` (float), `time_valid` (bool), `is_valid` (bool), `reason` (str)
- [x] Task 3: Create `ORBRiskCalculator` engine class (AC: #1, #2, #3, #4, #7, #8, #10)
  - [x] 3.1 `__init__(self, config: ORBRiskConfig | None = None)`
  - [x] 3.2 `calculate_orb_risk(self, orb_range: ORBRangeData, breakout_type: str, breakout_price: Decimal, current_time: datetime) -> ORBRiskResult`
  - [x] 3.3 Guard: invalid breakout_type → return invalid result
  - [x] 3.4 Guard: time cutoff check → return time-invalid result
  - [x] 3.5 SL calculation: LONG → orb_low, SHORT → orb_high
  - [x] 3.6 Target calculation: LONG → breakout_price + range, SHORT → breakout_price - range
  - [x] 3.7 Compute sl_distance, target_distance, range_value, risk_reward_ratio
- [x] Task 4: Create database seed for config param (AC: #9)
  - [x] 4.1 `database/seeds/orb_risk_config.sql` — 1 config param with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create database migration (AC: #9)
  - [x] 5.1 Migration file `023_add_orb_risk_config.sql` — idempotent INSERT
- [x] Task 6: Create comprehensive tests (all ACs)
  - [x] 6.1 ORBRiskConfig: defaults, from_database, empty/error fallback, frozen
  - [x] 6.2 LONG SL at orb_low (AC #1)
  - [x] 6.3 SHORT SL at orb_high (AC #2)
  - [x] 6.4 LONG target = breakout_price + range (AC #3)
  - [x] 6.5 SHORT target = breakout_price - range (AC #4)
  - [x] 6.6 Result contains all required fields (AC #5)
  - [x] 6.7 Time valid before cutoff (AC #7)
  - [x] 6.8 Time invalid at/after cutoff (AC #8)
  - [x] 6.9 Invalid breakout_type → rejected (AC #10)
  - [x] 6.10 Risk/reward ratio calculated correctly (target_distance / sl_distance)
  - [x] 6.11 Custom cutoff time (e.g., "10:30") works
  - [x] 6.12 sl_distance and target_distance are positive regardless of direction

## Dev Notes

### Critical Architecture Constraints

- **File location**: Create NEW `backend/core/orb_risk_calculator.py`. Do NOT modify `risk_manager.py` or `exit_manager.py`. This is a pure calculator for ORB-specific SL and target prices.
- **Pure engine pattern**: `ORBRiskCalculator` receives all data via parameters. It does NOT query the database, place orders, or check position limits. The caller provides ORB range data, breakout info, and current time.
- **Frozen dataclasses**: `ORBRiskConfig` and `ORBRiskResult` MUST use `@dataclass(frozen=True)`.
- **NO position sizing here**: This story calculates SL and target. The caller passes `ORBRiskResult.sl_price` to the existing `RiskManager.calculate_position_size()` for 1% risk sizing. Do NOT reimplement position sizing.
- **NO exit logic here**: ORB positions use the standard exit priority framework (Epic 10) like all other positions. This story only handles entry risk parameters (SL, target, time validity).

### How ORB Risk Fits the Pipeline

The ORB trade lifecycle:
1. **Story 2.6/11.1**: `ORBSetupDetector.capture_ranges()` → `ORBRangeData` (captures 9:15-9:45 AM range)
2. **Story 11.2**: `ORBBreakoutDetector.check_breakout()` → `ORBBreakoutResult` (confirms breakout with volume + Nifty)
3. **Story 11.3** (this): `ORBRiskCalculator.calculate_orb_risk()` → `ORBRiskResult` (SL, target, time check)
4. **Story 4.1** (existing): `RiskManager.calculate_position_size(entry_price, sl_price=result.sl_price, ...)` → `PositionSizeResult`
5. **Future orchestration**: Order placement and position management

### Implementation Reference

```python
# backend/core/orb_risk_calculator.py

import logging
from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal

from backend.core.orb_detector import ORBRangeData

logger = logging.getLogger(__name__)

_DEFAULT_ORB_ENTRY_CUTOFF_TIME = "11:00"

_ORB_RISK_DB_PARAM_MAP: dict[str, str] = {
    "orb_entry_cutoff_time": "entry_cutoff_time",
}

@dataclass(frozen=True)
class ORBRiskConfig:
    entry_cutoff_time: str = _DEFAULT_ORB_ENTRY_CUTOFF_TIME

    @classmethod
    def defaults(cls) -> "ORBRiskConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ORBRiskConfig":
        from sqlalchemy import text
        try:
            rows = session.execute(
                text("SELECT parameter_name, parameter_value FROM system_config WHERE category = 'orb_risk'")
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load ORB risk config, using defaults")
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _ORB_RISK_DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    kwargs[field_name] = raw  # string field
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)
```

```python
@dataclass(frozen=True)
class ORBRiskResult:
    symbol: str = ""
    breakout_type: str = ""  # "LONG", "SHORT", or "NONE"
    entry_price: Decimal = Decimal("0")
    sl_price: Decimal = Decimal("0")
    target_price: Decimal = Decimal("0")
    sl_distance: Decimal = Decimal("0")
    target_distance: Decimal = Decimal("0")
    range_value: Decimal = Decimal("0")
    risk_reward_ratio: float = 0.0
    time_valid: bool = False
    is_valid: bool = False
    reason: str = ""
```

```python
class ORBRiskCalculator:
    def __init__(self, config: ORBRiskConfig | None = None) -> None:
        self.config = config if config is not None else ORBRiskConfig.defaults()

    def _parse_cutoff_time(self) -> time:
        parts = self.config.entry_cutoff_time.split(":")
        return time(int(parts[0]), int(parts[1]))

    def calculate_orb_risk(
        self,
        orb_range: ORBRangeData,
        breakout_type: str,
        breakout_price: Decimal,
        current_time: datetime,
    ) -> ORBRiskResult:
        symbol = orb_range.symbol
        base = dict(symbol=symbol, breakout_type=breakout_type, entry_price=breakout_price)

        # Guard: invalid breakout type
        bt = breakout_type.upper()
        if bt not in ("LONG", "SHORT"):
            return ORBRiskResult(**base, is_valid=False, reason="invalid_breakout_type")

        # Guard: time cutoff
        cutoff = self._parse_cutoff_time()
        current_t = current_time.time()
        time_valid = current_t < cutoff
        if not time_valid:
            return ORBRiskResult(**base, time_valid=False, is_valid=False, reason="past_entry_cutoff")

        # Calculate range
        range_value = orb_range.orb_high - orb_range.orb_low

        # SL and target
        if bt == "LONG":
            sl_price = orb_range.orb_low
            target_price = breakout_price + range_value
        else:
            sl_price = orb_range.orb_high
            target_price = breakout_price - range_value

        sl_distance = abs(breakout_price - sl_price)
        target_distance = abs(target_price - breakout_price)

        # Risk/reward ratio
        rr_ratio = float(target_distance / sl_distance) if sl_distance > 0 else 0.0

        return ORBRiskResult(
            symbol=symbol,
            breakout_type=bt,
            entry_price=breakout_price,
            sl_price=sl_price,
            target_price=target_price,
            sl_distance=sl_distance,
            target_distance=target_distance,
            range_value=range_value,
            risk_reward_ratio=rr_ratio,
            time_valid=True,
            is_valid=True,
            reason="valid",
        )
```

### Caller Integration Example

```python
# In orchestration code (NOT in this story):
orb_risk = orb_risk_calc.calculate_orb_risk(orb_range, breakout.breakout_type, breakout.breakout_price, now)
if orb_risk.is_valid:
    pos_size = risk_manager.calculate_position_size(
        account_id=account_id,
        symbol=orb_risk.symbol,
        entry_price=orb_risk.entry_price,
        sl_price=orb_risk.sl_price,
        capital=capital,
        confidence_result=confidence_result,
    )
```

### Seed File Config Param

Category: `orb_risk`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('orb_entry_cutoff_time', '11:00', 'string', 'orb_risk', NULL, NULL, '11:00', 'Latest time (IST, HH:MM) for new ORB trade entries', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Check `database/schemas/migrations/` at implementation time for the next available number. Stories 11.1 and 11.2 may add migrations before 11.3.

### Edge Cases to Handle

1. **Invalid breakout_type ("NONE", "", "BUY")**: Return invalid result, do NOT calculate SL/target.
2. **Current time exactly at cutoff (11:00)**: `time_valid=False` — cutoff is exclusive (`<`, not `<=`).
3. **sl_distance = 0**: If breakout_price == orb_low (LONG) or == orb_high (SHORT), risk_reward_ratio = 0.0. `is_valid` should still be True but caller will likely block via position sizing.
4. **Very small range (0.5%)**: Valid — the ORB min range filter (Story 11.1) already enforces minimum 0.5% range.
5. **Very large range (>5%)**: Valid from ORB calculator perspective. The existing `RiskManager.calculate_position_size()` does NOT enforce SL distance bounds (that's in `calculate_stop_loss()`). Position sizing just uses the distance directly for 1% risk.
6. **Breakout price far from ORB range**: The breakout_price comes from Story 11.2 where close > orb_high or close < orb_low. The sl_distance is always breakout_price - orb_low (LONG) or orb_high - breakout_price (SHORT), which is always >= range_value.

### ORBRangeData Reference (from orb_detector.py)

```python
@dataclass(frozen=True)
class ORBRangeData:
    symbol: str
    trade_date: date
    orb_high: Decimal
    orb_low: Decimal
    range_pct: Decimal
    breakout_high_level: Decimal
    breakout_low_level: Decimal
    is_valid: bool
    capture_start: datetime
    capture_end: datetime
```

### Testing Pattern

- **Create `tests/test_orb_risk_calculator.py`** (new file, matches project pattern).
- **Construct real `ORBRangeData` objects** from `backend.core.orb_detector`.
- **Use `datetime` objects** for time-based tests. Use IST-aware datetimes if the codebase uses timezone-aware times, otherwise naive.
- **Helper functions**: `_make_orb_range(orb_high, orb_low, symbol="TEST")` and similar.
- **Test both directions**: LONG and SHORT for each calculation test.
- **Test boundary**: Exactly at cutoff time → invalid.

### Project Structure Notes

- `backend/core/orb_risk_calculator.py` — NEW file. ORBRiskCalculator, ORBRiskConfig, ORBRiskResult
- `database/seeds/orb_risk_config.sql` — NEW file. 1 config param in 'orb_risk' category
- `database/schemas/migrations/NNN_add_orb_risk_config.sql` — NEW file. Idempotent INSERT (NNN = next available)
- `tests/test_orb_risk_calculator.py` — NEW file. Comprehensive tests
- `backend/core/risk_manager.py` — NOT MODIFIED (existing position sizing used by caller)
- `backend/core/exit_manager.py` — NOT MODIFIED (exit framework used as-is for ORB positions)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 11 — Story 11.3 requirements]
- [Source: _bmad-output/planning-artifacts/prd.md — FR-8.3 ORB Risk Management]
- [Source: backend/core/orb_detector.py — ORBRangeData, ORBConfig (Story 2.6)]
- [Source: backend/core/risk_manager.py:466-650 — calculate_position_size (Story 4.1)]
- [Source: backend/core/risk_manager.py:874-1050 — calculate_stop_loss (NOT used for ORB)]
- [Source: _bmad-output/implementation-artifacts/11-2-breakout-detection-with-volume-confirmation.md — Story 11.2 ORBBreakoutDetector]
- [Source: _bmad-output/implementation-artifacts/11-1-orb-range-capture-9-15-9-45-am-min-0-5-range.md — Story 11.1 ORBRangeService]
- [Source: backend/core/exit_manager.py — Exit priority framework (Epic 10)]
- [Source: database/seeds/orb_config.sql — Existing ORB config params (category='orb')]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — all 21 tests passed on first implementation.

### Completion Notes List
- 26 tests in tests/test_orb_risk_calculator.py covering all 11 ACs
- Pure engine: receives ORBRangeData + breakout_type + breakout_price + current_time, returns ORBRiskResult
- LONG SL = orb_low, SHORT SL = orb_high (opposite end of range)
- LONG target = breakout_price + range, SHORT target = breakout_price - range (range projected)
- Time cutoff: strict < comparison (exactly at cutoff = invalid)
- Risk/reward ratio = target_distance / sl_distance
- All distances computed with abs() for positive values regardless of direction
- Migration 023 (022 taken by Story 11.2 orb_breakout_config)
- 2425 regression tests pass, 0 failures

### Change Log
- `backend/core/orb_risk_calculator.py`: NEW — ORBRiskConfig, ORBRiskResult, ORBRiskCalculator
- `database/seeds/orb_risk_config.sql`: NEW — 1 config param in 'orb_risk' category
- `database/schemas/migrations/023_add_orb_risk_config.sql`: NEW — idempotent INSERT
- `tests/test_orb_risk_calculator.py`: NEW — 26 tests covering all ACs

#### Review Changes
- M1: Fixed inconsistent `breakout_type` casing — normalized `base["breakout_type"] = bt` after `.upper()` validation so time-cutoff rejections also return uppercased type
- M2: Added 3 tests for case-insensitive breakout_type (lowercase "long", mixed-case "Short", lowercase past cutoff)
- M3: Added 2 tests for zero sl_distance edge case (breakout at orb_low/orb_high → rr_ratio=0.0, still valid)
- L1: Accepted — `_parse_cutoff_time` validation: admin-seeded config, low risk
- L2: Accepted — omitted try/except in `from_database`: dead code for string field

### File List
- backend/core/orb_risk_calculator.py (NEW)
- database/seeds/orb_risk_config.sql (NEW)
- database/schemas/migrations/023_add_orb_risk_config.sql (NEW)
- tests/test_orb_risk_calculator.py (NEW)
