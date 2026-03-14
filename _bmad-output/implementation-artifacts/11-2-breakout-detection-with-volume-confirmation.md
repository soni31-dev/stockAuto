# Story 11.2: Breakout Detection with Volume Confirmation

Status: done

## Story

As a trading algorithm,
I want ORB breakouts detected with volume >120% and Nifty alignment,
so that only strong, confirmed breakouts are traded.

## Acceptance Criteria

1. **Given** a valid ORB range exists (`is_valid=True`) and current time is past capture end (>9:45 AM), **When** `check_breakout()` evaluates current candle, **Then** it checks if price breaks above `orb_high` (long breakout) or below `orb_low` (short breakout).

2. **Given** a price breakout is detected, **When** the candle volume is >120% of the 5-candle average volume, **Then** volume confirmation is TRUE. The comparison uses inclusive `>=` on the ratio (1.2).

3. **Given** a price breakout is detected, **When** Nifty 50 direction aligns with breakout direction (bullish breakout requires `nifty_direction="BULLISH"`, bearish requires `"BEARISH"`), **Then** Nifty alignment is TRUE.

4. **Given** both volume confirmation AND Nifty alignment are TRUE, **When** the result is returned, **Then** `is_confirmed=True`, `breakout_type="LONG"` or `"SHORT"`, and `reason="confirmed"`.

5. **Given** volume confirmation OR Nifty alignment is FALSE, **When** the result is returned, **Then** `is_confirmed=False` and `reason` indicates which check(s) failed: `"unconfirmed_volume"`, `"unconfirmed_nifty"`, or `"unconfirmed_volume_and_nifty"`.

6. **Given** price does NOT break above `orb_high` or below `orb_low`, **When** the checker evaluates, **Then** `breakout_type="NONE"`, `is_confirmed=False`, `reason="no_breakout"`.

7. **Given** the ORB range has `is_valid=False`, **When** the checker evaluates, **Then** it returns `breakout_type="NONE"`, `is_confirmed=False`, `reason="invalid_orb_range"` — graceful skip.

8. **Given** fewer than `volume_lookback_candles` recent candles are available, **When** volume confirmation is checked, **Then** volume confirmation defaults to FALSE with `reason` including `"insufficient_volume_data"`.

9. **Given** `ORBBreakoutConfig` exists in `system_config`, **When** config is loaded, **Then** it reads: `orb_breakout_volume_pct` (float, default 1.2), `orb_breakout_volume_lookback` (int, default 5), `orb_breakout_nifty_required` (bool, default true) — with frozen-dataclass defaults fallback.

10. **Given** `nifty_direction` is `"NEUTRAL"` or unknown, **When** Nifty alignment is checked AND `nifty_required=True`, **Then** Nifty alignment is FALSE.

11. **Given** the checker produces a result, **When** details are returned, **Then** the `ORBBreakoutResult` includes: symbol, breakout_type, is_confirmed, breakout_price, orb_high, orb_low, volume_ratio, nifty_aligned, reason — for full debuggability.

## Tasks / Subtasks

- [x] Task 1: Create `ORBBreakoutConfig` frozen dataclass (AC: #9)
  - [x] 1.1 Module-level defaults: `_DEFAULT_ORB_BREAKOUT_VOLUME_PCT = 1.2`, `_DEFAULT_ORB_BREAKOUT_VOLUME_LOOKBACK = 5`, `_DEFAULT_ORB_BREAKOUT_NIFTY_REQUIRED = True`
  - [x] 1.2 `_ORB_BREAKOUT_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `ORBBreakoutConfig` frozen dataclass with 3 fields: `volume_pct` (float), `volume_lookback` (int), `nifty_required` (bool)
  - [x] 1.4 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
- [x] Task 2: Create `ORBBreakoutResult` frozen dataclass (AC: #11)
  - [x] 2.1 Fields: `symbol` (str), `breakout_type` (str), `is_confirmed` (bool), `breakout_price` (Decimal|None), `orb_high` (Decimal), `orb_low` (Decimal), `volume_ratio` (float|None), `nifty_aligned` (bool), `reason` (str)
  - [x] 2.2 `no_breakout(symbol, orb_range)` classmethod factory for quick no-breakout results
- [x] Task 3: Create `ORBBreakoutDetector` engine class (AC: #1, #2, #3, #4, #5, #6, #7, #8, #10)
  - [x] 3.1 `__init__(self, config: ORBBreakoutConfig | None = None)`
  - [x] 3.2 `check_breakout(self, orb_range: ORBRangeData, current_candle: CandleData, recent_candles: list[CandleData], nifty_direction: str) -> ORBBreakoutResult`
  - [x] 3.3 Guard: `orb_range.is_valid is False` → return invalid_orb_range
  - [x] 3.4 Detect breakout direction: close > orb_high → LONG, close < orb_low → SHORT, else NONE
  - [x] 3.5 `_check_volume_confirmation(self, current_candle, recent_candles) -> tuple[bool, float|None]` — returns (confirmed, ratio)
  - [x] 3.6 `_check_nifty_alignment(self, breakout_type, nifty_direction) -> bool`
  - [x] 3.7 Combine confirmations and return ORBBreakoutResult with appropriate reason
  - [x] 3.8 `check_breakouts(self, orb_ranges: list[ORBRangeData], candle_map: dict[str, list[CandleData]], nifty_direction: str) -> list[ORBBreakoutResult]` — batch check for multiple symbols
- [x] Task 4: Create database seed for config params (AC: #9)
  - [x] 4.1 `database/seeds/orb_breakout_config.sql` — 3 config params with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create database migration (AC: #9)
  - [x] 5.1 Migration file `022_add_orb_breakout_config.sql` — idempotent INSERT
- [x] Task 6: Create comprehensive tests (all ACs)
  - [x] 6.1 ORBBreakoutConfig tests: defaults, from_database, partial/empty/error, frozen immutability
  - [x] 6.2 Long breakout confirmed: close > orb_high, volume >= 120%, Nifty BULLISH (AC #1, #2, #3, #4)
  - [x] 6.3 Short breakout confirmed: close < orb_low, volume >= 120%, Nifty BEARISH (AC #1, #2, #3, #4)
  - [x] 6.4 Unconfirmed — volume below threshold: close > orb_high but volume < 120% (AC #5)
  - [x] 6.5 Unconfirmed — Nifty misaligned: close > orb_high, volume OK, but Nifty BEARISH (AC #5)
  - [x] 6.6 Unconfirmed — both volume and Nifty fail (AC #5)
  - [x] 6.7 No breakout — price within ORB range (AC #6)
  - [x] 6.8 Invalid ORB range (is_valid=False) → graceful skip (AC #7)
  - [x] 6.9 Insufficient volume data (< 5 candles) → volume unconfirmed (AC #8)
  - [x] 6.10 Volume exactly at 120% → confirmed (inclusive >=) (AC #2)
  - [x] 6.11 Nifty direction NEUTRAL → alignment FALSE (AC #10)
  - [x] 6.12 Nifty required=False → alignment always TRUE regardless of direction (AC #9)
  - [x] 6.13 Custom config (volume_pct=1.5, lookback=10) works correctly
  - [x] 6.14 Batch check_breakouts: multiple symbols, mixed results
  - [x] 6.15 Result object has all expected fields (AC #11)
  - [x] 6.16 Zero volume in recent candles → average is 0, volume_ratio is None, unconfirmed
  - [x] 6.17 Breakout price matches current_candle.close

## Dev Notes

### Critical Architecture Constraints

- **File location**: Create NEW `backend/core/orb_breakout_detector.py`. Do NOT modify `backend/core/orb_detector.py` (Story 2.6, complete). Separation of concerns: capture (2.6/11.1) vs breakout detection (11.2).
- **Pure engine pattern**: `ORBBreakoutDetector` receives all data via parameters. It does NOT query the database, call WebSockets, or place orders. The caller provides ORB ranges, candle data, and Nifty direction.
- **Frozen dataclasses**: `ORBBreakoutConfig` and `ORBBreakoutResult` MUST use `@dataclass(frozen=True)`.
- **Imports from Story 2.6**: Import `ORBRangeData` from `backend.core.orb_detector`. Import `CandleData` from `backend.core.pattern_detector`.
- **No entry order placement**: The detector returns `ORBBreakoutResult`. The caller (orchestration layer, future story) decides whether to place an entry order based on `is_confirmed=True`.

### Dependency on Story 11.1 (ORB Range Service)

Story 11.1 adds `ORBRangeService` for persisting and retrieving ORB ranges. Story 11.2's `ORBBreakoutDetector` receives `ORBRangeData` objects as input — it doesn't care whether they came from the database (via ORBRangeService) or from in-memory detection (via ORBSetupDetector). This makes 11.2 implementable independently of 11.1's persistence layer.

### Breakout Detection Logic

```
1. Guard: orb_range.is_valid is False → return "invalid_orb_range"
2. current_close = current_candle.close
3. If current_close > orb_range.orb_high → breakout_type = "LONG"
   If current_close < orb_range.orb_low → breakout_type = "SHORT"
   Else → return "no_breakout"
4. Volume check: current_candle.volume / avg(recent_candles.volume) >= config.volume_pct
5. Nifty check: (LONG requires BULLISH) or (SHORT requires BEARISH), or skip if not required
6. Combine: is_confirmed = volume_ok AND nifty_ok
```

### Volume Confirmation Calculation

```python
def _check_volume_confirmation(self, current_candle, recent_candles):
    if len(recent_candles) < self.config.volume_lookback:
        return (False, None)

    lookback = recent_candles[-self.config.volume_lookback:]
    avg_volume = sum(c.volume for c in lookback) / len(lookback)

    if avg_volume <= 0:
        return (False, None)

    ratio = current_candle.volume / avg_volume
    return (ratio >= self.config.volume_pct, ratio)
```

The 5-candle average uses the LAST 5 candles from `recent_candles` (not including the current breakout candle). This matches the confidence engine pattern of excluding the current candle from average calculations.

### Nifty Alignment Logic

```python
def _check_nifty_alignment(self, breakout_type: str, nifty_direction: str) -> bool:
    if not self.config.nifty_required:
        return True

    if breakout_type == "LONG":
        return nifty_direction == "BULLISH"
    elif breakout_type == "SHORT":
        return nifty_direction == "BEARISH"

    return False
```

The **caller** determines Nifty direction from Nifty 50 candle data. Convention:
- `"BULLISH"` = Nifty candle close > open (green candle)
- `"BEARISH"` = Nifty candle close < open (red candle)
- `"NEUTRAL"` = Nifty flat (close == open)

There is currently NO intraday Nifty direction tracking in the codebase. Story 7.1 only tracks daily relative strength for watchlist filtering. The caller must compute Nifty direction from live candle data and pass it to the detector.

### Reason String Convention

The `reason` field in `ORBBreakoutResult` follows a structured convention:
- `"confirmed"` — both volume and Nifty checks pass
- `"no_breakout"` — price within ORB range
- `"invalid_orb_range"` — ORB range is_valid=False
- `"unconfirmed_volume"` — volume check failed, Nifty OK
- `"unconfirmed_nifty"` — Nifty check failed, volume OK
- `"unconfirmed_volume_and_nifty"` — both failed
- `"insufficient_volume_data"` — not enough candles for volume average
- `"insufficient_volume_data_and_nifty"` — insufficient candles AND Nifty misaligned

### Config Loading Pattern (Follow Exactly)

```python
_ORB_BREAKOUT_DB_PARAM_MAP: dict[str, str] = {
    "orb_breakout_volume_pct": "volume_pct",
    "orb_breakout_volume_lookback": "volume_lookback",
    "orb_breakout_nifty_required": "nifty_required",
}
```

Module-level defaults:
```python
_DEFAULT_ORB_BREAKOUT_VOLUME_PCT = 1.2
_DEFAULT_ORB_BREAKOUT_VOLUME_LOOKBACK = 5
_DEFAULT_ORB_BREAKOUT_NIFTY_REQUIRED = True
```

Query scope: `WHERE category = 'orb_breakout'`

### Seed File Config Params

Category: `orb_breakout`

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('orb_breakout_volume_pct', '1.2', 'float', 'orb_breakout', 0.5, 5.0, '1.2', 'Minimum volume ratio vs 5-candle average for breakout confirmation (1.2 = 120%)', TRUE),
    ('orb_breakout_volume_lookback', '5', 'int', 'orb_breakout', 1, 20, '5', 'Number of prior candles for volume average calculation', TRUE),
    ('orb_breakout_nifty_required', 'true', 'bool', 'orb_breakout', NULL, NULL, 'true', 'Require Nifty 50 directional alignment for breakout confirmation', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Check `database/schemas/migrations/` at implementation time for the next available number. As of Story 10.7 completion, the highest is `020_add_max_time_config.sql`. Story 11.1 does NOT add migrations (no new schema/config). Next available: 021.

### Batch Check Pattern

```python
def check_breakouts(
    self,
    orb_ranges: list[ORBRangeData],
    candle_map: dict[str, list[CandleData]],
    nifty_direction: str,
) -> list[ORBBreakoutResult]:
    """Batch check breakouts for multiple symbols.

    Args:
        orb_ranges: Valid ORB ranges from ORBRangeService
        candle_map: symbol → list of candles (last candle is current)
        nifty_direction: "BULLISH", "BEARISH", or "NEUTRAL"
    """
    results = []
    for orb_range in orb_ranges:
        candles = candle_map.get(orb_range.symbol, [])
        if not candles:
            results.append(ORBBreakoutResult.no_breakout(orb_range.symbol, orb_range))
            continue
        current_candle = candles[-1]
        recent_candles = candles[:-1]
        result = self.check_breakout(orb_range, current_candle, recent_candles, nifty_direction)
        results.append(result)
    return results
```

### Existing Volume Pattern Reference

The confidence engine (`backend/core/confidence_engine.py:281-320`) uses a similar volume ratio pattern:
- `avg_volume = sum(c.volume for c in historical) / len(historical)`
- `ratio = current_volume / avg_volume`
- Threshold comparison with configured multiplier

Story 11.2 follows the same pattern but with different defaults (5-candle lookback, 1.2x threshold vs confidence engine's 20-candle, 1.5x).

### CandleData Reference (from pattern_detector.py)

```python
@dataclass(frozen=True)
class CandleData:
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    symbol: str
    timeframe: str
    timestamp: datetime
```

### Edge Cases to Handle

1. **Invalid ORB range (is_valid=False)**: Return graceful skip, do not check breakout.
2. **Price exactly at orb_high or orb_low**: NOT a breakout (strict `>` for high, strict `<` for low).
3. **Volume exactly at 120%**: IS confirmed (inclusive `>=`).
4. **Fewer than 5 recent candles**: Volume unconfirmed, include in reason.
5. **Zero average volume**: Volume ratio cannot be calculated, unconfirmed.
6. **Nifty NEUTRAL**: Alignment is FALSE (neutral does not align with either direction).
7. **nifty_required=False**: Skip Nifty check entirely, alignment always TRUE.
8. **Empty candle list in batch**: Return no_breakout for that symbol.
9. **Price breaks both high AND low (extreme gap candle)**: Use close to determine direction — close > orb_high → LONG takes precedence.

### Testing Pattern

- **Create `tests/test_orb_breakout_detector.py`** (separate file, matches project pattern).
- **Use `SimpleNamespace` or construct real `CandleData` objects** for test candles. Since `CandleData` is a frozen dataclass with specific fields, construct real instances.
- **Use real `ORBRangeData` objects** from `backend.core.orb_detector`.
- **Helper function** `_make_candle(close, volume, ...)` for creating test candles concisely.
- **Helper function** `_make_orb_range(orb_high, orb_low, is_valid=True)` for test ORB ranges.
- **Test baseline**: All existing tests must pass — no regressions.

### Project Structure Notes

- `backend/core/orb_breakout_detector.py` — NEW file. ORBBreakoutDetector, ORBBreakoutConfig, ORBBreakoutResult
- `database/seeds/orb_breakout_config.sql` — NEW file. 3 config params
- `database/schemas/migrations/022_add_orb_breakout_config.sql` — NEW file. Idempotent INSERT
- `tests/test_orb_breakout_detector.py` — NEW file. Comprehensive tests
- `backend/core/orb_detector.py` — NOT MODIFIED (import ORBRangeData only)
- `backend/core/pattern_detector.py` — NOT MODIFIED (import CandleData only)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 11 — Story 11.2 requirements]
- [Source: backend/core/orb_detector.py — ORBRangeData, ORBConfig (Story 2.6)]
- [Source: backend/core/pattern_detector.py — CandleData frozen dataclass]
- [Source: backend/core/confidence_engine.py:281-320 — Volume scoring ratio pattern]
- [Source: backend/core/stock_selector.py:143-158 — Nifty RS calculation (daily only, not intraday)]
- [Source: _bmad-output/implementation-artifacts/11-1-orb-range-capture-9-15-9-45-am-min-0-5-range.md — Story 11.1 ORBRangeService]
- [Source: database/schemas/orb_ranges.sql — orb_ranges table schema]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — all 23 tests passed on first implementation.

### Completion Notes List
- 23 tests in tests/test_orb_breakout_detector.py covering all 11 ACs
- Pure engine: receives ORBRangeData + CandleData + nifty_direction, returns ORBBreakoutResult
- Strict breakout: close > orb_high (LONG), close < orb_low (SHORT), exactly at boundary = no breakout
- Volume confirmation: current_volume / avg(last N candles) >= config.volume_pct
- Nifty alignment: LONG requires BULLISH, SHORT requires BEARISH, configurable skip
- Reason string convention: confirmed, no_breakout, invalid_orb_range, unconfirmed_volume, etc.
- Migration 022 (021 was taken by Story 10.8 trailing_tighten_config)
- 2398 regression tests pass, 0 failures

### Change Log
- `backend/core/orb_breakout_detector.py`: NEW — ORBBreakoutConfig, ORBBreakoutResult, ORBBreakoutDetector
- `database/seeds/orb_breakout_config.sql`: NEW — 3 config params in 'orb_breakout' category
- `database/schemas/migrations/022_add_orb_breakout_config.sql`: NEW — idempotent INSERT
- `tests/test_orb_breakout_detector.py`: NEW — 24 tests covering all ACs

#### Review Changes (2026-03-13)
- M1: Added test `test_insufficient_volume_data_and_nifty_misaligned` for untested `insufficient_volume_data_and_nifty` reason path; documented reason in Dev Notes
- M2: Fixed batch test `test_batch_mixed_results` — INFY recent candles now created with `symbol="INFY"` instead of default "RELIANCE"
- M3: Moved `ORBBreakoutConfig`/`ORBBreakoutDetector` imports to top-level in test file; removed all redundant local imports
- M4: Fixed stale migration number reference in Project Structure Notes (021 → 022)
- L1: Accepted — `no_breakout()` factory redundant symbol param is harmless, consistent with similar factories
- L2: Accepted — zero current candle volume is implicitly covered by ratio math (0/avg = 0.0 < 1.2)

### File List
- backend/core/orb_breakout_detector.py (NEW)
- database/seeds/orb_breakout_config.sql (NEW)
- database/schemas/migrations/022_add_orb_breakout_config.sql (NEW)
- tests/test_orb_breakout_detector.py (NEW)
