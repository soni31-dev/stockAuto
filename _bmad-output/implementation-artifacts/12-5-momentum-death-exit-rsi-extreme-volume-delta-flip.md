# Story 12.5: Momentum Death Exit (RSI Extreme + Volume Delta Flip)

Status: done

## Story

As a trading algorithm,
I want positions closed when momentum dies (RSI extreme + volume delta flip),
so that I exit before trend exhaustion leads to reversal.

## Acceptance Criteria

1. **Given** a LONG position is open and RSI > `rsi_long_threshold` (default 75) AND `volume_delta < 0` (net selling), **When** `_check_momentum_death` evaluates, **Then** it returns `(True, current_price, "RSI={rsi} > 75, volume_delta={vd} < 0")` — exit triggered at Priority 4.

2. **Given** a SHORT position is open and RSI < `rsi_short_threshold` (default 25) AND `volume_delta > 0` (net buying), **When** `_check_momentum_death` evaluates, **Then** it returns `(True, current_price, "RSI={rsi} < 25, volume_delta={vd} > 0")` — exit triggered at Priority 4.

3. **Given** RSI is NOT at extreme (25 ≤ RSI ≤ 75), **When** `_check_momentum_death` evaluates, **Then** it returns `(False, None, "")` — no exit regardless of volume delta.

4. **Given** RSI is at extreme but volume delta does NOT flip against position direction (e.g., LONG with RSI > 75 but volume_delta ≥ 0), **When** `_check_momentum_death` evaluates, **Then** it returns `(False, None, "")` — both conditions required.

5. **Given** `market_data` does NOT contain `"rsi"` or `"volume_delta"` keys, **When** `_check_momentum_death` evaluates, **Then** it returns `(False, None, "")` — graceful skip (AC #9 from Story 10.1).

6. **Given** `MomentumDeathConfig` exists in `system_config` (category `momentum_death`), **When** config is loaded via `from_database(session)`, **Then** it reads 2 params: `rsi_long_threshold` (float, 75.0), `rsi_short_threshold` (float, 25.0) — with frozen-dataclass defaults fallback.

7. **Given** the exit is triggered, **When** the `ExitCheckResult` is returned, **Then** `exit_reason = "MOMENTUM_DEATH"`, `exit_priority = 4`, `details` contains RSI value and volume delta value.

8. **Given** the position's `trade_direction` is neither "LONG" nor "SHORT", **When** `_check_momentum_death` evaluates, **Then** it returns `(False, None, "")` — no exit for unknown directions.

9. **Given** multiple positions exist across accounts, **When** momentum death is detected, **Then** each account's position is evaluated independently via the existing `evaluate_account` method (per-account exit scoping from Story 10.1).

10. **Given** `MomentumDeathConfig` is injected into `ExitPriorityChecker.__init__`, **When** the checker is constructed, **Then** `momentum_death_config` is stored as an attribute, defaulting to `MomentumDeathConfig.defaults()` if not provided.

## Tasks / Subtasks

- [x] Task 1: Create `MomentumDeathConfig` frozen dataclass (AC: #6, #10)
  - [x]1.1 Module-level defaults: `_DEFAULT_MOMENTUM_DEATH_RSI_LONG_THRESHOLD = 75.0`, `_DEFAULT_MOMENTUM_DEATH_RSI_SHORT_THRESHOLD = 25.0`
  - [x]1.2 `_MOMENTUM_DEATH_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x]1.3 `_MOMENTUM_DEATH_TYPE_MAP` dict mapping field names to types
  - [x]1.4 `MomentumDeathConfig` frozen dataclass with 2 fields
  - [x]1.5 `defaults()` and `from_database(session)` classmethods with per-param try/except parsing

- [x] Task 2: Integrate `MomentumDeathConfig` into `ExitPriorityChecker` (AC: #10)
  - [x]2.1 Add `momentum_death_config` keyword parameter to `ExitPriorityChecker.__init__`
  - [x]2.2 Store `self.momentum_death_config` with defaults fallback
  - [x]2.3 Update module docstring to mention Story 12.5

- [x] Task 3: Replace `_check_momentum_death` stub with full implementation (AC: #1-5, #7, #8)
  - [x]3.1 Guard: `market_data.get("rsi")` is None → return `(False, None, "")`
  - [x]3.2 Guard: `market_data.get("volume_delta")` is None → return `(False, None, "")`
  - [x]3.3 Get `trade_direction` from position (`.trade_direction` attribute, uppercase)
  - [x]3.4 Guard: direction not in ("LONG", "SHORT") → return `(False, None, "")`
  - [x]3.5 LONG check: `rsi > rsi_long_threshold AND volume_delta < 0` → exit
  - [x]3.6 SHORT check: `rsi < rsi_short_threshold AND volume_delta > 0` → exit
  - [x]3.7 Return `(True, market_data.get("current_price"), details_string)` on trigger
  - [x]3.8 Return `(False, None, "")` when conditions not met

- [x] Task 4: Create database seed and migration (AC: #6)
  - [x]4.1 `database/seeds/momentum_death_config.sql` — 2 config params with `ON CONFLICT DO NOTHING`
  - [x]4.2 Migration file `028_add_momentum_death_config.sql` — idempotent INSERT

- [x] Task 5: Create comprehensive tests (all ACs)
  - [x]5.1 MomentumDeathConfig: defaults, from_database, error fallback, frozen (4 tests)
  - [x]5.2 LONG exit: RSI > 75 AND volume_delta < 0 → exit triggered (AC #1)
  - [x]5.3 SHORT exit: RSI < 25 AND volume_delta > 0 → exit triggered (AC #2)
  - [x]5.4 RSI not extreme: no exit regardless of volume delta (AC #3)
  - [x]5.5 RSI extreme but volume delta NOT flipped: no exit (AC #4)
  - [x]5.6 Missing RSI in market_data: graceful skip (AC #5)
  - [x]5.7 Missing volume_delta in market_data: graceful skip (AC #5)
  - [x]5.8 ExitCheckResult fields correct on trigger (AC #7)
  - [x]5.9 Unknown trade_direction: no exit (AC #8)
  - [x]5.10 Custom config thresholds: RSI 80/20 changes detection sensitivity
  - [x]5.11 Boundary: RSI exactly at threshold (75.0 for LONG) → NOT triggered (strict >)
  - [x]5.12 Boundary: volume_delta exactly 0 → NOT triggered (strict < or >)
  - [x]5.13 Integration: momentum death fires at priority 4 in full evaluate() chain
  - [x]5.14 Partial DB config: only rsi_long_threshold in DB, rest use defaults
  - [x]5.15 Invalid DB value fallback
  - [x]5.16 Constructor: momentum_death_config stored as attribute

## Dev Notes

### Critical Architecture Constraints

- **File location**: MODIFY `backend/core/exit_manager.py`. Add `MomentumDeathConfig` dataclass and replace the `_check_momentum_death` stub. Do NOT create a separate file — the exit priority framework keeps all exit configs and logic in one module.
- **Stub replacement**: Lines 682-690 of `exit_manager.py` contain the stub `_check_momentum_death`. Replace ONLY this method. Do NOT modify any other `_check_*` methods.
- **Constructor extension**: Add `momentum_death_config` as a keyword-only argument to `ExitPriorityChecker.__init__`, following the exact pattern of `atr_target_config`, `sr_zone_config`, `dead_trade_config`, `max_time_config`.
- **Frozen dataclass**: `MomentumDeathConfig` MUST use `@dataclass(frozen=True)`.
- **Pure engine pattern**: The `_check_momentum_death` method receives `position` and `market_data` dict. It does NOT query the database, call WebSocket, or access RSI/volume delta engines directly. The caller provides `market_data["rsi"]` and `market_data["volume_delta"]`.
- **Return type**: `tuple[bool, Decimal | None, str]` — matches all other `_check_*` methods.
- **No new files for engine**: The momentum death logic lives inside `exit_manager.py`, not a separate module.
- **Config module-level constants**: Place all `_DEFAULT_MOMENTUM_DEATH_*` and `_MOMENTUM_DEATH_DB_PARAM_MAP` and `_MOMENTUM_DEATH_TYPE_MAP` above the `MomentumDeathConfig` dataclass, following the same pattern as `_DEFAULT_ATR_TARGET_*` etc.

### Position Object Interface

```python
# From backend/models/position.py
# The position object has these relevant attributes:
position.symbol          # str
position.account_id      # str
position.trade_direction # str: "LONG" or "SHORT"
position.entry_price     # Decimal
```

### Market Data Dict Keys for Momentum Death

```python
# market_data dict keys used by _check_momentum_death:
market_data["rsi"]            # float (0-100) — from RSICalculator (Story 3.6)
market_data["volume_delta"]   # int — from VolumeDeltaCalculator (Story 12.2)
market_data["current_price"]  # Decimal — already used by other exit checks
```

### Implementation Reference

```python
# Add to exit_manager.py — module-level defaults (near other _DEFAULT_* constants)

_DEFAULT_MOMENTUM_DEATH_RSI_LONG_THRESHOLD = 75.0
_DEFAULT_MOMENTUM_DEATH_RSI_SHORT_THRESHOLD = 25.0

_MOMENTUM_DEATH_DB_PARAM_MAP: dict[str, str] = {
    "momentum_death_rsi_long_threshold": "rsi_long_threshold",
    "momentum_death_rsi_short_threshold": "rsi_short_threshold",
}

_MOMENTUM_DEATH_TYPE_MAP: dict[str, type] = {
    "rsi_long_threshold": float,
    "rsi_short_threshold": float,
}


@dataclass(frozen=True)
class MomentumDeathConfig:
    """Configuration for momentum death exit (Story 12.5)."""

    rsi_long_threshold: float = _DEFAULT_MOMENTUM_DEATH_RSI_LONG_THRESHOLD
    rsi_short_threshold: float = _DEFAULT_MOMENTUM_DEATH_RSI_SHORT_THRESHOLD

    @classmethod
    def defaults(cls) -> "MomentumDeathConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "MomentumDeathConfig":
        from sqlalchemy import text

        try:
            rows = session.execute(
                text(
                    "SELECT parameter_name, parameter_value "
                    "FROM system_config WHERE category = 'momentum_death'"
                )
            ).fetchall()
            params = {r.parameter_name: r.parameter_value for r in rows}
        except Exception:
            logger.warning("Failed to load momentum death config, using defaults")
            return cls()

        if not params:
            return cls()

        kwargs: dict[str, object] = {}
        for db_name, field_name in _MOMENTUM_DEATH_DB_PARAM_MAP.items():
            raw = params.get(db_name)
            if raw is not None:
                try:
                    target_type = _MOMENTUM_DEATH_TYPE_MAP[field_name]
                    kwargs[field_name] = target_type(raw)
                except (ValueError, TypeError):
                    logger.warning("Invalid value for %s: %r", db_name, raw)
        return cls(**kwargs)
```

```python
# Modified ExitPriorityChecker.__init__ — add momentum_death_config parameter

class ExitPriorityChecker:
    def __init__(
        self,
        config: ExitPriorityConfig | None = None,
        *,
        atr_target_config: ATRTargetConfig | None = None,
        sr_zone_config: SRZoneConfig | None = None,
        dead_trade_config: DeadTradeConfig | None = None,
        max_time_config: MaxTimeConfig | None = None,
        momentum_death_config: MomentumDeathConfig | None = None,  # NEW
    ) -> None:
        self.config = config if config is not None else ExitPriorityConfig.defaults()
        self.atr_target_config = atr_target_config if atr_target_config is not None else ATRTargetConfig.defaults()
        self.sr_zone_config = sr_zone_config if sr_zone_config is not None else SRZoneConfig.defaults()
        self.dead_trade_config = dead_trade_config if dead_trade_config is not None else DeadTradeConfig.defaults()
        self.max_time_config = max_time_config if max_time_config is not None else MaxTimeConfig.defaults()
        self.momentum_death_config = momentum_death_config if momentum_death_config is not None else MomentumDeathConfig.defaults()  # NEW
```

```python
# Replace _check_momentum_death stub

def _check_momentum_death(
    self, position, market_data: dict,
) -> tuple[bool, Decimal | None, str]:
    """Check momentum death exit: RSI extreme + volume delta flip (Story 12.5).

    LONG exit: RSI > rsi_long_threshold AND volume_delta < 0
    SHORT exit: RSI < rsi_short_threshold AND volume_delta > 0
    """
    rsi = market_data.get("rsi")
    volume_delta = market_data.get("volume_delta")

    # Graceful skip if data missing
    if rsi is None or volume_delta is None:
        return (False, None, "")

    td = getattr(position, "trade_direction", "")
    if isinstance(td, str):
        td = td.upper()

    if td == "LONG":
        if rsi > self.momentum_death_config.rsi_long_threshold and volume_delta < 0:
            details = f"RSI={rsi:.1f} > {self.momentum_death_config.rsi_long_threshold}, volume_delta={volume_delta} < 0"
            return (True, market_data.get("current_price"), details)
    elif td == "SHORT":
        if rsi < self.momentum_death_config.rsi_short_threshold and volume_delta > 0:
            details = f"RSI={rsi:.1f} < {self.momentum_death_config.rsi_short_threshold}, volume_delta={volume_delta} > 0"
            return (True, market_data.get("current_price"), details)

    return (False, None, "")
```

### Seed File Config Params

Category: `momentum_death`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('momentum_death_rsi_long_threshold', '75.0', 'float', 'momentum_death', 60.0, 90.0, '75.0', 'RSI threshold for LONG momentum death (exit when RSI exceeds this AND volume delta flips negative)', TRUE),
    ('momentum_death_rsi_short_threshold', '25.0', 'float', 'momentum_death', 10.0, 40.0, '25.0', 'RSI threshold for SHORT momentum death (exit when RSI drops below this AND volume delta flips positive)', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Next available: 028 (follows 027 from Story 12.4).

### Edge Cases to Handle

1. **Missing RSI**: `market_data.get("rsi")` returns None → skip (no crash)
2. **Missing volume_delta**: `market_data.get("volume_delta")` returns None → skip (no crash)
3. **RSI exactly at threshold (75.0)**: Uses strict `>` for LONG, strict `<` for SHORT → NOT triggered at boundary
4. **Volume delta exactly 0**: Uses strict `< 0` for LONG, strict `> 0` for SHORT → NOT triggered at zero
5. **Unknown trade_direction**: Not "LONG" or "SHORT" → skip, return `(False, None, "")`
6. **Both conditions required**: RSI extreme alone is not enough; volume delta flip alone is not enough
7. **Per-account isolation**: Already handled by the existing `evaluate_account` method in ExitPriorityChecker — no additional work needed for Story 12.5

### How Momentum Death Fits the Exit Priority Chain

```
Priority 1: Stop-Loss      (Story 4.5) — always first, protective
Priority 2: ATR Target      (Story 10.4) — profit-taking at ATR multiple
Priority 3: S/R Zone        (Story 10.5) — profit-taking near S/R level
Priority 4: Momentum Death  (Story 12.5, THIS) — trend exhaustion signal
Priority 5: Dead Trade       (Story 10.6) — low confidence at halfway
Priority 6: Max Time         (Story 10.7) — time-based forced exit
```

Momentum Death at Priority 4 means it fires AFTER profit-taking exits (2, 3) but BEFORE time/quality exits (5, 6). This is correct: if the trend is exhausted, exit before waiting for dead-trade or max-time.

### Existing Test Pattern for Exit Framework

Tests in `tests/test_exit_priority_framework.py` use:
- `_make_position(symbol, account_id, direction, entry_price, ...)` helper
- `_make_market_data(current_price, ...)` helper
- Direct construction of `ExitPriorityChecker` with config params
- Assert on `result.should_exit`, `result.exit_reason`, `result.exit_priority`, `result.details`

For Story 12.5, create a NEW test file `tests/test_momentum_death_exit.py` (following the pattern of `test_dead_trade_exit.py`, `test_sr_zone_exit.py`, etc. — each exit type has its own test file).

### Testing Pattern

```python
# tests/test_momentum_death_exit.py

from types import SimpleNamespace
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.core.exit_manager import (
    ExitPriorityChecker,
    MomentumDeathConfig,
    EXIT_REASON_MOMENTUM_DEATH,
)


def _make_position(symbol="RELIANCE", account_id="acc1", trade_direction="LONG",
                   entry_price=Decimal("1000.00")):
    return SimpleNamespace(
        symbol=symbol, account_id=account_id, trade_direction=trade_direction,
        entry_price=entry_price,
    )


def _make_market_data(current_price=Decimal("1050.00"), rsi=78.0, volume_delta=-150):
    return {
        "current_price": current_price,
        "rsi": rsi,
        "volume_delta": volume_delta,
    }
```

### Project Structure Notes

- `backend/core/exit_manager.py` — MODIFIED: Add MomentumDeathConfig, replace stub
- `database/seeds/momentum_death_config.sql` — NEW: 2 config params
- `database/schemas/migrations/028_add_momentum_death_config.sql` — NEW: idempotent INSERT
- `tests/test_momentum_death_exit.py` — NEW: ~16 tests

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story 12.5 — Momentum Death Exit]
- [Source: backend/core/exit_manager.py — ExitPriorityChecker, _check_momentum_death stub at line 686]
- [Source: _bmad-output/implementation-artifacts/10-1-exit-priority-framework-implementation.md — Exit priority pattern]
- [Source: backend/core/indicators/rsi_engine.py — RSICalculator, RSIResult]
- [Source: backend/core/volume_delta_engine.py — VolumeDeltaCalculator, VolumeDeltaResult]
- [Source: database/schemas/system_config.sql — system_config table]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 25 tests pass (after review fixes)
- Full regression: 2564 passed, 2 skipped
- Migration numbered 028 (follows 027 from Story 12.4)
- Replaced stub at Priority 4 in exit framework with full momentum death logic

### Review Changes

- M1: Fixed `_check_momentum_death` to use `position.direction` instead of `position.trade_direction` — aligns with all other exit checkers
- M2: Fixed test helper `_make_position` to use `direction` field and `sl_price=None` default — prevents stop-loss interference, matches production field name
- L1: Added `TestMissingCurrentPrice` — verifies exit_price is None when current_price missing from market_data

### Change Log

- Modified `backend/core/exit_manager.py` — Added MomentumDeathConfig, replaced _check_momentum_death stub, fixed direction field
- Created `database/seeds/momentum_death_config.sql` — 2 config params
- Created `database/schemas/migrations/028_add_momentum_death_config.sql` — idempotent INSERT
- Created `tests/test_momentum_death_exit.py` — 25 tests covering all 10 ACs

### File List

- `backend/core/exit_manager.py` (MODIFIED)
- `database/seeds/momentum_death_config.sql` (NEW)
- `database/schemas/migrations/028_add_momentum_death_config.sql` (NEW)
- `tests/test_momentum_death_exit.py` (NEW)
