# Story 6.3: ATR Volatility Classification

Status: done

## Story

As a trading algorithm,
I want ATR (Average True Range) calculated and classified into volatility levels,
so that I can detect volatile markets and adjust strategy accordingly.

## Acceptance Criteria

1. **Given** candle data with at least `ATR_PERIOD + 1` (default 15) bars exists for a symbol, **when** the ATR engine calculates ATR, **then** it computes True Range as `max(high - low, |high - prev_close|, |low - prev_close|)` and applies Wilder's smoothing over the configured period (default 14).

2. **Given** ATR is calculated, **when** ATR% is computed, **then** `ATR% = (ATR / close_price) × 100` using the last candle's close as the denominator.

3. **Given** ATR values are computed and at least `ATR_AVERAGE_PERIOD` (default 20) ATR values exist, **when** the ATR average is calculated, **then** it returns the simple moving average (SMA) of the last `ATR_AVERAGE_PERIOD` ATR values.

4. **Given** computed ATR%, **when** volatility is classified by percentage, **then** ATR% < 0.5% = `LOW`, ATR% 0.5–2% = `NORMAL`, ATR% > 2% = `HIGH`. Thresholds are configurable via `ATR_PCT_LOW_THRESHOLD` and `ATR_PCT_HIGH_THRESHOLD`.

5. **Given** computed ATR and ATR average, **when** volatility is classified by relative level, **then** ATR < `ATR_ELEVATED_MULTIPLIER` × ATR_avg = `NORMAL`, ATR between elevated and volatile multipliers = `ELEVATED`, ATR > `ATR_VOLATILE_MULTIPLIER` × ATR_avg = `HIGH`. Returns `None` if ATR_avg is unavailable.

6. **Given** ATR configuration parameters, **then** `ATR_PERIOD` (default 14), `ATR_AVERAGE_PERIOD` (default 20), `ATR_VOLATILE_MULTIPLIER` (default 2.0), `ATR_ELEVATED_MULTIPLIER` (default 1.5), `ATR_PCT_LOW_THRESHOLD` (default 0.5), `ATR_PCT_HIGH_THRESHOLD` (default 2.0) are stored in `system_config` table with category `'atr'`.

7. **Given** insufficient candle data (fewer than `period + 1` candles), **when** ATR calculation is attempted, **then** the result returns `None` for all computed values (atr_value, atr_pct, atr_avg, volatility_class, volatility_level) without error.

8. **Given** the ATR calculator, **when** `calculate_batch()` is called with multiple symbol/timeframe groups, **then** all groups are processed with per-entry error handling (one symbol failure doesn't crash the batch).

9. **Given** the ATR configuration, **when** `ATRConfig.from_database(session)` is called, **then** parameters are loaded from `system_config` table with fallback to defaults on error or missing values.

## Tasks / Subtasks

- [x] Task 1: Create ATRConfig frozen dataclass with database loading (AC: #6, #9)
  - [x] 1.1 Create `backend/core/indicators/atr_engine.py` with module-level defaults: `DEFAULT_ATR_PERIOD = 14`, `DEFAULT_ATR_AVERAGE_PERIOD = 20`, `DEFAULT_ATR_VOLATILE_MULTIPLIER = 2.0`, `DEFAULT_ATR_ELEVATED_MULTIPLIER = 1.5`, `DEFAULT_ATR_PCT_LOW_THRESHOLD = 0.5`, `DEFAULT_ATR_PCT_HIGH_THRESHOLD = 2.0`
  - [x] 1.2 Add `ATRConfig` frozen dataclass with fields: `period: int`, `average_period: int`, `volatile_multiplier: float`, `elevated_multiplier: float`, `pct_low_threshold: float`, `pct_high_threshold: float`
  - [x] 1.3 Add `defaults()` classmethod returning default config
  - [x] 1.4 Add `from_database(session)` classmethod with `_DB_PARAM_MAP` loading from `system_config` WHERE category = 'atr'
  - [x] 1.5 Create `database/seeds/atr_config.sql` with 6 parameters
  - [x] 1.6 Write unit tests for ATRConfig (defaults, frozen, from_database success/error/partial/empty)

- [x] Task 2: Create ATRResult frozen dataclass (AC: #1, #2, #3, #4, #5, #7)
  - [x] 2.1 Add `ATRResult` frozen dataclass with fields: `symbol: str`, `timeframe: str`, `atr_value: float | None`, `atr_pct: float | None`, `atr_avg: float | None`, `atr_period: int`, `volatility_class: str | None`, `volatility_level: str | None`
  - [x] 2.2 Write unit tests for ATRResult (creation with values, creation with None, frozen)

- [x] Task 3: Implement ATR calculation math (AC: #1, #7)
  - [x] 3.1 Add `ATRCalculator.__init__(config: ATRConfig | None = None)` with cache dict
  - [x] 3.2 Implement `calculate_atr(highs: list[float], lows: list[float], closes: list[float], period: int) -> list[float]` returning per-bar ATR values using Wilder's smoothing
  - [x] 3.3 Handle insufficient data: return empty list when `len(closes) < period + 1`
  - [x] 3.4 Write unit tests for calculate_atr: normal multi-candle, known values, insufficient data, all-equal prices, single candle, exact minimum data, output length verification, value non-negative

- [x] Task 4: Implement ATR%, ATR average, and volatility classification (AC: #2, #3, #4, #5)
  - [x] 4.1 Implement `calculate_atr_pct(atr_value: float, close_price: float) -> float | None` returning ATR as percentage of price (returns None if close_price is 0)
  - [x] 4.2 Implement `calculate_atr_average(atr_values: list[float], average_period: int) -> float | None` returning SMA of last N ATR values (returns None if insufficient data)
  - [x] 4.3 Implement `classify_by_percentage(atr_pct: float) -> str` returning "LOW", "NORMAL", or "HIGH" based on configured thresholds
  - [x] 4.4 Implement `classify_by_level(atr_value: float, atr_avg: float) -> str` returning "NORMAL", "ELEVATED", or "HIGH" based on multiplier thresholds
  - [x] 4.5 Write unit tests: ATR%, ATR average, percentage classification (boundary values, each level), level classification (each level), edge cases (zero price, insufficient avg data)

- [x] Task 5: Implement calculate_for_symbol and calculate_batch (AC: #2, #8)
  - [x] 5.1 Add `calculate_for_symbol(symbol, timeframe, candles) -> ATRResult` with caching
  - [x] 5.2 Add `calculate_batch(candle_groups) -> list[ATRResult]` with per-entry error handling
  - [x] 5.3 Add `clear_cache()` method
  - [x] 5.4 Write tests for calculate_for_symbol (normal, insufficient data, empty candles, with and without ATR average)
  - [x] 5.5 Write tests for cache (hit, clear)
  - [x] 5.6 Write tests for batch (multiple symbols, error resilience, empty input)

- [x] Task 6: Verify all existing tests still pass (AC: all)
  - [x] 6.1 Run full test suite — 1484 passed, 2 skipped, 0 failed (1430 baseline + 54 new ATR tests)

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/indicators/atr_engine.py` — follows the same directory as `ema_engine.py`, `rsi_engine.py`, `macd_engine.py`, `adx_engine.py`, `vwap_engine.py`
- **Architecture mapping**: Architecture mentions TA-Lib 0.4.x for ATR. However, ALL existing indicators (RSI, MACD, EMA, ADX, VWAP) are implemented in pure Python. Follow the same pattern: **do NOT import talib**.
- **PRD FR-2.3**: "14-period ATR on Nifty 50 to detect volatile markets" with ATR_avg (20-period SMA) and multiplier-based classification
- **Epics Story 6.3**: ATR% classification: <0.5% LOW, 0.5-2% NORMAL, >2% HIGH
- **Both approaches needed**: Story 6.4 (Market Regime Classification) uses ATR% >2% for VOLATILE override AND ATR > 2.0× avg for volatile detection. Implement BOTH.
- **Caching**: Same cache key pattern as other indicators: `(symbol, timeframe, last_candle_timestamp)` for ATRResult

### ATR Calculation Algorithm

ATR uses Wilder's smoothing, same as ADX's TR smoothing (which is already implemented in `adx_engine.py`):

```
1. True Range (TR) = max(high - low, |high - prev_close|, |low - prev_close|)
   (First candle has no prev_close — skip it, so minimum data = period + 1)

2. Wilder's Smoothed ATR:
   First ATR = mean of first `period` TR values
   Subsequent ATR = (prev_ATR × (period - 1) + current_TR) / period

3. ATR% = (ATR / close_price) × 100

4. ATR_avg = SMA of last `average_period` ATR values
   = sum(atr_values[-average_period:]) / average_period

5. Volatility Classification by ATR%:
   ATR% < pct_low_threshold (0.5%) → "LOW"
   ATR% >= pct_low_threshold AND <= pct_high_threshold (0.5-2%) → "NORMAL"
   ATR% > pct_high_threshold (2%) → "HIGH"

6. Volatility Level by ATR vs Average:
   ATR < elevated_multiplier × ATR_avg → "NORMAL"
   ATR >= elevated_multiplier AND < volatile_multiplier × ATR_avg → "ELEVATED"
   ATR >= volatile_multiplier × ATR_avg → "HIGH"
```

**Minimum data for ATR**: `period + 1` candles (need prev_close for TR).
**Minimum data for ATR_avg**: `period + average_period` candles (need `average_period` ATR values).
**Output range**: ATR is always >= 0. ATR% is always >= 0.

### PRD vs Epics Discrepancy

- **Epics AC**: ATR% classification (ATR as % of price): <0.5% LOW, 0.5-2% NORMAL, >2% HIGH
- **PRD FR-2.3**: ATR relative to its own average (multiplier-based): NORMAL (<1.5×), ELEVATED (1.5-2.0×), HIGH (>2.0×)
- **Resolution**: Implement BOTH. They measure different things:
  - `volatility_class` (str): ATR%-based classification ("LOW"/"NORMAL"/"HIGH") — used by Story 6.4 for regime override (ATR% >2% = VOLATILE)
  - `volatility_level` (str): ATR-vs-average classification ("NORMAL"/"ELEVATED"/"HIGH") — used by PRD FR-2.4 for detecting abnormal volatility spikes
- Story 6.4 will consume both from ATRResult

### Key Differences from ADX

1. **ATR is simpler than ADX** — ATR only needs TR → Wilder's smoothed average. No +DI/-DI/DX computation.
2. **ATR has TWO classification outputs** — `volatility_class` (ATR%-based) and `volatility_level` (average-based)
3. **ATR needs a secondary moving average** — ATR_avg (SMA of ATR values) for relative comparison
4. **ATR% needs close price** — For percentage calculation: `(ATR / close) × 100`
5. **TR calculation is shared with ADX** — ADX already computes TR internally (Step 1 in `calculate_adx`). ATR reuses the same formula but as a standalone output.

### Relationship to ADX TR Calculation

ADX (`adx_engine.py`) already calculates True Range internally as part of `calculate_adx()`. **Do NOT import or depend on ADX engine.** ATR engine is independent — implement TR calculation directly in `calculate_atr()`. This follows the existing pattern where each indicator is self-contained.

### Existing Indicator Engine Pattern to Follow EXACTLY

Every indicator in `backend/core/indicators/` follows this exact pattern:

```python
# Module-level defaults
DEFAULT_ATR_PERIOD = 14

_DB_PARAM_MAP: dict[str, str] = {
    "atr_period": "period",
    # ...
}

@dataclass(frozen=True)
class ATRConfig:
    period: int = DEFAULT_ATR_PERIOD
    # ... fields ...

    @classmethod
    def defaults(cls) -> "ATRConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ATRConfig":
        from sqlalchemy import text
        try:
            result = session.execute(
                text("SELECT parameter_name, parameter_value, data_type "
                     "FROM system_config WHERE category = 'atr'")
            ).fetchall()
        except Exception:
            logger.warning("Failed to load ATR config from DB, using defaults")
            return cls.defaults()
        if not result:
            return cls.defaults()
        # Parse rows, map to fields via _DB_PARAM_MAP
        return cls(...)

@dataclass(frozen=True)
class ATRResult:
    symbol: str
    timeframe: str
    atr_value: float | None       # Latest ATR value (None if insufficient data)
    atr_pct: float | None         # ATR as % of close (None if insufficient data)
    atr_avg: float | None         # SMA of ATR values (None if insufficient average data)
    atr_period: int
    volatility_class: str | None  # "LOW"/"NORMAL"/"HIGH" from ATR% thresholds
    volatility_level: str | None  # "NORMAL"/"ELEVATED"/"HIGH" from ATR vs average

class ATRCalculator:
    def __init__(self, config: ATRConfig | None = None):
        self.config = config if config is not None else ATRConfig.defaults()
        self._cache: dict[tuple[str, str, datetime], ATRResult] = {}

    def calculate_atr(self, highs, lows, closes, period) -> list[float]:
        """Core ATR calculation returning per-bar ATR values."""
        ...

    def calculate_atr_pct(self, atr_value, close_price) -> float | None:
        ...

    def calculate_atr_average(self, atr_values, average_period) -> float | None:
        ...

    def classify_by_percentage(self, atr_pct) -> str:
        ...

    def classify_by_level(self, atr_value, atr_avg) -> str:
        ...

    def calculate_for_symbol(self, symbol, timeframe, candles) -> ATRResult:
        """Calculate with caching."""
        ...

    def calculate_batch(self, candle_groups) -> list[ATRResult]:
        """Batch with per-entry error handling."""
        ...

    def clear_cache(self):
        self._cache.clear()
```

**CRITICAL**: The `_DB_PARAM_MAP` in existing engines is a **module-level** dict, NOT a ClassVar. Follow the exact same pattern.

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

- Extract high: `float(c.high)`
- Extract low: `float(c.low)`
- Extract close: `float(c.close)`
- Volume is NOT needed for ATR (unlike VWAP)

### What NOT To Do

- Do NOT use TA-Lib — all existing indicators use pure Python math
- Do NOT create a new directory — place in existing `backend/core/indicators/`
- Do NOT create a database model/ORM for ATR results — results are in-memory cached dataclasses, not persisted (consistent with RSI/MACD/EMA/ADX/VWAP pattern)
- Do NOT implement regime classification logic — that's Story 6.4 (`core/market_regime.py`)
- Do NOT import from `adx_engine.py` — ATR engine is self-contained
- Do NOT modify `confidence_engine.py` — ATR integration into scoring is a later story
- Do NOT import or depend on any external indicator libraries
- Do NOT use `from __future__ import annotations` — existing indicator engines don't use it
- Do NOT create API endpoints — this is a calculation engine only
- Do NOT modify any existing files (except potentially `__init__.py` imports)

### Project Structure Notes

New files:
```
backend/core/indicators/atr_engine.py   # ATRConfig, ATRResult, ATRCalculator
database/seeds/atr_config.sql           # system_config seeds for ATR parameters
tests/test_atr_engine.py                # All ATR tests
```

No existing files need modification.

### Previous Story Intelligence

From Story 6.2 (VWAP Consistency Analysis for Range Detection):
- **Test baseline**: 1430 passed, 2 skipped, 0 failed (41 VWAP tests)
- **Frozen dataclass pattern**: All config and result types use `@dataclass(frozen=True)` with all-default fields
- **Code review findings**: (1) Don't use conditional assertions in tests — use `assert x is not None` then unconditional assertions; (2) Verify actual values, not just `is not None`; (3) Include integration tests for multi-scenario coverage
- **Timestamp handling**: Use `base_ts + timedelta(minutes=i * 5)` for test timestamps — do NOT compute `datetime(2026, 3, 8, 9, 15 + i * 5)` which overflows at i>=10
- **Config loading pattern**: `from sqlalchemy import text` inside the method (lazy import), raw SQL query with category filter, map rows via `_DB_PARAM_MAP`

From Story 6.1 (ADX Calculation for Trend Strength):
- **ADX TR calculation**: ADX `calculate_adx()` lines 114-133 compute TR using the exact same formula ATR needs. Reference for correctness but implement independently.
- **Wilder's smoothing**: First value = mean of first N values, subsequent = `(prev × (N-1) + current) / N`
- **Code review patterns**: (1) Test actual exception paths with invalid data; (2) Test partial data scenarios; (3) `assert len(list) > 0` before accessing elements

### Testing Standards

- Framework: `pytest` + `pytest-asyncio` (async only if needed — config from_database uses sync session)
- Helper functions: `_make_candle()`, `_make_candle_sequence()` for creating test data
- Test class structure follows exact pattern from `test_adx_engine.py` and `test_vwap_engine.py`:
  - `TestATRConfig` — defaults, frozen, from_database (success, error, empty, partial)
  - `TestATRResult` — creation with values, creation with None, frozen
  - `TestCalculateATR` — normal multi-candle, known values, insufficient data, all-equal prices, single candle, exact minimum data, output length, non-negative values
  - `TestATRPercentage` — normal, zero close (None), boundary values
  - `TestATRAverage` — normal, insufficient data, exact window
  - `TestVolatilityClassification` — each class (LOW/NORMAL/HIGH), boundary values for both `classify_by_percentage` and `classify_by_level`
  - `TestATRCalculateForSymbol` — normal result, insufficient data, empty candles, with/without ATR average
  - `TestATRCache` — cache hit, clear cache
  - `TestATRBatch` — multiple symbols, error resilience, empty input
- CandleData fields: open, high, low, close (Decimal), volume (int), symbol, timeframe, timestamp
- Test timestamps: `datetime(2026, 3, 8, hour, minute)` with 5-minute increments using `base_ts + timedelta(minutes=i * 5)`
- **IMPORTANT**: Use unconditional assertions — never `if x is not None: assert y`. Always `assert x is not None` then `assert y`.
- Must not break existing 1430 tests

### Git Intelligence

Recent commits follow pattern: `feat: Story X.Y - Title`
- Files consistently placed in established directories
- Tests always included in same commit as implementation
- New indicator engines: `backend/core/indicators/<name>_engine.py` + `tests/test_<name>_engine.py` + `database/seeds/<name>_config.sql`

### References

- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.3] — ATR Volatility Classification: 14-period ATR, 20-period ATR avg, multiplier-based levels (NORMAL/ELEVATED/HIGH)
- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.3 Input Fields] — Config params: ATR_PERIOD (14), ATR_AVERAGE_PERIOD (20), ATR_VOLATILE_MULTIPLIER (2.0), ATR_ELEVATED_MULTIPLIER (1.5)
- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.3 Error Handling] — ATR calculation error: use previous ATR; insufficient avg data: wait for 20 values; extreme ATR >10%: log anomaly
- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.4] — Regime classification: VOLATILE (ATR > 2.0× avg overrides), combined with ADX and VWAP
- [Source: _bmad-output/planning-artifacts/epics.md#Epic 6, Story 6.3] — ATR% classification: <0.5% LOW, 0.5-2% NORMAL, >2% HIGH
- [Source: _bmad-output/planning-artifacts/epics.md#Epic 6, Story 6.4] — Market Regime Classification will consume ATR volatility_class and volatility_level as inputs
- [Source: _bmad-output/planning-artifacts/epics.md#Epic 7, Story 7.3] — ATR% Volatility Filter for watchlist (future, NOT in scope)
- [Source: _bmad-output/planning-artifacts/architecture.md#Directory Structure] — `core/indicators/` for indicator engines
- [Source: _bmad-output/planning-artifacts/architecture.md#Technology Stack] — TA-Lib 0.4.x mentioned but NOT used by existing indicators
- [Source: backend/core/indicators/adx_engine.py] — ADX engine with TR calculation (lines 114-133) and Wilder's smoothing pattern
- [Source: backend/core/indicators/vwap_engine.py] — Most recent indicator engine pattern (VWAP from Story 6.2)
- [Source: backend/core/pattern_detector.py] — CandleData frozen dataclass
- [Source: _bmad-output/implementation-artifacts/6-2-vwap-consistency-analysis-for-range-detection.md] — Previous story learnings, code review findings
- [Source: _bmad-output/implementation-artifacts/6-1-adx-calculation-for-trend-strength.md] — ADX story learnings, TR formula reference

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- No issues encountered during implementation.

### Completion Notes List

- All 6 tasks (24 subtasks) completed via TDD Red-Green-Refactor
- 54 new tests added across 10 test classes
- Pure Python Wilder's smoothing ATR — no TA-Lib dependency
- Follows exact pattern from ADX/VWAP/RSI/MACD engines (frozen dataclasses, cache, batch, config from DB)
- ATR uses TR = max(H-L, |H-prevC|, |L-prevC|), Wilder's smoothing: first = mean(N TR values), subsequent = (prev × (N-1) + current) / N
- Dual volatility classification: ATR%-based (LOW/NORMAL/HIGH) and ATR-vs-average (NORMAL/ELEVATED/HIGH)
- ATR% = (ATR / close) × 100; ATR_avg = SMA of last N ATR values
- Edge cases handled: zero close price (None), insufficient data (None), all-equal prices (ATR=0), mismatched lengths, period zero
- 6 configurable parameters in system_config table with category 'atr'
- Full regression: 1484 passed, 2 skipped, 0 failed (1430 baseline + 54 new ATR tests)

### Code Review Findings & Fixes

| ID | Severity | Category | Finding | Fix Applied |
|----|----------|----------|---------|-------------|
| F1 | MEDIUM | Bug | `classify_by_level` returns "HIGH" when both `atr_value` and `atr_avg` are 0.0 — zero volatility misclassified because `0 >= 2.0 × 0` is True | Added `if atr_avg == 0.0: return "NORMAL"` guard at top of method |
| F2 | MEDIUM | Test Quality | `test_normal_result` doesn't verify `atr_avg` and `volatility_level` despite having sufficient data (40 candles) | Added assertions for `atr_avg > 0` and `volatility_level in (NORMAL, ELEVATED, HIGH)` |
| F3 | MEDIUM | Test Coverage | No integration test verifying specific volatility classification end-to-end through `calculate_for_symbol` | Added `test_high_volatility_classification_end_to_end` and `test_zero_volatility_classification_end_to_end` + `test_level_zero_avg_returns_normal` |

- Post-fix regression: 1487 passed, 2 skipped, 0 failed (57 ATR tests)

### Change Log

- Created `backend/core/indicators/atr_engine.py` — ATRConfig, ATRResult, ATRCalculator
- Created `database/seeds/atr_config.sql` — 6 system_config parameters (period, average_period, volatile_multiplier, elevated_multiplier, pct_low_threshold, pct_high_threshold)
- Created `tests/test_atr_engine.py` — 54 tests covering config, result, ATR math, ATR%, ATR average, volatility classification, caching, batch
- Modified `backend/core/indicators/atr_engine.py` — Code review fix: zero-avg guard in `classify_by_level` (F1)
- Modified `tests/test_atr_engine.py` — Code review fixes: atr_avg/volatility_level assertions (F2), integration tests + zero-avg test (F3) — 57 tests total

### File List

- `backend/core/indicators/atr_engine.py` (new)
- `database/seeds/atr_config.sql` (new)
- `tests/test_atr_engine.py` (new)
