# Story 13.3: MACD Histogram Acceleration Scoring

Status: done

## Story

As a trading algorithm,
I want MACD histogram acceleration scored for momentum strength,
so that MACD contributes 15% to confidence via the 6-dimension integration.

## Acceptance Criteria

1. **Given** MACD histogram values for current and previous 3 candles exist, **When** the `MACDHistogramScorer` evaluates momentum, **Then** histogram increasing (each candle > previous) = 15 pts.

2. **Given** MACD histogram is positive but not consistently increasing, **When** the scorer evaluates it, **Then** histogram positive but flat = 10 pts.

3. **Given** MACD histogram is negative or decreasing, **When** the scorer evaluates it, **Then** histogram negative or decreasing = 5 pts.

4. **Given** the MACD histogram crosses from negative to positive in the last 2 candles, **When** the scorer evaluates it, **Then** +5 pts crossover bonus is added.

5. **Given** the histogram has NOT crossed from negative to positive recently, **When** the scorer evaluates it, **Then** no crossover bonus is added (0 pts bonus).

6. **Given** `MACDHistogramConfig` exists in `system_config` (category `macd_histogram`), **When** config is loaded via `from_database(session)`, **Then** it reads scoring params (increasing_pts, flat_pts, decreasing_pts, crossover_bonus_pts, lookback) — with frozen-dataclass defaults fallback.

7. **Given** MACD histogram value is `None` (insufficient data), **When** the scorer evaluates it, **Then** it returns a zero-score result gracefully.

8. **Given** a `MACDHistogramResult` is produced, **When** it is returned, **Then** it contains: `symbol`, `timeframe`, `acceleration_score` (int 0-15), `crossover_score` (int 0-5), `total_score` (int 0-20), `histogram_value` (float|None), `acceleration_state` (str: "increasing"|"flat"|"decreasing"|"none"), `crossover_detected` (bool), `trade_direction` (str).

9. **Given** the MACD dimension max is now 20 (15 acceleration + 5 crossover), **When** the `DimensionIntegrationEngine` normalizer is checked, **Then** the MACD normalizer max should be updated from 10 to 20 in `_NORMALIZERS`.

10. **Given** previous histogram values are empty or insufficient, **When** the scorer evaluates, **Then** it falls back to scoring based on the current histogram value only (positive=10, negative/zero=5, None=0) with no crossover bonus.

## Tasks / Subtasks

- [x] Task 1: Create `MACDHistogramConfig` frozen dataclass (AC #6)
  - [x] 1.1: Module-level defaults: `_DEFAULT_INCREASING_PTS=15`, `_DEFAULT_FLAT_PTS=10`, `_DEFAULT_DECREASING_PTS=5`, `_DEFAULT_CROSSOVER_BONUS_PTS=5`, `_DEFAULT_LOOKBACK=3`
  - [x] 1.2: `_DB_PARAM_MAP` and `_TYPE_MAP` for all params (category: `macd_histogram`)
  - [x] 1.3: `defaults()` and `from_database(session)` classmethods
  - [x] 1.4: Tests: defaults, frozen, DB load, invalid DB fallback

- [x] Task 2: Create `MACDHistogramResult` frozen dataclass (AC #8)
  - [x] 2.1: Fields: `symbol`, `timeframe`, `acceleration_score` (int), `crossover_score` (int), `total_score` (int), `histogram_value` (float|None), `acceleration_state` (str), `crossover_detected` (bool), `trade_direction` (str)
  - [x] 2.2: Tests: field access, frozen

- [x] Task 3: Create `MACDHistogramScorer` engine (AC #1-5, #7, #10)
  - [x] 3.1: Constructor accepts `MACDHistogramConfig | None`
  - [x] 3.2: `score()` method accepting `histogram_value: float | None`, `previous_histogram_values: list[float] | None`, `trade_direction: str`
  - [x] 3.3: Acceleration scoring: increasing→15pts, flat→10pts, decreasing→5pts
  - [x] 3.4: Crossover bonus: +5pts if histogram crosses from negative to positive in last 2 values
  - [x] 3.5: Graceful handling of None histogram → zero result
  - [x] 3.6: Fallback scoring when no previous values (AC #10)
  - [x] 3.7: Tests: each acceleration state, crossover bonus, no bonus, None histogram, boundary values, fallback

- [x] Task 4: Update `DimensionIntegrationEngine` MACD normalizer (AC #9)
  - [x] 4.1: Update `_NORMALIZERS["macd"]["max"]` from 10 to 20
  - [x] 4.2: Update existing integration tests that depend on MACD max=10
  - [x] 4.3: Tests: verify new normalization (20→100)

- [x] Task 5: Create DB seed and migration (AC #6)
  - [x] 5.1: `database/seeds/macd_histogram_config.sql` — scoring params
  - [x] 5.2: `database/schemas/migrations/031_add_macd_histogram_config.sql` — idempotent INSERT

- [x] Task 6: Integration and regression tests
  - [x] 6.1: End-to-end: MACDHistogramScorer → DimensionIntegrationEngine with MACD total_score
  - [x] 6.2: Full regression pass

## Dev Notes

### Architecture Pattern
Follow the established **Config/Result/Engine** frozen dataclass pattern used by `rsi_gradient_scorer.py` and `ema_gradient.py`. The MACD histogram scorer is a new standalone scorer, NOT a modification to the existing `MACDCalculator` in `macd_engine.py`. The existing `MACDCalculator` handles raw MACD calculation (line, signal, histogram); this new scorer adds scoring on top of the raw values.

### MACD Histogram Acceleration Scoring Logic
```
Histogram increasing (each value > previous over lookback) → 15 pts (strong momentum)
Histogram positive but flat (not consistently increasing)  → 10 pts (positive momentum)
Histogram negative or decreasing                           → 5 pts (weak/adverse momentum)
```

### "Increasing" Definition
"Increasing" means the current histogram value is greater than the earliest of the last N (lookback) values — consistent with RSI gradient pattern. Specifically: `current_histogram > previous_histogram_values[-lookback]`. The scorer should respect `config.lookback` by slicing the previous values (lesson from Story 13.2 review fix M1).

### "Flat" Definition
"Flat" means the histogram is positive (> 0) but NOT increasing (current <= earliest of lookback window). This covers cases where momentum exists but isn't accelerating.

### Crossover Bonus Logic
- Look at last 2 values in `previous_histogram_values` + current value
- If any of the previous values is negative AND current histogram is positive → crossover detected → +5 pts
- This captures the momentum shift from bearish to bullish histogram
- For SHORT trades: reverse logic — positive to negative crossover adds bonus
- No crossover = 0 pts bonus

### Fallback Scoring (AC #10)
When `previous_histogram_values` is empty or None:
- Current histogram > 0 → 10 pts (flat — positive but can't determine acceleration)
- Current histogram <= 0 → 5 pts (decreasing)
- Current histogram is None → 0 pts (no data)
- No crossover bonus (can't detect without history)

### Integration with DimensionIntegrationEngine
The `integrate_from_results()` in Story 13.1 currently takes `macd_score: float | int | None`. The new MACD histogram scorer produces `MACDHistogramResult.total_score` (max 20) which gets passed as the `macd` parameter to `integrate()`. The normalizer max must be updated from 10 to 20.

**CRITICAL**: Updating the normalizer changes the normalization for existing tests. Any test in `test_dimension_integration_engine.py` that passes `macd=8` and expects `macd: 8/10*100=80` will now get `macd: 8/20*100=40`. These tests must be updated. Follow the same update pattern as Story 13.2 did for RSI.

### Existing MACDResult Interface
The `MACDResult` from `macd_engine.py` contains:
- `histogram: float | None` — latest histogram value only
- `histogram_increasing: bool` — simple direction flag

The `MACDCalculator.calculate_macd()` returns full `(macd_line, signal_line, histogram)` lists internally. The caller/orchestrator must extract previous histogram values from the full list to pass to the scorer. The scorer is a pure engine — it does NOT call `MACDCalculator`.

### File Organization
- **New scorer:** `backend/core/indicators/macd_histogram_scorer.py`
- **New seed:** `database/seeds/macd_histogram_config.sql`
- **New migration:** `database/schemas/migrations/031_add_macd_histogram_config.sql`
- **New tests:** `tests/test_macd_histogram_scorer.py`
- **Modified:** `backend/core/dimension_integration_engine.py` (normalizer update)
- **Modified:** `tests/test_dimension_integration_engine.py` (normalizer update)

### Project Structure Notes

- Placed in `backend/core/indicators/` alongside `rsi_gradient_scorer.py`, `ema_gradient.py`, and `macd_engine.py`
- Follows same Config/Result/Scorer naming as `rsi_gradient_scorer.py`
- Does NOT modify `macd_engine.py` — scoring is a separate concern from calculation
- Database category: `macd_histogram` (distinct from existing `macd` category which stores period config)

### Dimension Integration Test Updates
Tests that need updating when `_NORMALIZERS["macd"]["max"]` changes from 10 to 20:
- `test_weighted_formula` — `macd=8` (8/10=80%) → change to `macd=16` (16/20=80%)
- `test_final_score_capped` — `macd=10` → change to `macd=20`
- `test_one_missing_redistributes` — `macd=10` → change to `macd=20`
- `test_two_missing` — `macd=10` → change to `macd=20`
- `test_all_max` — `macd=10` → change to `macd=20`
- `test_mixed_scores` — `macd=5` (5/10=50%) → change to `macd=10` (10/20=50%)
- Other tests using `macd=` values — verify proportional normalization preserved

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Epic 13, Story 13.3]
- [Source: backend/core/indicators/macd_engine.py — MACDCalculator, MACDResult (calculation only)]
- [Source: backend/core/indicators/rsi_gradient_scorer.py — RSIGradientScorer pattern reference]
- [Source: backend/core/dimension_integration_engine.py — _NORMALIZERS["macd"]["max"] currently 10]
- [Source: backend/core/confidence_engine.py — score_macd() simple 0-10 scoring (to be superseded)]
- [Source: _bmad-output/implementation-artifacts/13-2-rsi-gradient-scoring-50-60-optimal-15pts.md — previous story learnings]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 30 tests pass for MACD histogram scorer (29 original + 1 review fix)
- All 35 integration engine tests pass (updated for MACD max=20)
- Full regression: 2665 passed, 2 skipped
- Migration numbered 031 (follows 030 from Story 13.2)
- MACD histogram acceleration scoring with crossover bonus (max 20 pts)
- DimensionIntegrationEngine MACD normalizer updated from max=10 to max=20

### Review Fixes

- **M1**: Fixed stale docstring in `dimension_integration_engine.py:213` — `macd: MACD score (max 10)` → `(max 20)`
- **M2**: Added `test_from_database_empty_results` to cover empty DB query path

### Change Log

- Created `backend/core/indicators/macd_histogram_scorer.py` — MACDHistogramConfig, MACDHistogramResult, MACDHistogramScorer
- Created `database/seeds/macd_histogram_config.sql` — 5 scoring params
- Created `database/schemas/migrations/031_add_macd_histogram_config.sql` — idempotent INSERT
- Created `tests/test_macd_histogram_scorer.py` — 30 tests covering all 10 ACs
- Modified `backend/core/dimension_integration_engine.py` — `_NORMALIZERS["macd"]["max"]` from 10 to 20, fixed MACD docstring
- Modified `tests/test_dimension_integration_engine.py` — updated MACD values for new max=20 normalization

### File List

- `backend/core/indicators/macd_histogram_scorer.py` (NEW)
- `database/seeds/macd_histogram_config.sql` (NEW)
- `database/schemas/migrations/031_add_macd_histogram_config.sql` (NEW)
- `tests/test_macd_histogram_scorer.py` (NEW)
- `backend/core/dimension_integration_engine.py` (MODIFIED)
- `tests/test_dimension_integration_engine.py` (MODIFIED)
