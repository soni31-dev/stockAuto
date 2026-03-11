# Story 6.2: VWAP Consistency Analysis for Range Detection

Status: done

## Story

As a trading algorithm,
I want VWAP consistency analyzed over a rolling window,
so that I can detect ranging markets where price oscillates tightly around VWAP.

## Acceptance Criteria

1. **Given** candle data with volume exists for a symbol, **when** the VWAP engine calculates VWAP, **then** it computes VWAP as `cumulative(typical_price × volume) / cumulative(volume)` where `typical_price = (high + low + close) / 3`, resetting cumulatives at the start of each new trading day.

2. **Given** VWAP values are computed and at least `VWAP_CONSISTENCY_WINDOW` (default 20) candles are available, **when** consistency is calculated, **then** it returns the percentage of candles in the window where `|close - VWAP| / VWAP <= VWAP_CONSISTENCY_TOLERANCE_PCT` (default 0.5%).

3. **Given** computed VWAP consistency, **when** the value is interpreted, **then** consistency >= `VWAP_RANGING_THRESHOLD` (default 70%) indicates a ranging market (`is_ranging = True`).

4. **Given** VWAP configuration parameters, **then** `VWAP_CONSISTENCY_WINDOW` (default 20), `VWAP_CONSISTENCY_TOLERANCE_PCT` (default 0.005), and `VWAP_RANGING_THRESHOLD` (default 0.70) are stored in `system_config` table with category `'vwap'`.

5. **Given** insufficient candle data (fewer than 1 candle for VWAP, fewer than `window` candles for consistency), **when** calculation is attempted, **then** the result returns `None` for all computed values (vwap_value, consistency_pct) without error.

6. **Given** the VWAP calculator, **when** `calculate_batch()` is called with multiple symbol/timeframe groups, **then** all groups are processed with per-entry error handling (one symbol failure doesn't crash the batch).

7. **Given** the VWAP configuration, **when** `VWAPConfig.from_database(session)` is called, **then** parameters are loaded from `system_config` table with fallback to defaults on error or missing values.

## Tasks / Subtasks

- [x] Task 1: Create VWAPConfig frozen dataclass with database loading (AC: #4, #7)
  - [x] 1.1 Create `backend/core/indicators/vwap_engine.py` with module-level defaults: `DEFAULT_VWAP_WINDOW = 20`, `DEFAULT_VWAP_TOLERANCE = 0.005`, `DEFAULT_VWAP_RANGING_THRESHOLD = 0.70`
  - [x] 1.2 Add `VWAPConfig` frozen dataclass with fields: `window: int`, `tolerance: float`, `ranging_threshold: float`
  - [x] 1.3 Add `defaults()` classmethod returning default config
  - [x] 1.4 Add `from_database(session)` classmethod with `_DB_PARAM_MAP` loading from `system_config` WHERE category = 'vwap'
  - [x] 1.5 Create `database/seeds/vwap_config.sql` with 3 parameters: `vwap_consistency_window`, `vwap_consistency_tolerance_pct`, `vwap_ranging_threshold`
  - [x] 1.6 Write unit tests for VWAPConfig (defaults, frozen, from_database success/error/partial/empty)

- [x] Task 2: Create VWAPResult frozen dataclass (AC: #1, #3, #5)
  - [x] 2.1 Add `VWAPResult` frozen dataclass with fields: `symbol: str`, `timeframe: str`, `vwap_value: float | None`, `consistency_pct: float | None`, `window_size: int`, `is_ranging: bool | None`
  - [x] 2.2 Write unit tests for VWAPResult (creation with values, creation with None, frozen)

- [x] Task 3: Implement VWAP calculation math (AC: #1, #5)
  - [x] 3.1 Add `VWAPCalculator.__init__(config: VWAPConfig | None = None)` with cache dict
  - [x] 3.2 Implement `calculate_vwap(candles: list[CandleData]) -> list[float]` returning per-candle cumulative VWAP values with daily reset
  - [x] 3.3 Handle daily reset: detect new trading day from timestamps (date change), reset cumulative sums
  - [x] 3.4 Handle edge cases: zero volume candles (skip in cumulative), empty candles, single candle
  - [x] 3.5 Write unit tests for calculate_vwap: normal multi-candle, daily reset, zero volume, empty, single candle, value correctness with known data

- [x] Task 4: Implement VWAP consistency analysis (AC: #2, #3, #5)
  - [x] 4.1 Implement `calculate_consistency(closes: list[float], vwap_values: list[float], window: int, tolerance: float) -> float | None` returning percentage of last `window` candles within tolerance
  - [x] 4.2 Handle insufficient data: return None when len(closes) < window or len(vwap_values) < window
  - [x] 4.3 Handle edge case: VWAP value of 0 (avoid division by zero)
  - [x] 4.4 Write unit tests: high consistency (ranging), low consistency (trending), insufficient data, exact window size, zero VWAP, all within tolerance, none within tolerance

- [x] Task 5: Implement calculate_for_symbol and calculate_batch (AC: #2, #6)
  - [x] 5.1 Add `calculate_for_symbol(symbol, timeframe, candles) -> VWAPResult` with caching
  - [x] 5.2 Add `calculate_batch(candle_groups) -> list[VWAPResult]` with per-entry error handling
  - [x] 5.3 Add `clear_cache()` method
  - [x] 5.4 Write tests for calculate_for_symbol (normal, insufficient data, empty candles)
  - [x] 5.5 Write tests for cache (hit, clear)
  - [x] 5.6 Write tests for batch (multiple symbols, error resilience, empty input)

- [x] Task 6: Verify all existing tests still pass (AC: all)
  - [x] 6.1 Run full test suite — 1429 passed, 2 skipped, 0 failed (40 new VWAP tests added)

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/indicators/vwap_engine.py` — follows the same directory as `ema_engine.py`, `rsi_engine.py`, `macd_engine.py`, `adx_engine.py`
- **Architecture mapping**: Architecture specifies `indicators/vwap_engine.py` for "VWAP with SD Bands". Story 6.2 implements the core VWAP + consistency analysis only. SD bands are Story 9.2 scope — do NOT implement them here.
- **TA-Lib**: Do NOT use TA-Lib. All existing indicators use pure Python math. Follow the same pattern.
- **PRD FR-2.2**: "Calculate VWAP for Nifty 50 and measure price consistency around VWAP over last 20 candles"
- **PRD config params**: `VWAP_CONSISTENCY_WINDOW_CANDLES` (20), `VWAP_CONSISTENCY_TOLERANCE_PCT` (0.005), `VWAP_RANGING_CONSISTENCY_THRESHOLD_PCT` (0.70)
- **Caching**: Architecture says "VWAP calculated incrementally" — use same cache key pattern as other indicators: `(symbol, timeframe, last_candle_timestamp)` for the VWAPResult

### VWAP Calculation Algorithm

VWAP uses the **Typical Price** and cumulative sums, resetting daily:

```
1. Typical Price (TP) = (high + low + close) / 3

2. For each candle (cumulative from market open):
   cumulative_tp_vol += TP × volume
   cumulative_vol += volume
   VWAP = cumulative_tp_vol / cumulative_vol

3. Daily Reset:
   At the start of each new trading day (detected by date change in timestamps),
   reset cumulative_tp_vol = 0 and cumulative_vol = 0

4. Zero Volume Handling:
   If a candle has volume = 0, skip it in cumulative sums.
   The VWAP for that candle = previous VWAP (carry forward).
   If ALL candles have zero volume, VWAP = 0.0 (or None).
```

### VWAP Consistency Algorithm

```
1. Given VWAP values per candle and close prices:
2. Take the last `window` candles (default 20)
3. For each candle i in the window:
   within_tolerance = |close[i] - vwap[i]| / vwap[i] <= tolerance
4. consistency_pct = count(within_tolerance) / window
5. is_ranging = consistency_pct >= ranging_threshold (default 0.70)
```

**Output ranges**: `consistency_pct` is 0.0 to 1.0 (representing 0% to 100%).

### Key Differences from ADX/RSI/MACD

1. **VWAP needs volume** — Other indicators only use price data. VWAP requires `CandleData.volume`.
2. **VWAP resets daily** — Unlike rolling-window indicators, VWAP is cumulative from market open and resets each day.
3. **VWAP is per-candle, not per-series** — The output is a list of VWAP values, one per candle (cumulative), not a smoothed single value.
4. **Consistency is a secondary metric** — VWAP itself is the intermediate calculation; the consistency percentage is the primary output for regime detection.
5. **No Wilder's smoothing** — VWAP uses simple cumulative division, not exponential smoothing.
6. **Daily reset detection** — Must detect trading day boundaries from candle timestamps (date part changes).

### PRD vs Epics Discrepancy

- **Epics AC**: "±1% of VWAP" tolerance, "frequently breaks ±2%" for trending
- **PRD FR-2.2**: "±0.5% of VWAP" tolerance (with configurable `VWAP_CONSISTENCY_TOLERANCE_PCT = 0.005`)
- **Resolution**: Use PRD values as defaults (more specific, configurable). The PRD's ±0.5% is the `tolerance` config parameter. Users can adjust via system_config.
- **Trending detection**: The consistency_pct < 50% (from FR-2.4) implies trending. Story 6.2 computes and returns the metric; Story 6.4 interprets it for regime classification.

### Existing Indicator Engine Pattern to Follow EXACTLY

Every indicator in `backend/core/indicators/` follows this exact pattern:

```python
# Module-level defaults
DEFAULT_VWAP_WINDOW = 20

@dataclass(frozen=True)
class VWAPConfig:
    window: int = DEFAULT_VWAP_WINDOW
    # ... fields ...

    _DB_PARAM_MAP: ClassVar[dict[str, str]] = {  # Note: actually module-level in existing code
        "vwap_consistency_window": "window",
        # ...
    }

    @classmethod
    def defaults(cls) -> "VWAPConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "VWAPConfig":
        try:
            result = session.execute(select(...).where(category == "vwap"))
            rows = result.all()
            if not rows:
                return cls.defaults()
            # Parse rows, map to fields, merge with defaults
            return cls(**kwargs)
        except Exception:
            logger.warning("Failed to load VWAP config from database, using defaults")
            return cls.defaults()

@dataclass(frozen=True)
class VWAPResult:
    symbol: str
    timeframe: str
    vwap_value: float | None    # Latest VWAP value (None if insufficient data)
    consistency_pct: float | None  # 0.0 to 1.0 (None if insufficient window)
    window_size: int
    is_ranging: bool | None     # consistency_pct >= ranging_threshold

class VWAPCalculator:
    def __init__(self, config: VWAPConfig | None = None):
        self.config = config or VWAPConfig.defaults()
        self._cache: dict[tuple[str, str, datetime], VWAPResult] = {}

    def calculate_vwap(self, candles: list[CandleData]) -> list[float]:
        """Core VWAP calculation returning per-candle VWAP values.
        Resets cumulatives on day boundary."""
        ...

    def calculate_consistency(self, closes, vwap_values, window, tolerance) -> float | None:
        """Consistency percentage over last N candles."""
        ...

    def calculate_for_symbol(self, symbol, timeframe, candles) -> VWAPResult:
        """Calculate with caching."""
        ...

    def calculate_batch(self, candle_groups) -> list[VWAPResult]:
        """Batch with per-entry error handling."""
        ...

    def clear_cache(self):
        self._cache.clear()
```

**CRITICAL**: The `_DB_PARAM_MAP` in existing engines (RSI, MACD, ADX) is a **module-level** dict, NOT a ClassVar. Follow the exact same pattern.

### CandleData Fields Available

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

- Extract typical price: `float(c.high + c.low + c.close) / 3.0`
- Extract close: `float(c.close)`
- Extract volume: `c.volume` (int)
- Detect day change: `c.timestamp.date()` compared to previous candle

### What NOT To Do

- Do NOT use TA-Lib — all existing indicators use pure Python math
- Do NOT create a new directory — place in existing `backend/core/indicators/`
- Do NOT create a database model/ORM for VWAP results — results are in-memory cached dataclasses, not persisted (consistent with RSI/MACD/EMA/ADX pattern)
- Do NOT implement VWAP bands (±1 SD, ±2 SD) — that's Story 9.2
- Do NOT implement VWAP pullback detection — that's Story 9.3
- Do NOT implement regime classification logic — that's Story 6.4 (`core/market_regime.py`)
- Do NOT implement ATR — that's Story 6.3
- Do NOT modify `confidence_engine.py` — VWAP integration into scoring is a later story
- Do NOT import or depend on any external indicator libraries
- Do NOT use `from __future__ import annotations` — existing indicator engines don't use it
- Do NOT create API endpoints — this is a calculation engine only
- Do NOT modify any existing files (except potentially `__init__.py` imports)

### Project Structure Notes

New files:
```
backend/core/indicators/vwap_engine.py   # VWAPConfig, VWAPResult, VWAPCalculator
database/seeds/vwap_config.sql           # system_config seeds for VWAP parameters
tests/test_vwap_engine.py                # All VWAP tests
```

No existing files need modification.

### Previous Story Intelligence

From Story 6.1 (ADX Calculation for Trend Strength):
- **Test baseline**: 1389 passed, 2 skipped, 0 failed (31 ADX tests)
- **Frozen dataclass pattern**: All config and result types use `@dataclass(frozen=True)` with all-default fields
- **Code review findings**: (1) Don't use conditional assertions in tests — assert list length first; (2) Error resilience tests must actually trigger exceptions; (3) Test partial data scenarios (partial values populated, some None)
- **Timestamp handling**: Use `base_ts + timedelta(minutes=i * 5)` for test timestamps — do NOT compute `datetime(2026, 3, 8, 9, 15 + i * 5)` which overflows at i>=10
- **Config loading pattern**: `from sqlalchemy import text` inside the method (lazy import), raw SQL query with category filter, map rows via `_DB_PARAM_MAP`

### Testing Standards

- Framework: `pytest` + `pytest-asyncio` (async only if needed — config from_database uses sync session)
- Helper functions: `_make_candle()`, `_make_candle_sequence()` for creating test data
- **VWAP-specific test helpers**: Need `_make_ranging_vwap_data()` (prices oscillating near VWAP) and `_make_trending_vwap_data()` (prices diverging from VWAP)
- Test class structure follows exact pattern from `test_adx_engine.py`:
  - `TestVWAPConfig` — defaults, frozen, from_database (success, error, empty, partial)
  - `TestVWAPResult` — creation with values, creation with None, frozen
  - `TestCalculateVWAP` — normal, daily reset, zero volume, empty, single candle, value correctness
  - `TestCalculateConsistency` — high consistency, low consistency, insufficient data, exact window, zero VWAP, boundary values
  - `TestVWAPCalculateForSymbol` — normal result, insufficient data, empty candles
  - `TestVWAPCache` — cache hit, clear cache
  - `TestVWAPBatch` — multiple symbols, error resilience, empty input
- CandleData fields: open, high, low, close (Decimal), volume (int), symbol, timeframe, timestamp
- Test timestamps: `datetime(2026, 3, 8, hour, minute)` with 5-minute increments
- **IMPORTANT**: For daily reset tests, use candles spanning two dates (e.g., `datetime(2026, 3, 7, ...)` and `datetime(2026, 3, 8, ...)`)
- Must not break existing 1389 tests

### Git Intelligence

Recent commits follow pattern: `feat: Story X.Y - Title`
- Files consistently placed in established directories
- Tests always included in same commit as implementation
- New indicator engines: `backend/core/indicators/<name>_engine.py` + `tests/test_<name>_engine.py` + `database/seeds/<name>_config.sql`

### References

- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.2] — VWAP Consistency Analysis: cumsum formula, ±0.5% tolerance, 20-candle window, >70% = RANGING, <50% = TRENDING
- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.2 Input Fields] — Config params: VWAP_CONSISTENCY_WINDOW_CANDLES (20), VWAP_CONSISTENCY_TOLERANCE_PCT (0.005), VWAP_RANGING_CONSISTENCY_THRESHOLD_PCT (0.70)
- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.2 Error Handling] — Zero volume: use previous VWAP; insufficient data: wait for 20 candles; daily reset at market open
- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.4] — Regime classification: TRENDING (VWAP consistency <50%), RANGING (VWAP consistency >70%), combined with ADX and ATR
- [Source: _bmad-output/planning-artifacts/epics.md#Epic 6, Story 6.2] — User story, acceptance criteria (±1% tolerance variant)
- [Source: _bmad-output/planning-artifacts/epics.md#Epic 6, Story 6.4] — Market Regime Classification will consume VWAP consistency as input
- [Source: _bmad-output/planning-artifacts/epics.md#Epic 9, Story 9.2] — VWAP with SD Bands (future, NOT in scope)
- [Source: _bmad-output/planning-artifacts/architecture.md#Directory Structure] — `core/indicators/vwap_engine.py`
- [Source: _bmad-output/planning-artifacts/architecture.md#Performance Optimization] — "VWAP calculated incrementally"
- [Source: backend/core/indicators/adx_engine.py] — Most recent indicator engine pattern (ADX from Story 6.1)
- [Source: backend/core/indicators/rsi_engine.py] — RSIConfig/RSICalculator pattern, config from_database
- [Source: backend/core/pattern_detector.py] — CandleData frozen dataclass with open, high, low, close (Decimal), volume, symbol, timeframe, timestamp
- [Source: _bmad-output/implementation-artifacts/6-1-adx-calculation-for-trend-strength.md] — Previous story learnings, code review findings

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- No issues encountered during implementation.

### Completion Notes List

- All 6 tasks (23 subtasks) completed via TDD Red-Green-Refactor
- 40 new tests added across 8 test classes
- Pure Python cumulative VWAP with daily reset — no TA-Lib dependency
- Follows exact pattern from ADX/RSI/MACD engines (frozen dataclasses, cache, batch, config from DB)
- VWAP uses Typical Price `(H+L+C)/3 × Volume`, cumulative from market open, resets on date change
- Consistency metric: rolling window (default 20) checks `|close - VWAP| / VWAP <= tolerance`
- Edge cases handled: zero volume (carry forward), all-zero volume, daily reset, insufficient data, zero VWAP
- Full regression: 1429 passed, 2 skipped, 0 failed (1389 baseline + 40 new VWAP tests)

### Code Review Findings & Fixes

| ID | Severity | Category | Finding | Fix Applied |
|----|----------|----------|---------|-------------|
| F1 | MEDIUM | Test Quality | Conditional assertions in `test_ranging_data_is_ranging_true` and `test_trending_data_is_ranging_false` — `if result.consistency_pct is not None:` guards could silently skip assertions | Replaced with `assert result.consistency_pct is not None` followed by unconditional value assertions |
| F2 | MEDIUM | Test Quality | `test_zero_vwap_handled` only asserts `result is not None` without verifying the actual value | Changed to `assert result == 0.0` to verify zero-volume carry-forward behavior |
| F3 | MEDIUM | Test Coverage | No integration test for multi-day VWAP with consistency — daily reset + consistency analysis not tested together | Added `test_multi_day_candles_with_consistency` spanning 2 dates (25 candles total) verifying daily reset and consistency output |

- Post-fix regression: 1430 passed, 2 skipped, 0 failed (41 VWAP tests)

### Change Log

- Created `backend/core/indicators/vwap_engine.py` — VWAPConfig, VWAPResult, VWAPCalculator
- Created `database/seeds/vwap_config.sql` — 3 system_config parameters (window, tolerance, ranging_threshold)
- Created `tests/test_vwap_engine.py` — 40 tests covering config, result, VWAP math, consistency, caching, batch
- Modified `tests/test_vwap_engine.py` — Code review fixes: unconditional assertions (F1), zero-value assertion (F2), multi-day integration test (F3) — 41 tests total

### File List

- `backend/core/indicators/vwap_engine.py` (new)
- `database/seeds/vwap_config.sql` (new)
- `tests/test_vwap_engine.py` (new)
