# Story 6.1: ADX Calculation for Trend Strength

Status: done

## Story

As a trading algorithm,
I want ADX (Average Directional Index) calculated for each symbol,
so that I can measure trend strength for market regime classification.

## Acceptance Criteria

1. **Given** sufficient candle history (minimum 14 periods) exists for a symbol, **when** the indicator engine calculates ADX, **then** it computes +DI, -DI, and ADX using 14-period default.

2. **Given** the ADX calculator receives candle data, **when** ADX values are computed, **then** they are cached and updated on each candle close using the standard (symbol, timeframe, timestamp) cache key pattern.

3. **Given** computed ADX values, **when** the value is interpreted, **then** ADX >25 indicates strong trend and ADX <20 indicates weak trend/range.

4. **Given** ADX configuration parameters, **then** `ADX_PERIOD` (default 14), `ADX_TRENDING_THRESHOLD` (default 25.0), and `ADX_RANGING_THRESHOLD` (default 20.0) are stored in `system_config` table with category `'adx'`.

5. **Given** insufficient candle data (fewer than `period + 1` candles), **when** ADX calculation is attempted, **then** the result returns `None` for all computed values (adx_value, plus_di, minus_di) without error.

6. **Given** the ADX calculator, **when** `calculate_batch()` is called with multiple symbol/timeframe groups, **then** all groups are processed with per-entry error handling (one symbol failure doesn't crash the batch).

7. **Given** the ADX configuration, **when** `ADXConfig.from_database(session)` is called, **then** parameters are loaded from `system_config` table with fallback to defaults on error or missing values.

## Tasks / Subtasks

- [x] Task 1: Create ADXConfig frozen dataclass with database loading (AC: #4, #7)
  - [x] 1.1 Create `backend/core/indicators/adx_engine.py` with module-level defaults: `DEFAULT_ADX_PERIOD = 14`, `DEFAULT_ADX_TRENDING_THRESHOLD = 25.0`, `DEFAULT_ADX_RANGING_THRESHOLD = 20.0`
  - [x] 1.2 Add `ADXConfig` frozen dataclass with fields: `period: int`, `trending_threshold: float`, `ranging_threshold: float`
  - [x] 1.3 Add `defaults()` classmethod returning default config
  - [x] 1.4 Add `from_database(session)` classmethod with `_DB_PARAM_MAP` loading from `system_config` WHERE category = 'adx'
  - [x] 1.5 Create `database/seeds/adx_config.sql` with 3 parameters: `adx_period`, `adx_trending_threshold`, `adx_ranging_threshold`
  - [x] 1.6 Write unit tests for ADXConfig (defaults, frozen, from_database success/error/partial/empty)

- [x] Task 2: Create ADXResult frozen dataclass (AC: #1, #3, #5)
  - [x] 2.1 Add `ADXResult` frozen dataclass with fields: `symbol: str`, `timeframe: str`, `adx_value: float | None`, `plus_di: float | None`, `minus_di: float | None`, `adx_period: int`, `is_trending: bool | None`, `is_ranging: bool | None`
  - [x] 2.2 Write unit tests for ADXResult (creation with values, creation with None, frozen)

- [x] Task 3: Implement ADX calculation math (AC: #1, #5)
  - [x] 3.1 Add `ADXCalculator.__init__(config: ADXConfig | None = None)` with cache dict
  - [x] 3.2 Implement `calculate_adx(highs: list[float], lows: list[float], closes: list[float], period: int) -> tuple[list[float], list[float], list[float]]` returning (+DI, -DI, ADX) lists using Wilder's smoothing
  - [x] 3.3 Handle insufficient data: return empty lists when `len(closes) < period + 1`
  - [x] 3.4 Write unit tests for calculate_adx: trending data, ranging data, insufficient data, all-equal prices, single candle, exact minimum data, output length verification, value range (0-100)

- [x] Task 4: Implement calculate_for_symbol and calculate_batch (AC: #2, #6)
  - [x] 4.1 Add `calculate_for_symbol(symbol, timeframe, candles) -> ADXResult` with caching
  - [x] 4.2 Add `calculate_batch(candle_groups) -> list[ADXResult]` with per-entry error handling
  - [x] 4.3 Add `clear_cache()` method
  - [x] 4.4 Write tests for calculate_for_symbol (normal, insufficient data, empty candles)
  - [x] 4.5 Write tests for cache (hit, clear)
  - [x] 4.6 Write tests for batch (multiple symbols, error resilience, empty input)

- [x] Task 5: Verify all existing tests still pass (AC: all)
  - [x] 5.1 Run full test suite — 1387 passed, 2 skipped, 0 failed (29 new tests added)

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/indicators/adx_engine.py` — follows the same directory as `ema_engine.py`, `rsi_engine.py`, `macd_engine.py`
- **Architecture mapping**: Phase 4 → `core/market_regime.py` (later story 6.4), but the ADX indicator calculation itself belongs in `indicators/` following established pattern
- **TA-Lib**: Architecture mentions TA-Lib 0.4.x for technical analysis. However, existing indicators (RSI, MACD, EMA) are all **manually implemented** using pure Python math — they do NOT use TA-Lib. Follow the same pattern: **implement ADX calculation in pure Python, do NOT import talib**.
- **PRD FR-2.1**: "14-period ADX on Nifty 50 15-minute candles to distinguish trending (ADX > 25) vs ranging (ADX < 20)"
- **PRD config params**: `ADX_PERIOD` (default 14), `ADX_TRENDING_THRESHOLD` (default 25.0), `ADX_RANGING_THRESHOLD` (default 20.0)
- **Caching**: Architecture says "ADX cached per candle close to avoid recalculation" — use same cache key pattern as RSI/MACD: `(symbol, timeframe, last_candle_timestamp)`

### ADX Calculation Algorithm (Wilder's Smoothing)

The ADX calculation requires high, low, and close prices (unlike RSI which only uses closes):

```
1. True Range (TR) = max(high - low, |high - prev_close|, |low - prev_close|)

2. Directional Movement:
   +DM = high - prev_high  (if > 0 AND > prev_low - low, else 0)
   -DM = prev_low - low    (if > 0 AND > high - prev_high, else 0)

3. Smoothed averages (Wilder's smoothing, period N):
   First value = sum of first N values
   Subsequent = prev_smoothed - (prev_smoothed / N) + current_value

4. Directional Indicators:
   +DI = 100 * smoothed_+DM / smoothed_TR
   -DI = 100 * smoothed_-DM / smoothed_TR

5. DX = 100 * |+DI - -DI| / (+DI + -DI)

6. ADX = Wilder's smoothed average of DX over N periods
   First ADX = mean of first N DX values
   Subsequent ADX = (prev_ADX * (N-1) + current_DX) / N
```

**Minimum data requirement**: `period + 1` candles to compute first TR/DM values, then `2 * period` candles to compute first ADX value. Return None if insufficient.

**Output ranges**: +DI, -DI, ADX all range 0-100.

### Existing Indicator Engine Pattern to Follow EXACTLY

Every indicator in `backend/core/indicators/` follows this exact pattern:

```python
# Module-level defaults
DEFAULT_ADX_PERIOD = 14

@dataclass(frozen=True)
class ADXConfig:
    period: int = DEFAULT_ADX_PERIOD
    # ... fields ...

    _DB_PARAM_MAP: ClassVar[dict[str, str]] = {
        "adx_period": "period",
        # ...
    }

    @classmethod
    def defaults(cls) -> "ADXConfig":
        return cls()

    @classmethod
    def from_database(cls, session) -> "ADXConfig":
        try:
            result = session.execute(select(...).where(category == "adx"))
            rows = result.all()
            if not rows:
                return cls.defaults()
            # Parse rows, map to fields, merge with defaults
            return cls(**kwargs)
        except Exception:
            logger.warning("Failed to load ADX config from database, using defaults")
            return cls.defaults()

@dataclass(frozen=True)
class ADXResult:
    symbol: str
    timeframe: str
    adx_value: float | None  # None if insufficient data
    plus_di: float | None
    minus_di: float | None
    adx_period: int
    is_trending: bool | None  # adx > trending_threshold
    is_ranging: bool | None   # adx < ranging_threshold

class ADXCalculator:
    def __init__(self, config: ADXConfig | None = None):
        self.config = config or ADXConfig.defaults()
        self._cache: dict[tuple[str, str, datetime], ADXResult] = {}

    def calculate_adx(self, highs, lows, closes, period) -> tuple[list, list, list]:
        """Core math returning (+DI list, -DI list, ADX list)."""
        ...

    def calculate_for_symbol(self, symbol, timeframe, candles) -> ADXResult:
        """Calculate with caching."""
        ...

    def calculate_batch(self, candle_groups) -> list[ADXResult]:
        """Batch with per-entry error handling."""
        ...

    def clear_cache(self):
        self._cache.clear()
```

### Key Differences from RSI/MACD

1. **ADX needs highs, lows, AND closes** — RSI only uses closes, MACD only uses closes. ADX extracts all three from CandleData.
2. **ADX has THREE output series** — +DI, -DI, ADX (vs RSI which has one, MACD which has three but different)
3. **ADX uses Wilder's smoothing** — Same as RSI's smoothing method. The RSI engine already implements this in `calculate_rsi()`.
4. **ADX has threshold interpretation** — `is_trending` and `is_ranging` fields derived from ADX value vs thresholds
5. **Minimum data is ~2*period** — ADX needs period+1 for TR/DM, then period more for first ADX. Return None if insufficient.

### Existing Patterns to Reuse

1. **RSIConfig.from_database()** in `backend/core/indicators/rsi_engine.py` — Exact pattern for database config loading with `_DB_PARAM_MAP`
2. **RSICalculator.calculate_rsi()** — Uses Wilder's smoothing (same smoothing method needed for ADX TR/DM/DX)
3. **MACDCalculator._calculate_ema()** — Internal EMA calculation (ADX doesn't use EMA, but the pattern of internal helper methods)
4. **EMAResult** — Multi-field result dataclass with interpretation booleans (`price_above_fast`, `price_above_slow`)
5. **CandleData** in `backend/core/pattern_detector.py` — The frozen dataclass with `open`, `high`, `low`, `close` (Decimal), `volume`, `symbol`, `timeframe`, `timestamp`
6. **Confidence engine integration** — `backend/core/confidence_engine.py` imports from `indicators.rsi_engine`, `indicators.macd_engine` — later stories will import from `indicators.adx_engine`

### EventCalendar Model Fields (NOT relevant to this story)

This story does NOT interact with event_calendar, kill_switch, or risk_manager. It is a pure indicator calculation engine.

### What NOT To Do

- Do NOT use TA-Lib — all existing indicators use pure Python math
- Do NOT create a new directory — place in existing `backend/core/indicators/`
- Do NOT create a database model/ORM for ADX results — results are in-memory cached dataclasses, not persisted (consistent with RSI/MACD/EMA pattern)
- Do NOT implement regime classification logic — that's Story 6.4 (`core/market_regime.py`)
- Do NOT implement VWAP or ATR — those are Stories 6.2 and 6.3
- Do NOT modify `confidence_engine.py` — ADX integration into scoring is a later story
- Do NOT import or depend on any external indicator libraries
- Do NOT use `from __future__ import annotations` — existing indicator engines don't use it
- Do NOT create API endpoints — this is a calculation engine only
- Do NOT modify any existing files (except potentially `__init__.py` imports)

### Project Structure Notes

New files:
```
backend/core/indicators/adx_engine.py   # ADXConfig, ADXResult, ADXCalculator
database/seeds/adx_config.sql           # system_config seeds for ADX parameters
tests/test_adx_engine.py                # All ADX tests
```

No existing files need modification.

### Previous Story Intelligence

From Story 5.4 (US Fed Decision Trading Block):
- **Test baseline**: 1358 passed, 2 skipped, 0 failed
- **Frozen dataclass pattern**: All config and result types use `@dataclass(frozen=True)` with all-default fields for backward compatibility
- **Code review patterns**: Always check for edge cases (insufficient data, None values), format strings carefully, document timezone/assumption dependencies

From Story 3.6 (RSI and MACD Basic Scoring):
- **RSI engine** established the Wilder's smoothing pattern that ADX reuses
- **MACD engine** established the multi-output indicator pattern (line, signal, histogram) similar to ADX (+DI, -DI, ADX)
- **Config loading** from system_config table with category-based queries
- **Seed SQL** pattern with parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable

### Testing Standards

- Framework: `pytest` + `pytest-asyncio` (async only if needed — config from_database uses sync session)
- Helper functions: `_make_candle()`, `_make_candle_sequence()` for creating test data
- Test class structure follows exact pattern from `test_rsi_engine.py`:
  - `TestADXConfig` — defaults, frozen, from_database (success, error, empty, partial)
  - `TestADXResult` — creation with values, creation with None, frozen
  - `TestCalculateADX` — trending data, ranging data, insufficient data, all-equal, edge cases, output length, value range
  - `TestADXCalculateForSymbol` — normal result, insufficient data, empty candles
  - `TestADXCache` — cache hit, clear cache
  - `TestADXBatch` — multiple symbols, error resilience, empty input
- CandleData fields: open, high, low, close (Decimal), volume (int), symbol, timeframe, timestamp
- Test timestamps: `datetime(2026, 3, 8, hour, minute)` with 5-minute increments
- Must not break existing 1358 tests

### Git Intelligence

Recent commits follow pattern: `feat: Story X.Y - Title`
- Files consistently placed in established directories
- Tests always included in same commit as implementation
- New indicator engines: `backend/core/indicators/<name>_engine.py` + `tests/test_<name>_engine.py` + `database/seeds/<name>_config.sql`

### References

- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.1] — ADX Calculation for Trend Strength: 14-period, thresholds 25/20, every 15 minutes
- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.4] — Market Regime Classification: TRENDING (ADX>25), RANGING (ADX<20), VOLATILE (ATR override)
- [Source: _bmad-output/planning-artifacts/epics.md#Epic 6, Story 6.1] — Acceptance criteria, user story
- [Source: _bmad-output/planning-artifacts/architecture.md#Directory Structure] — `core/indicators/` for indicator engines, `core/market_regime.py` for regime
- [Source: _bmad-output/planning-artifacts/architecture.md#Performance Optimization] — ADX cached per candle close
- [Source: _bmad-output/planning-artifacts/architecture.md#Technology Stack] — TA-Lib 0.4.x mentioned but NOT used by existing indicators
- [Source: backend/core/indicators/rsi_engine.py] — RSIConfig/RSIResult/RSICalculator pattern, Wilder's smoothing
- [Source: backend/core/indicators/macd_engine.py] — MACDConfig/MACDResult/MACDCalculator pattern, multi-output indicator
- [Source: backend/core/indicators/ema_engine.py] — EMAConfig/EMAResult/EMACalculator pattern, threshold interpretation
- [Source: database/seeds/rsi_config.sql] — Seed SQL format for system_config table
- [Source: database/schemas/system_config.sql] — system_config table schema
- [Source: tests/test_rsi_engine.py] — Test structure and helper patterns

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Timestamp overflow fix: `_make_candle_sequence` used `datetime(2026, 3, 8, 9, 15 + i * 5)` which fails at i>=10. Fixed with `base_ts + timedelta(minutes=i * 5)`.

### Completion Notes List

- All 5 tasks (12 subtasks) completed via TDD Red-Green-Refactor
- 29 new tests added across 6 test classes
- Pure Python Wilder's smoothing — no TA-Lib dependency
- Follows exact pattern from RSI/MACD engines (frozen dataclasses, cache, batch, config from DB)
- ADX math verified: trending data → ADX > 25, ranging data → ADX < 25
- Edge cases handled: all-equal prices, insufficient data, period zero, empty candles
- Full regression: 1389 passed, 2 skipped, 0 failed (31 ADX tests)

### Code Review Findings & Fixes

| ID | Severity | Finding | Fix |
|----|----------|---------|-----|
| F1 | MEDIUM | `test_all_equal_prices` conditional assertions could silently pass | Replaced `if adx:` guards with `assert len(adx) > 0` + unconditional assertions |
| F2 | MEDIUM | `test_error_resilience` didn't test exception path | Changed to pass invalid data that raises; added separate `test_empty_candles_in_batch` |
| F3 | MEDIUM | No test for partial data (DI available, ADX None) | Added `test_partial_data_di_available_adx_none` for 20-candle scenario |
| F4 | LOW | `from_database` doesn't validate parsed config values | Accepted — consistent with RSI/MACD pattern |
| F5 | LOW | Floating point `== 0` in TR/DI smoothing | Accepted — consistent with RSI pattern, impossible for Indian equities |

Regression after fixes: 1389 passed, 2 skipped, 0 failed

### Change Log

- Created `backend/core/indicators/adx_engine.py` — ADXConfig, ADXResult, ADXCalculator
- Created `database/seeds/adx_config.sql` — 3 system_config parameters (period, trending, ranging)
- Created `tests/test_adx_engine.py` — 31 tests covering config, result, math, caching, batch

### File List

- `backend/core/indicators/adx_engine.py` (new)
- `database/seeds/adx_config.sql` (new)
- `tests/test_adx_engine.py` (new)
