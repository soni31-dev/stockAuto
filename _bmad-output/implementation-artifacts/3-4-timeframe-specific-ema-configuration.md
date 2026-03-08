# Story 3.4: Timeframe-Specific EMA Configuration

Status: done

## Story

As a trading algorithm,
I want different EMA periods for each timeframe (5M=20/50, 15M=13/26, 1H=9/21),
so that EMAs align with typical technical analysis for that timeframe.

## Acceptance Criteria

1. **Given** a timeframe scanning loop is calculating indicators for 5M candles, **when** it computes EMAs, **then** it uses 20-period (fast) and 50-period (slow) EMAs.
2. **Given** a timeframe scanning loop is calculating indicators for 15M candles, **when** it computes EMAs, **then** it uses 13-period (fast) and 26-period (slow) EMAs.
3. **Given** a timeframe scanning loop is calculating indicators for 1H candles, **when** it computes EMAs, **then** it uses 9-period (fast) and 21-period (slow) EMAs.
4. **Given** a list of candle close prices is provided, **when** the EMA calculator computes values, **then** it returns the correct fast and slow EMA values using the standard EMA formula (SMA seed + exponential smoothing).
5. **Given** the EMA periods are stored in the database, **when** the system loads configuration, **then** it reads from `system_config` with fallback to code defaults on DB error.
6. **Given** EMA values are computed for a symbol/timeframe, **when** the same symbol/timeframe/timestamp is requested again, **then** cached values are returned without recalculation.

## Tasks / Subtasks

- [x] Task 1: Create `EMAConfig` frozen dataclass (AC: #1, #2, #3, #5)
  - [x] 1.1: Define frozen dataclass with field: `periods` mapping timeframe → (fast_period, slow_period) as `tuple[tuple[str, tuple[int, int]], ...]`, default `(("5m", (20, 50)), ("15m", (13, 26)), ("1h", (9, 21)))`
  - [x] 1.2: Add `defaults()` and `from_database(session)` classmethods (follow established pattern)
  - [x] 1.3: Add `get_periods(timeframe: str) -> tuple[int, int]` method returning (fast, slow) periods; returns `(0, 0)` for unknown timeframes
  - [x] 1.4: Write TDD tests for defaults, from_database with mock, DB error fallback, empty DB result, partial DB result, frozen immutability, get_periods known/unknown, custom config
- [x] Task 2: Create `EMAResult` frozen dataclass (AC: #4)
  - [x] 2.1: Define frozen dataclass with fields: `symbol` (str), `timeframe` (str), `fast_ema` (float | None), `slow_ema` (float | None), `fast_period` (int), `slow_period` (int), `price_above_fast` (bool), `price_above_slow` (bool)
  - [x] 2.2: Write TDD tests for creation with values, creation with None (insufficient data), immutability
- [x] Task 3: Implement `EMACalculator` class (AC: #1, #2, #3, #4, #6)
  - [x] 3.1: Create `EMACalculator.__init__(self, config: EMAConfig | None = None)` with `_cache: dict[tuple[str, str, datetime], EMAResult]` for caching
  - [x] 3.2: Implement `calculate_ema(self, closes: list[float], period: int) -> list[float]` — pure Python EMA calculation: SMA for first `period` values as seed, then standard exponential smoothing with multiplier `2 / (period + 1)`. Returns empty list if `len(closes) < period`.
  - [x] 3.3: Implement `calculate_for_symbol(self, symbol: str, timeframe: str, candles: list[CandleData]) -> EMAResult` — extracts close prices from candles, calculates fast/slow EMAs using config periods, determines price position relative to EMAs, caches result by `(symbol, timeframe, last_candle.timestamp)`, returns cached result if already computed.
  - [x] 3.4: Implement `calculate_batch(self, candle_groups: dict[str, dict[str, list[CandleData]]]) -> list[EMAResult]` — batch calculation for timeframe → symbol → candles mapping. Per-symbol error handling (try/except with logger.warning).
  - [x] 3.5: Implement `clear_cache(self) -> None` to clear internal EMA cache.
  - [x] 3.6: Write TDD tests: EMA calculation with known values (hand-calculated), EMA with insufficient data returns None, all 3 TF period mappings, cache hit returns same result without recalculation, cache miss recalculates, clear_cache works, batch calculation with mixed results, batch per-symbol error resilience, price_above_fast/slow booleans
- [x] Task 4: Create EMA config seed data (AC: #5)
  - [x] 4.1: Create seed file at `database/seeds/ema_config.sql` with 6 parameters (fast/slow for each TF)
- [x] Task 5: Run all tests and verify zero regressions (AC: #1-#6)
  - [x] 5.1: Run full test suite — all 548+ existing tests must pass (580 passed, 0 failed, 2 skipped)
  - [x] 5.2: Verify new tests pass (target: 25+ new tests) — 32 new tests passing

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/indicators/ema_engine.py` — matches architecture doc (`backend/core/indicators/`). Must create `backend/core/indicators/__init__.py` (empty).
- **Follow established frozen dataclass pattern** from Stories 3.1-3.3:
  - `EMAConfig` with `defaults()` + `from_database(session)` + `_DB_PARAM_MAP`
  - `EMAResult` frozen dataclass for computed values
  - `EMACalculator` class with optional config
- **Pure Python EMA calculation** — do NOT use TA-Lib (not in requirements.txt) or pandas.ewm. Implement standard EMA formula directly:
  ```python
  def calculate_ema(self, closes: list[float], period: int) -> list[float]:
      if len(closes) < period:
          return []
      multiplier = 2 / (period + 1)
      ema_values = [sum(closes[:period]) / period]  # SMA seed
      for price in closes[period:]:
          ema_values.append((price - ema_values[-1]) * multiplier + ema_values[-1])
      return ema_values
  ```
- **Import `CandleData` from `backend.core.pattern_detector`** — use `float(candle.close)` to convert Decimal to float for EMA math.
- **Do NOT modify `CandleData`** — keep it OHLCV only. EMA values live in `EMAResult`.
- **Simple internal cache** — `dict[tuple[str, str, datetime], EMAResult]` keyed by `(symbol, timeframe, last_candle_timestamp)`. This satisfies AC #6 ("cached values are returned without recalculation"). The full `IndicatorCache` from architecture is future scope.
- **`price_above_fast` / `price_above_slow` booleans** — compare latest close price against latest EMA values. These feed directly into Story 3.5's EMA alignment scoring (price above both = 20pts, mixed = 10pts, below both = 0pts).

### EMA Configuration

| Timeframe | Fast EMA | Slow EMA |
|-----------|----------|----------|
| 5M        | 20       | 50       |
| 15M       | 13       | 26       |
| 1H        | 9        | 21       |

### Module-Level Constants

```python
DEFAULT_EMA_PERIODS = (("5m", (20, 50)), ("15m", (13, 26)), ("1h", (9, 21)))
```

### `_DB_PARAM_MAP` Pattern

```python
_DB_PARAM_MAP: dict[str, tuple[str, str]] = {
    "ema_5m_fast": ("5m", "fast"),
    "ema_5m_slow": ("5m", "slow"),
    "ema_15m_fast": ("15m", "fast"),
    "ema_15m_slow": ("15m", "slow"),
    "ema_1h_fast": ("1h", "fast"),
    "ema_1h_slow": ("1h", "slow"),
}
```

Note: Since periods is a compound field (tuple of tuples of tuples), `from_database` should reconstruct it from 6 individual DB parameters. Group by timeframe, pair fast/slow, sort by timeframe name.

### `from_database` Reconstruction Algorithm

```
1. Start with default period_map = dict version of DEFAULT_EMA_PERIODS
2. For each DB row matching _DB_PARAM_MAP:
   - Extract timeframe and fast/slow designation
   - Update the corresponding value in period_map
3. Convert period_map back to sorted tuple of tuples
4. Return cls(periods=reconstructed_tuple)
```

### EMA Calculation Formula (Standard)

```
EMA Formula:
  multiplier = 2 / (period + 1)
  EMA[0] = SMA(closes[0:period])  # Simple Moving Average as seed
  EMA[i] = (close[i] - EMA[i-1]) * multiplier + EMA[i-1]

Example: 5-period EMA of [10, 11, 12, 13, 14, 15, 16]
  SMA seed = (10+11+12+13+14) / 5 = 12.0
  multiplier = 2/6 = 0.3333
  EMA[0] = 12.0
  EMA[1] = (15 - 12.0) * 0.3333 + 12.0 = 13.0
  EMA[2] = (16 - 13.0) * 0.3333 + 13.0 = 14.0
```

Use this example for test verification with hand-calculated expected values.

### Data Flow

```
candle_groups (from TimeframeScanner output):
{
    "5m": {"RELIANCE": [CandleData, ...], "TCS": [CandleData, ...]},
    "15m": {"RELIANCE": [CandleData, ...], "TCS": [CandleData, ...]},
}
    ↓ calculate_batch()
    ↓ For each timeframe, get EMA periods from config
    ↓ For each symbol, extract close prices, calculate fast/slow EMA
    ↓
[
    EMAResult(symbol="RELIANCE", timeframe="5m", fast_ema=123.45, slow_ema=120.30, ...),
    EMAResult(symbol="TCS", timeframe="5m", fast_ema=3450.2, slow_ema=3420.1, ...),
    ...
]
    ↓ (Story 3.5 will use these for confidence scoring)
```

### Seed Data

Create `database/seeds/ema_config.sql`:
```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('ema_5m_fast', '20', 'int', 'ema', 5, 100, '20', 'Fast EMA period for 5M timeframe', TRUE),
    ('ema_5m_slow', '50', 'int', 'ema', 10, 200, '50', 'Slow EMA period for 5M timeframe', TRUE),
    ('ema_15m_fast', '13', 'int', 'ema', 5, 100, '13', 'Fast EMA period for 15M timeframe', TRUE),
    ('ema_15m_slow', '26', 'int', 'ema', 10, 200, '26', 'Slow EMA period for 15M timeframe', TRUE),
    ('ema_1h_fast', '9', 'int', 'ema', 5, 100, '9', 'Fast EMA period for 1H timeframe', TRUE),
    ('ema_1h_slow', '21', 'int', 'ema', 10, 200, '21', 'Slow EMA period for 1H timeframe', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Testing Standards

- **Separate test file**: `tests/test_ema_engine.py`
- **TDD approach**: Write tests first (RED), implement (GREEN), refactor
- **Test categories**:
  - EMAConfig: defaults, from_database, DB error fallback, empty DB, partial DB (some params missing), frozen immutability, get_periods known/unknown, custom config
  - EMAResult: creation with values, creation with None, immutability
  - **EMA calculation (core math tests)**:
    - Hand-calculated 5-period EMA of known values — verify exact output
    - Insufficient data (fewer closes than period) returns empty list
    - Single-period EMA (period=1) returns closes unchanged
    - Large dataset produces correct length output
  - **calculate_for_symbol**:
    - 5M candles with enough data → correct EMAResult with fast/slow values
    - Candles with insufficient data for slow EMA → slow_ema=None, fast_ema has value
    - Candles with insufficient data for both → both None
    - price_above_fast and price_above_slow correctly set
  - **Caching**:
    - First call computes and caches
    - Second call with same (symbol, tf, timestamp) returns cached result
    - Different timestamp recalculates
    - clear_cache empties cache
  - **Batch**:
    - Multiple timeframes and symbols → correct results
    - Error in one symbol doesn't crash others
    - Empty input returns empty list
- **Use real `CandleData` from `pattern_detector`** — construct with Decimal close prices
- **pytest.raises for immutability** — not manual try/except
- **All 548 existing tests must pass** after implementation

### What NOT To Do

- Do NOT install TA-Lib or add it to requirements.txt (not currently installed, pure Python EMA is sufficient)
- Do NOT use `pandas.ewm()` for EMA calculation — keep it dependency-free pure Python
- Do NOT modify `CandleData` in `pattern_detector.py` — EMA values live in `EMAResult`
- Do NOT modify existing files in `backend/core/execution/` — those are complete
- Do NOT implement confidence scoring (Story 3.5 scope)
- Do NOT implement RSI, MACD, or other indicators (Stories 3.6+ scope)
- Do NOT build the full `IndicatorCache` from architecture — simple dict cache is sufficient
- Do NOT create the full `confidence_engine.py` — that's Story 3.5+
- Do NOT implement EMA gradient scoring (Epic 9 scope — `indicators/ema_engine.py` will be enhanced later)

### Project Structure Notes

- `backend/core/indicators/__init__.py` — New file (empty, creates package)
- `backend/core/indicators/ema_engine.py` — New file (config + calculator + result dataclasses)
- `database/seeds/ema_config.sql` — New file (6 config parameters)
- `tests/test_ema_engine.py` — New file (all tests)
- No modifications to existing files required

### Previous Story Intelligence (Stories 3.1-3.3)

Key learnings to apply:
- **Frozen dataclass config pattern proven** across 3 stories — `defaults()` + `from_database(session)` with `_DB_PARAM_MAP`
- **from_database must handle errors** — try/except with logger.warning, return defaults on failure
- **Module-level constants must match seed values** — prevents drift between code and DB
- **Per-item error handling** — wrap per-symbol operations in try/except
- **Unused imports cause code review issues** — only import what you actually use
- **get_X() methods return zero/default for unknown** — `get_priority()` returns 0, `get_window_minutes()` returns 0
- **Category naming is singular** — `exit_window`, `timeframe_priority`, `scanner`, `ema`
- **Test helpers at module level** — `_make_*` functions for reusable test data
- **All existing tests must pass** (current count: 548)

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Epic 3, Story 3.4]
- [Source: _bmad-output/planning-artifacts/architecture.md - EMA Engine, Indicator Cache, Technical Stack]
- [Source: _bmad-output/implementation-artifacts/3-3-timeframe-specific-exit-windows.md - Dev learnings]
- [Source: backend/core/execution/exit_window.py - Latest frozen dataclass pattern]
- [Source: backend/core/pattern_detector.py - CandleData definition]

## Change Log

- 2026-03-08: Initial TDD implementation of timeframe-specific EMA configuration and calculation (32 tests)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- No issues encountered during implementation

### Completion Notes List

- EMAConfig frozen dataclass with periods as tuple[tuple[str, tuple[int, int]], ...] + defaults() + from_database(session) classmethods
- from_database handles DB errors gracefully with fallback to defaults, uses _DB_PARAM_MAP with (timeframe, designation) tuples for compound field reconstruction
- from_database groups 6 individual DB params by timeframe, pairs fast/slow, reconstructs sorted tuple
- get_periods() method returns (fast, slow) tuple for known timeframes, (0, 0) for unknown
- EMAResult frozen dataclass with symbol, timeframe, fast_ema, slow_ema (both nullable), fast_period, slow_period, price_above_fast, price_above_slow
- EMACalculator with pure Python EMA calculation — SMA seed + exponential smoothing, no TA-Lib dependency
- calculate_ema returns empty list for insufficient data (len(closes) < period)
- calculate_for_symbol extracts Decimal closes to float, calculates both EMAs, determines price position booleans
- Internal cache keyed by (symbol, timeframe, last_candle_timestamp) — returns same object on cache hit
- calculate_batch iterates timeframe → symbol with per-symbol error handling (try/except + logger.warning)
- clear_cache empties internal cache dict
- 6 seed parameters in system_config with ON CONFLICT DO NOTHING (ema_5m_fast/slow, ema_15m_fast/slow, ema_1h_fast/slow)
- 32 new tests covering all 6 ACs: config defaults/DB/error/partial, result creation/immutability, EMA math with hand-calculated values, all 3 TF period mappings, cache hit/miss/clear, batch with errors, price_above booleans
- Full suite: 580 passed, 0 failed, 2 skipped — zero regressions

### File List

- backend/core/indicators/__init__.py (new)
- backend/core/indicators/ema_engine.py (new)
- database/seeds/ema_config.sql (new)
- tests/test_ema_engine.py (new)
