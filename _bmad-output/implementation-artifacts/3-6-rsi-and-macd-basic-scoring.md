# Story 3.6: RSI and MACD Basic Scoring

Status: done

## Story

As a trading algorithm,
I want RSI and MACD to contribute to confidence scoring,
so that momentum indicators validate pattern signals.

## Acceptance Criteria

1. **Given** RSI is calculated for the symbol, **when** the confidence scorer evaluates momentum, **then** RSI in 40-60 range adds +10 points (neutral momentum).
2. **Given** RSI is calculated for the symbol, **when** RSI >70 (overbought) or <30 (oversold), **then** it adds 0 points.
3. **Given** MACD is calculated for the symbol, **when** the MACD histogram is increasing, **then** it adds +10 points.
4. **Given** MACD is calculated for the symbol, **when** the MACD histogram is decreasing, **then** it adds 0 points.
5. **Given** both RSI and MACD are scored, **when** summed, **then** RSI + MACD can contribute max 20 points to base confidence.
6. **Given** RSI/MACD parameters are stored in the database, **when** the system loads configuration, **then** it reads from `system_config` with fallback to code defaults on DB error.

## Tasks / Subtasks

- [x] Task 1: Create `RSICalculator` with config and result (AC: #1, #2, #6)
  - [x] 1.1: Define `RSIConfig` frozen dataclass with `period: int = 14` + `defaults()` + `from_database(session)`
  - [x] 1.2: Define `RSIResult` frozen dataclass with `symbol`, `timeframe`, `rsi_value: float | None`, `rsi_period: int`
  - [x] 1.3: Implement `RSICalculator.calculate_rsi(closes: list[float], period: int) -> list[float]` — Wilder's smoothing RSI formula. Returns empty list if `len(closes) < period + 1`.
  - [x] 1.4: Implement `RSICalculator.calculate_for_symbol(symbol, timeframe, candles) -> RSIResult` with internal caching by `(symbol, timeframe, last_timestamp)`
  - [x] 1.5: Implement `RSICalculator.calculate_batch(candle_groups) -> list[RSIResult]` with per-symbol error handling
  - [x] 1.6: Implement `RSICalculator.clear_cache()`
  - [x] 1.7: Write TDD tests: RSI calculation with hand-calculated values, RSI 50 for equal gains/losses, RSI 100 for all gains, RSI 0 for all losses, insufficient data, config defaults/from_database/error, result immutability, cache hit/miss/clear, batch with errors
- [x] Task 2: Create `MACDCalculator` with config and result (AC: #3, #4, #6)
  - [x] 2.1: Define `MACDConfig` frozen dataclass with `fast_period: int = 12`, `slow_period: int = 26`, `signal_period: int = 9` + `defaults()` + `from_database(session)`
  - [x] 2.2: Define `MACDResult` frozen dataclass with `symbol`, `timeframe`, `macd_line: float | None`, `signal_line: float | None`, `histogram: float | None`, `histogram_increasing: bool`
  - [x] 2.3: Implement `MACDCalculator.calculate_macd(closes, fast, slow, signal) -> tuple[list[float], list[float], list[float]]` — returns (macd_line, signal_line, histogram) lists. Uses EMA calculation from `EMACalculator.calculate_ema()`. Returns empty tuple if insufficient data.
  - [x] 2.4: Implement `MACDCalculator.calculate_for_symbol(symbol, timeframe, candles) -> MACDResult` with internal caching and `histogram_increasing` = last histogram > second-to-last histogram
  - [x] 2.5: Implement `MACDCalculator.calculate_batch(candle_groups) -> list[MACDResult]` with per-symbol error handling
  - [x] 2.6: Implement `MACDCalculator.clear_cache()`
  - [x] 2.7: Write TDD tests: MACD calculation correctness, histogram direction detection (increasing/decreasing), insufficient data, config defaults/from_database/error, result immutability, cache hit/miss/clear, batch with errors
- [x] Task 3: Extend `BaseConfidenceScorer` with RSI/MACD scoring (AC: #1, #2, #3, #4, #5)
  - [x] 3.1: Add `rsi_score: int = 0` and `macd_score: int = 0` fields to `ConfidenceResult` (with defaults for backward compatibility)
  - [x] 3.2: Update `MAX_BASE_SCORE` from 70 to 90
  - [x] 3.3: Add `score_rsi(self, rsi_result: RSIResult | None) -> int` — RSI 40-60 returns 10, else 0, None returns 0
  - [x] 3.4: Add `score_macd(self, macd_result: MACDResult | None) -> int` — histogram_increasing=True returns 10, else 0, None returns 0
  - [x] 3.5: Update `calculate()` to accept optional `rsi_result` and `macd_result` parameters, include their scores in total
  - [x] 3.6: Update `calculate_batch()` to accept RSI/MACD results (backward compat: 3-tuple or 5-tuple)
  - [x] 3.7: Write TDD tests: score_rsi all ranges (40-60=10, <30=0, >70=0, boundary 40=10, 60=10, 39=0, 61=0), score_macd increasing/decreasing/None, full calculate with RSI+MACD, max score = 90, backward compatibility (no RSI/MACD = same as before)
- [x] Task 4: Create seed data (AC: #6)
  - [x] 4.1: Create `database/seeds/rsi_config.sql` with RSI parameters
  - [x] 4.2: Create `database/seeds/macd_config.sql` with MACD parameters
- [x] Task 5: Run all tests and verify zero regressions (AC: #1-#6)
  - [x] 5.1: Run full test suite — 692 passed (628 existing + 64 new), 0 failed, 2 skipped
  - [x] 5.2: Verify new tests pass (64 new tests: 24 RSI + 22 MACD + 18 confidence RSI/MACD scoring)

## Dev Notes

### Architecture & Patterns

- **File locations**:
  - `backend/core/indicators/rsi_engine.py` — NEW (follows ema_engine.py pattern)
  - `backend/core/indicators/macd_engine.py` — NEW (follows ema_engine.py pattern)
  - `backend/core/confidence_engine.py` — MODIFY (add RSI/MACD scoring, extend ConfidenceResult)
  - `database/seeds/rsi_config.sql` — NEW
  - `database/seeds/macd_config.sql` — NEW
  - `tests/test_rsi_engine.py` — NEW
  - `tests/test_macd_engine.py` — NEW
  - `tests/test_confidence_engine.py` — MODIFY (add RSI/MACD scoring tests)
- **Follow established frozen dataclass pattern** from Stories 3.1-3.5
- **Pure Python calculations** — do NOT use TA-Lib (not in requirements.txt)
- **Reuse `EMACalculator.calculate_ema()`** from `ema_engine.py` for MACD's EMA computations — import and call directly, do not reimplement EMA
- **Internal caching** — same pattern as ema_engine: `dict[tuple[str, str, datetime], Result]`

### RSI Calculation Formula (Wilder's Smoothing)

```python
def calculate_rsi(self, closes: list[float], period: int) -> list[float]:
    if period <= 0 or len(closes) < period + 1:
        return []

    # Calculate price changes
    changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(0, c) for c in changes]
    losses = [max(0, -c) for c in changes]

    # First average (simple average over first `period` values)
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    rsi_values = []
    # First RSI value
    if avg_loss == 0:
        rsi_values.append(100.0)
    else:
        rs = avg_gain / avg_loss
        rsi_values.append(100.0 - (100.0 / (1.0 + rs)))

    # Subsequent values using Wilder's smoothing
    for i in range(period, len(changes)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        if avg_loss == 0:
            rsi_values.append(100.0)
        else:
            rs = avg_gain / avg_loss
            rsi_values.append(100.0 - (100.0 / (1.0 + rs)))

    return rsi_values
```

**Test verification values:**
- Equal alternating gains/losses → RSI ≈ 50
- All gains (e.g., [10, 11, 12, ..., 25]) → RSI = 100
- All losses (e.g., [25, 24, 23, ..., 10]) → RSI = 0

### MACD Calculation Formula

```python
def calculate_macd(self, closes: list[float], fast: int, slow: int, signal: int) -> tuple[list[float], list[float], list[float]]:
    # Reuse EMA calculator from ema_engine
    from backend.core.indicators.ema_engine import EMACalculator
    ema_calc = EMACalculator()

    fast_ema = ema_calc.calculate_ema(closes, fast)
    slow_ema = ema_calc.calculate_ema(closes, slow)

    if not fast_ema or not slow_ema:
        return ([], [], [])

    # Align: slow_ema starts later, trim fast_ema to match
    offset = len(fast_ema) - len(slow_ema)
    fast_aligned = fast_ema[offset:]

    # MACD line = fast EMA - slow EMA
    macd_line = [f - s for f, s in zip(fast_aligned, slow_ema)]

    # Signal line = EMA of MACD line
    signal_line = ema_calc.calculate_ema(macd_line, signal)

    if not signal_line:
        return (macd_line, [], [])

    # Histogram = MACD - Signal (align)
    macd_aligned = macd_line[len(macd_line) - len(signal_line):]
    histogram = [m - s for m, s in zip(macd_aligned, signal_line)]

    return (macd_aligned, signal_line, histogram)
```

**histogram_increasing logic:**
```python
histogram_increasing = len(histogram) >= 2 and histogram[-1] > histogram[-2]
```

### RSI Scoring Logic

```python
def score_rsi(self, rsi_result: RSIResult | None) -> int:
    if rsi_result is None or rsi_result.rsi_value is None:
        return 0
    if 40 <= rsi_result.rsi_value <= 60:
        return 10  # Neutral momentum = favorable
    return 0
```

**Boundary behavior:** 40.0 = 10pts, 60.0 = 10pts, 39.99 = 0pts, 60.01 = 0pts

### MACD Scoring Logic

```python
def score_macd(self, macd_result: MACDResult | None) -> int:
    if macd_result is None:
        return 0
    if macd_result.histogram_increasing:
        return 10
    return 0
```

### Confidence Engine Modification

**Extend ConfidenceResult** (backward compatible — add defaults):
```python
@dataclass(frozen=True)
class ConfidenceResult:
    symbol: str
    timeframe: str
    pattern_score: int
    ema_score: int
    volume_score: int
    total_score: int
    max_possible: int
    trade_allowed: bool
    pattern_name: str
    pattern_type: str
    rsi_score: int = 0      # NEW — default 0 for backward compat
    macd_score: int = 0     # NEW — default 0 for backward compat
```

**Update MAX_BASE_SCORE:**
```python
MAX_BASE_SCORE = 90  # Was 70, now includes RSI (10) + MACD (10)
```

**Update calculate() signature:**
```python
def calculate(
    self,
    pattern: PatternResult | ChartPatternResult,
    ema_result: EMAResult | None,
    candles: list[CandleData],
    rsi_result: RSIResult | None = None,      # NEW
    macd_result: MACDResult | None = None,     # NEW
) -> ConfidenceResult:
```

**Backward compatibility**: All existing tests pass without modification because `rsi_result` and `macd_result` default to `None` (0 points), and `rsi_score`/`macd_score` default to 0 in ConfidenceResult.

**IMPORTANT**: Existing `test_max_score_70` test needs updating since MAX_BASE_SCORE changes to 90. Update assertion from `max_possible == 70` to `max_possible == 90`.

### Module-Level Constants

**rsi_engine.py:**
```python
DEFAULT_RSI_PERIOD = 14
```

**macd_engine.py:**
```python
DEFAULT_MACD_FAST = 12
DEFAULT_MACD_SLOW = 26
DEFAULT_MACD_SIGNAL = 9
```

### `_DB_PARAM_MAP` Patterns

**rsi_engine.py:**
```python
_DB_PARAM_MAP: dict[str, str] = {
    "rsi_period": "period",
}
```

**macd_engine.py:**
```python
_DB_PARAM_MAP: dict[str, str] = {
    "macd_fast_period": "fast_period",
    "macd_slow_period": "slow_period",
    "macd_signal_period": "signal_period",
}
```

### Seed Data

**`database/seeds/rsi_config.sql`:**
```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('rsi_period', '14', 'int', 'rsi', 5, 50, '14', 'RSI calculation period', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

**`database/seeds/macd_config.sql`:**
```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('macd_fast_period', '12', 'int', 'macd', 5, 50, '12', 'MACD fast EMA period', TRUE),
    ('macd_slow_period', '26', 'int', 'macd', 10, 100, '26', 'MACD slow EMA period', TRUE),
    ('macd_signal_period', '9', 'int', 'macd', 3, 50, '9', 'MACD signal EMA period', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Testing Standards

- **Separate test files**: `tests/test_rsi_engine.py`, `tests/test_macd_engine.py`
- **Extend**: `tests/test_confidence_engine.py` (add RSI/MACD scoring tests)
- **TDD approach**: Write tests first (RED), implement (GREEN), refactor
- **Test categories**:
  - RSIConfig: defaults, from_database, DB error fallback, frozen immutability
  - RSIResult: creation with value, creation with None, immutability
  - RSI calculation: hand-calculated values, equal gains/losses→50, all gains→100, all losses→0, insufficient data, period<=0
  - RSI cache: hit/miss/clear
  - RSI batch: multiple symbols, error resilience
  - MACDConfig: defaults, from_database, DB error fallback, frozen immutability
  - MACDResult: creation with values, creation with None, immutability, histogram_increasing flag
  - MACD calculation: correctness with known values, insufficient data, histogram direction
  - MACD cache: hit/miss/clear
  - MACD batch: multiple symbols, error resilience
  - **Confidence scoring RSI**: 40-60→10, <30→0, >70→0, boundary 40→10, 60→10, 39→0, 61→0, None→0
  - **Confidence scoring MACD**: increasing→10, decreasing→0, None→0
  - **Full calculate with RSI+MACD**: max score=90, backward compat (no RSI/MACD args)
- **Use real CandleData** from pattern_detector with Decimal prices
- **pytest.raises for immutability**
- **All 628 existing tests must pass** after implementation

### What NOT To Do

- Do NOT install TA-Lib or add it to requirements.txt — pure Python RSI and MACD
- Do NOT use pandas for RSI/MACD — pure Python calculations
- Do NOT modify `PatternResult`, `ChartPatternResult`, or `CandleData`
- Do NOT modify `EMAResult` or `EMAConfig`
- Do NOT implement RSI gradient scoring (50-60 optimal = 15pts — that's Epic 13, Story 13.2)
- Do NOT implement MACD histogram acceleration scoring — that's Epic 13, Story 13.3
- Do NOT implement confidence threshold enforcement/trade blocking — that's Story 3.7
- Do NOT implement the full 6-dimension weighted scoring — that's Epic 13, Story 13.1
- Do NOT create database models/tables for RSI/MACD — config in system_config is sufficient
- Do NOT break backward compatibility of ConfidenceResult — use default field values
- Do NOT reimplement EMA calculation — import from `ema_engine.py`

### Project Structure Notes

- `backend/core/indicators/rsi_engine.py` — New file (config + calculator + result)
- `backend/core/indicators/macd_engine.py` — New file (config + calculator + result)
- `backend/core/confidence_engine.py` — Modified (add score_rsi, score_macd, extend ConfidenceResult)
- `database/seeds/rsi_config.sql` — New file (1 parameter)
- `database/seeds/macd_config.sql` — New file (3 parameters)
- `tests/test_rsi_engine.py` — New file
- `tests/test_macd_engine.py` — New file
- `tests/test_confidence_engine.py` — Modified (add RSI/MACD scoring tests, update max_possible assertions)

### Previous Story Intelligence (Stories 3.1-3.5)

Key learnings to apply:
- **Frozen dataclass config pattern proven** across 5 stories
- **from_database must handle errors** — try/except with logger.warning, return defaults
- **Module-level constants must match seed values**
- **Per-item error handling** in batch methods
- **Category naming is singular** — `rsi`, `macd`
- **get_X() methods return zero/default for unknown**
- **from_database preserves default ordering** (not alphabetical)
- **Guard against edge cases** — period<=0, empty lists, None values, zero division
- **Specific field checks before prefix checks** in from_database (learned from Story 3.5)
- **Test helpers at module level** — `_make_*` functions
- **Backward-compatible changes** — add fields with defaults to existing dataclasses
- **All existing tests must pass** (current count: 628)

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Epic 3, Story 3.6]
- [Source: _bmad-output/planning-artifacts/architecture.md - RSI Engine, MACD Engine, 6-Dimension Confidence]
- [Source: _bmad-output/implementation-artifacts/3-5-base-confidence-score-calculation.md - ConfidenceResult, BaseConfidenceScorer patterns]
- [Source: backend/core/confidence_engine.py - BaseConfidenceScorer to extend]
- [Source: backend/core/indicators/ema_engine.py - EMACalculator.calculate_ema() to reuse for MACD]
- [Source: backend/core/pattern_detector.py - CandleData for close price extraction]

## Change Log

- 2026-03-08: Implemented RSI engine (Wilder's smoothing), MACD engine (reuses EMACalculator), extended confidence engine with RSI/MACD scoring, created seed data files. 692 tests passing, 0 regressions.
- 2026-03-08: Code review fixes — added empty candles guard in calculate_for_symbol (RSI/MACD), added MACD boundary/edge case tests, updated stale max_possible in confidence tests. 697 tests passing.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed MACD histogram_increasing test: linear price series converges histogram to 0; changed to accelerating price series for meaningful test.

### Completion Notes List

- RSI engine: Pure Python Wilder's smoothing, period=14 default, full config/result/calculator pattern
- MACD engine: Reuses EMACalculator.calculate_ema(), fast=12/slow=26/signal=9 defaults, histogram_increasing detection
- Confidence engine: Extended with score_rsi (40-60=10pts) and score_macd (histogram increasing=10pts), MAX_BASE_SCORE 70→90
- ConfidenceResult: Added rsi_score/macd_score with default=0 for backward compatibility
- calculate_batch: Accepts both 3-tuples (backward compat) and 5-tuples (with RSI/MACD)
- All 6 Acceptance Criteria met

### File List

- `backend/core/indicators/rsi_engine.py` — NEW (RSI config + calculator + result, 157 lines)
- `backend/core/indicators/macd_engine.py` — NEW (MACD config + calculator + result, 168 lines)
- `backend/core/confidence_engine.py` — MODIFIED (added score_rsi, score_macd, extended ConfidenceResult, MAX_BASE_SCORE→90)
- `database/seeds/rsi_config.sql` — NEW (1 parameter: rsi_period=14)
- `database/seeds/macd_config.sql` — NEW (3 parameters: fast=12, slow=26, signal=9)
- `tests/test_rsi_engine.py` — NEW (24 tests)
- `tests/test_macd_engine.py` — NEW (22 tests)
- `tests/test_confidence_engine.py` — MODIFIED (46→64 tests, +18 RSI/MACD scoring tests)
