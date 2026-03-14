# Story 9.2: VWAP with ±1SD and ±2SD Bands

Status: done

## Story

As a trading algorithm,
I want VWAP plotted with ±1 standard deviation and ±2 standard deviation bands,
so that I can identify pullback opportunities and extremes.

## Acceptance Criteria

1. **Given** VWAP is calculated intraday (reset daily at 9:15 AM), **When** the indicator engine computes VWAP bands, **Then** it calculates the standard deviation of (close price - VWAP) over the same period.

2. **Given** standard deviation is calculated, **When** the bands are computed, **Then** upper/lower 1SD bands = VWAP ± 1×StdDev and upper/lower 2SD bands = VWAP ± 2×StdDev.

3. **Given** VWAP bands are calculated, **When** a per-candle series is requested, **Then** bands are stored per candle (not just aggregated), producing parallel lists of vwap, upper_1sd, lower_1sd, upper_2sd, lower_2sd values — one per candle.

4. **Given** a caller requests the latest band snapshot, **When** the result is returned, **Then** it is a `VWAPBandsResult` frozen dataclass with: `symbol`, `timeframe`, `vwap_value`, `upper_1sd`, `lower_1sd`, `upper_2sd`, `lower_2sd`, `current_sd`, `price_zone` (ABOVE_2SD / ABOVE_1SD / NEAR_VWAP / BELOW_1SD / BELOW_2SD).

5. **Given** insufficient data (0 or 1 candle), **When** the SD bands are calculated, **Then** all band values are None, `current_sd` is None, and `price_zone` is "UNKNOWN".

6. **Given** band calculation is complete, **When** bands are available for downstream use, **Then** Story 9.3 (VWAP Pullback Detection) can consume the per-candle band series and the latest snapshot to detect pullback zones.

7. **Given** daily reset occurs (timestamp date changes), **When** VWAP resets, **Then** the SD running calculation also resets for the new day, starting fresh accumulation.

## Tasks / Subtasks

- [x] Task 1: Create `VWAPBandsResult` frozen dataclass (AC: #4, #5)
  - [x] 1.1 Fields: `symbol`, `timeframe`, `vwap_value`, `upper_1sd`, `lower_1sd`, `upper_2sd`, `lower_2sd`, `current_sd`, `price_zone`
  - [x] 1.2 All float fields are `float | None` to handle insufficient data
  - [x] 1.3 `price_zone` is a string: "ABOVE_2SD", "ABOVE_1SD", "NEAR_VWAP", "BELOW_1SD", "BELOW_2SD", "UNKNOWN"
- [x] Task 2: Add `calculate_sd_bands` method to existing `VWAPCalculator` (AC: #1, #2, #3, #7)
  - [x] 2.1 Method signature: `calculate_sd_bands(self, candles: list[CandleData]) -> tuple[list[float], list[float], list[float], list[float], list[float]]` returning `(vwap_series, upper_1sd_series, lower_1sd_series, upper_2sd_series, lower_2sd_series)`
  - [x] 2.2 Reuse existing `calculate_vwap()` for VWAP series
  - [x] 2.3 Running SD calculation with daily reset: track `sum_sq_dev` and `count` cumulatively, reset on date change
  - [x] 2.4 SD formula: `sqrt(sum((close_i - vwap_i)^2) / count)` — population standard deviation over all candles since day start
  - [x] 2.5 Band values per candle: `vwap ± 1*sd`, `vwap ± 2*sd`
  - [x] 2.6 Handle zero-volume candles: carry forward previous SD
- [x] Task 3: Add `calculate_bands_for_symbol` method to existing `VWAPCalculator` (AC: #4, #5)
  - [x] 3.1 Method signature: `calculate_bands_for_symbol(self, symbol: str, timeframe: str, candles: list[CandleData]) -> VWAPBandsResult`
  - [x] 3.2 Cache by `(symbol, timeframe, last_timestamp)` using separate `_bands_cache`
  - [x] 3.3 Call `calculate_sd_bands()` to get per-candle series
  - [x] 3.4 Extract latest values for result snapshot
  - [x] 3.5 Determine `price_zone` from current close vs band values
  - [x] 3.6 Return None values for empty candles
- [x] Task 4: Add `_classify_price_zone` helper (AC: #4)
  - [x] 4.1 Compare current close price against band boundaries
  - [x] 4.2 Return zone string: ABOVE_2SD if close > upper_2sd, ABOVE_1SD if close > upper_1sd, BELOW_2SD if close < lower_2sd, BELOW_1SD if close < lower_1sd, else NEAR_VWAP
- [x] Task 5: Create comprehensive tests in `tests/test_vwap_sd_bands.py` (all ACs)
  - [x] 5.1 VWAPBandsResult creation and frozen immutability
  - [x] 5.2 SD calculation math: known values, verify SD = sqrt(sum_sq_dev / N)
  - [x] 5.3 Band symmetry: upper_1sd - vwap == vwap - lower_1sd
  - [x] 5.4 2SD bands are exactly 2× the 1SD bands distance from VWAP
  - [x] 5.5 Daily reset: SD resets at date boundary (new day starts fresh)
  - [x] 5.6 Per-candle series length matches input candle count
  - [x] 5.7 Empty candles → None values, price_zone = "UNKNOWN"
  - [x] 5.8 Single candle → SD = 0, bands collapse to VWAP
  - [x] 5.9 Price zone classification: test all 5 zones
  - [x] 5.10 Cache: verify cache hit/miss behavior for bands
  - [x] 5.11 Integration with existing VWAP: bands method produces same VWAP values as existing `calculate_vwap()`
  - [x] 5.12 Multi-day data: verify daily reset works correctly with bands

## Dev Notes

### Critical Architecture Constraints

- **File location**: `backend/core/indicators/vwap_engine.py` — **EXTEND existing file**. Do NOT create a new file. The VWAP engine already exists from Story 6.2. Add the new `VWAPBandsResult` dataclass and new methods (`calculate_sd_bands`, `calculate_bands_for_symbol`, `_classify_price_zone`) to the existing `VWAPCalculator` class.
- **Pure engine pattern**: Methods receive candle data directly. They do NOT query the database.
- **Frozen dataclasses**: The new `VWAPBandsResult` MUST use `@dataclass(frozen=True)`.
- **No new config needed**: The SD bands use the existing VWAP values from `calculate_vwap()`. No additional database configuration params are required — the SD calculation is mathematically derived from price and VWAP, with no configurable thresholds. If Story 9.3 needs pullback zone thresholds, those belong in Story 9.3's config, not here.
- **NOT integrated into confidence_engine.py in this story**: Story 9.2 produces the bands. Story 9.3 scores pullback detection using the bands. Integration into `BaseConfidenceScorer` happens in Epic 13 (Story 13.1).

### Existing VWAPCalculator (Story 6.2) — What Exists

The file `backend/core/indicators/vwap_engine.py` already contains:

```python
# Existing classes (DO NOT MODIFY):
class VWAPConfig:          # frozen dataclass — window, tolerance, ranging_threshold
class VWAPResult:          # frozen dataclass — vwap_value, consistency_pct, is_ranging
class VWAPCalculator:      # Engine class with:
    calculate_vwap(candles) -> list[float]           # Cumulative VWAP per candle, daily reset
    calculate_consistency(closes, vwaps, window, tolerance) -> float | None
    calculate_for_symbol(symbol, tf, candles) -> VWAPResult    # Cached
    calculate_batch(candle_groups) -> list[VWAPResult]
    clear_cache()
```

**Key existing behavior to NOT break:**
- `calculate_vwap()` uses typical price `(H+L+C)/3`, resets on date boundary
- Zero-volume candles carry forward previous VWAP
- `_cache` stores `VWAPResult` by `(symbol, timeframe, last_timestamp)`
- `VWAPConfig` loads from `system_config WHERE category = 'vwap'`

### What Story 9.2 Adds

Add to the **same file** (`vwap_engine.py`):

1. **`VWAPBandsResult`** frozen dataclass (placed after existing `VWAPResult`)
2. **`calculate_sd_bands()`** method on `VWAPCalculator`
3. **`calculate_bands_for_symbol()`** method on `VWAPCalculator`
4. **`_classify_price_zone()`** static or instance method on `VWAPCalculator`
5. **`_bands_cache`** dict in `__init__` (separate from existing `_cache`)
6. Update `clear_cache()` to also clear `_bands_cache`

### SD Calculation Logic

```python
def calculate_sd_bands(self, candles: list[CandleData]) -> tuple[
    list[float], list[float], list[float], list[float], list[float]
]:
    """
    Returns (vwap_series, upper_1sd, lower_1sd, upper_2sd, lower_2sd).

    Logic:
    1. Get vwap_series from existing calculate_vwap(candles)
    2. For each candle, track running sum_sq_dev and count (reset on day boundary)
    3. sd = sqrt(sum_sq_dev / count) where sum_sq_dev += (close - vwap)^2
    4. upper_1sd = vwap + 1 * sd, lower_1sd = vwap - 1 * sd
    5. upper_2sd = vwap + 2 * sd, lower_2sd = vwap - 2 * sd
    6. On daily reset: zero out sum_sq_dev and count
    7. For first candle of day: sd = 0 (single point), bands collapse to VWAP
    """
```

**Population SD formula** (not sample SD — use N, not N-1):
```
sd_i = sqrt( sum_{j=day_start}^{i} (close_j - vwap_j)^2 / (i - day_start + 1) )
```

This uses all intraday candles from market open up to current candle for the SD window — matching the standard VWAP SD band implementation used by professional trading platforms.

### Price Zone Classification

```python
@staticmethod
def _classify_price_zone(
    close: float, vwap: float,
    upper_1sd: float, lower_1sd: float,
    upper_2sd: float, lower_2sd: float,
) -> str:
    """
    ABOVE_2SD:  close > upper_2sd
    ABOVE_1SD:  upper_1sd < close <= upper_2sd
    NEAR_VWAP:  lower_1sd <= close <= upper_1sd
    BELOW_1SD:  lower_2sd <= close < lower_1sd
    BELOW_2SD:  close < lower_2sd
    """
```

This zone is critical for Story 9.3's pullback detection — "NEAR_VWAP" indicates a pullback to VWAP.

### Existing Test Suite Context

The existing `tests/test_vwap_engine.py` (584 lines) covers Story 6.2's consistency analysis. **Do NOT modify the existing test file.** Create a new test file `tests/test_vwap_sd_bands.py` for Story 9.2's SD band tests. This keeps test suites modular and prevents regression.

Reuse the test helper patterns from the existing test file:
```python
def _make_candle(open_, high, low, close, volume, symbol="TEST", timeframe="5m", ts=None):
    """Create CandleData for testing."""
    from decimal import Decimal
    from datetime import datetime
    return CandleData(
        open=Decimal(str(open_)), high=Decimal(str(high)),
        low=Decimal(str(low)), close=Decimal(str(close)),
        volume=volume, symbol=symbol, timeframe=timeframe,
        timestamp=ts or datetime(2026, 3, 10, 9, 15),
    )
```

### Testing Notes

- **Verify SD math with known values**: Use a simple 3-candle example where you can calculate SD by hand
- **Verify band symmetry**: `upper_1sd - vwap` must equal `vwap - lower_1sd`
- **Verify daily reset**: Multi-day candle series should show SD resetting at day boundary
- **Verify first candle**: Single candle in a day → SD = 0, all bands = VWAP value
- **Verify VWAP consistency**: `calculate_sd_bands()` must produce the same VWAP series as existing `calculate_vwap()`
- **Verify cache independence**: `_bands_cache` and `_cache` must be separate
- **Verify clear_cache**: Must clear both caches
- **Test baseline**: Current tests: ~1964 passed. All new tests must be additive.

### Project Structure Notes

- `backend/core/indicators/vwap_engine.py` — **MODIFY** (extend with bands)
- `tests/test_vwap_sd_bands.py` — **NEW** file for SD band tests
- No new seed files or migrations needed (no new config params)
- No new model files needed (bands are computed values, not persisted)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 9 — Story 9.2]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-6.2]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-2.2 — VWAP formula: cumsum(price × volume) / cumsum(volume)]
- [Source: _bmad-output/planning-artifacts/architecture.md#Phase 6 — vwap_engine.py location]
- [Source: _bmad-output/planning-artifacts/architecture.md#6-Dimension — S/R+VWAP 10% weight]
- [Source: backend/core/indicators/vwap_engine.py — existing VWAP engine (Story 6.2)]
- [Source: tests/test_vwap_engine.py — existing VWAP test patterns]
- [Source: backend/core/indicators/ema_engine.py — indicator engine pattern reference]
- [Source: _bmad-output/implementation-artifacts/9-1-ema-gradient-scoring-25-pts-max.md — previous story in epic]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 5 tasks and 18 subtasks completed via red-green-refactor cycle
- 32 tests written covering: VWAPBandsResult (3), SD calculation (9), bands_for_symbol (7), price zone classification (9), multi-day (2), integration (2)
- Full regression: 2066 passed, 0 failed, 2 skipped
- Extended existing `vwap_engine.py` — added `VWAPBandsResult`, `calculate_sd_bands()`, `calculate_bands_for_symbol()`, `_classify_price_zone()`
- Separate `_bands_cache` added to `VWAPCalculator.__init__`, `clear_cache()` updated to clear both caches
- Population SD formula (divide by N, not N-1) used per story specification
- Daily reset for SD calculation matches existing VWAP daily reset logic
- Zero-volume candles carry forward previous SD value
- All 41 existing VWAP engine tests continue to pass — no regression

### Change Log

- 2026-03-12: Story 9.2 implemented — VWAP SD bands with ±1SD/±2SD per-candle series, VWAPBandsResult snapshot, price zone classification (5 zones)
- 2026-03-12: Code review completed — 5 issues found (0H, 2M, 3L), all fixed:
  - M1: Removed dead code branch — `if count > 0` always true after `count += 1`
  - M2: Strengthened zero-volume carry-forward test to verify actual SD values match previous candle
  - L1: Updated module docstring to include Story 9.2
  - L2: Noted AC #5 text/Dev Notes inconsistency (1 candle returns valid values per Dev Notes — correct)
  - L3: Noted indirect `current_sd` derivation from band values — acceptable

### File List

- backend/core/indicators/vwap_engine.py (MODIFIED — extended with bands)
- tests/test_vwap_sd_bands.py (NEW)
