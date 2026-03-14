# Story 9.1: EMA Gradient Scoring (25 pts max)

Status: done

## Story

As a trading algorithm,
I want EMA gradient scored based on alignment quality and slope strength,
so that I favor entries with strong directional EMA support.

## Acceptance Criteria

1. **Given** fast and slow EMAs are calculated for the timeframe, **When** the EMA gradient scorer evaluates them, **Then** it awards alignment points: fast EMA > slow EMA (bullish alignment) or fast EMA < slow EMA (bearish alignment) = **15 pts**.

2. **Given** aligned EMAs exist, **When** the slope of the fast EMA is calculated, **Then** it awards slope points: steep slope (>0.5% per candle) = **+10 pts**, moderate slope (0.2-0.5% per candle) = **+5 pts**, flat slope (<0.2% per candle) = **0 pts**. Total EMA gradient score can reach **25 pts maximum**.

3. **Given** EMAs are NOT aligned (fast ≤ slow for bullish or fast ≥ slow for bearish, or no clear direction), **When** the gradient scorer evaluates them, **Then** it awards **0 pts** for alignment and **0 pts** for slope (total = 0). Mixed or no alignment gets no slope bonus.

4. **Given** EMA gradient config params exist in `system_config`, **When** the config is loaded, **Then** `EMAGradientConfig` reads: `ema_gradient_alignment_points` (int, default 15), `ema_gradient_steep_slope_points` (int, default 10), `ema_gradient_moderate_slope_points` (int, default 5), `ema_gradient_steep_threshold_pct` (float, default 0.5), `ema_gradient_moderate_threshold_pct` (float, default 0.2), `ema_gradient_slope_lookback` (int, default 3) — all with frozen-dataclass defaults fallback.

5. **Given** the gradient scorer calculates a result, **When** the result is returned, **Then** it is an `EMAGradientResult` frozen dataclass with: `symbol`, `timeframe`, `alignment_score`, `slope_score`, `total_score`, `is_aligned`, `slope_pct`, `trade_direction` (LONG/SHORT/NONE based on alignment direction).

6. **Given** insufficient EMA data (None values), **When** the gradient scorer evaluates, **Then** it returns `total_score=0`, `is_aligned=False`, `slope_pct=0.0`, `trade_direction="NONE"`.

7. **Given** EMA gradient scoring is implemented, **When** the 6-dimension integration happens (Story 13.1), **Then** the EMA gradient score (0-25 pts) replaces the basic 20-point EMA alignment in `BaseConfidenceScorer`. **This story does NOT modify `confidence_engine.py`** — it creates a standalone scorer.

## Tasks / Subtasks

- [x] Task 1: Create `EMAGradientConfig` frozen dataclass (AC: #4)
  - [x] 1.1 `EMAGradientConfig` with fields: `alignment_points`, `steep_slope_points`, `moderate_slope_points`, `steep_threshold_pct`, `moderate_threshold_pct`, `slope_lookback`
  - [x] 1.2 `_EMA_GRADIENT_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
- [x] Task 2: Create `EMAGradientResult` frozen dataclass (AC: #5)
  - [x] 2.1 Fields: `symbol`, `timeframe`, `alignment_score`, `slope_score`, `total_score`, `is_aligned`, `slope_pct`, `trade_direction`
- [x] Task 3: Create `EMAGradientScorer` engine class (AC: #1, #2, #3, #6)
  - [x] 3.1 `__init__(self, config: EMAGradientConfig)` storing config
  - [x] 3.2 `score(self, ema_result: EMAResult, candles: list[CandleData]) -> EMAGradientResult` — core method
  - [x] 3.3 Alignment detection: compare fast_ema vs slow_ema, determine trade_direction (LONG if fast > slow, SHORT if fast < slow, NONE if either is None)
  - [x] 3.4 Slope calculation: percentage change of fast EMA over last N candles (slope_lookback). Requires recalculating EMA values from candles to get historical EMA points
  - [x] 3.5 Score assignment: alignment_points if aligned, slope_points based on abs(slope_pct) thresholds, total = alignment + slope (only if aligned)
  - [x] 3.6 Null handling: if ema_result has None fast/slow → return zero result
- [x] Task 4: Add slope calculation helper (AC: #2)
  - [x] 4.1 `_calculate_slope_pct(self, candles, ema_calculator, fast_period, lookback) -> float` — calculates percentage change of fast EMA over lookback window
  - [x] 4.2 Uses `EMACalculator.calculate_ema()` to get historical EMA values, then computes `(ema[-1] - ema[-lookback]) / ema[-lookback] * 100`
- [x] Task 5: Create database seed for config params (AC: #4)
  - [x] 5.1 `database/seeds/ema_gradient_config.sql` — 6 config params with `ON CONFLICT DO NOTHING`
- [x] Task 6: Create database migration (AC: #4)
  - [x] 6.1 Check next migration number (after existing 010) — likely `011_add_ema_gradient_config.sql`
  - [x] 6.2 Idempotent INSERT for config params
- [x] Task 7: Create comprehensive tests in `tests/test_ema_gradient_scorer.py` (all ACs)
  - [x] 7.1 Config tests: defaults, from_database, partial DB values, DB error fallback, frozen immutability
  - [x] 7.2 Alignment tests: bullish alignment (fast > slow → 15 pts), bearish alignment (fast < slow → 15 pts), no alignment → 0 pts
  - [x] 7.3 Slope tests: steep slope (>0.5%) → 10 pts, moderate slope (0.2-0.5%) → 5 pts, flat slope (<0.2%) → 0 pts
  - [x] 7.4 Combined tests: aligned + steep → 25 pts, aligned + moderate → 20 pts, aligned + flat → 15 pts, not aligned → 0 pts regardless of slope
  - [x] 7.5 Null handling: None EMA values → zero result
  - [x] 7.6 Trade direction: LONG for bullish alignment, SHORT for bearish, NONE for no alignment
  - [x] 7.7 Result frozen immutability test
  - [x] 7.8 Edge case: equal fast and slow EMA → not aligned → 0 pts

## Dev Notes

### Critical Architecture Constraints

- **File location**: `backend/core/indicators/ema_gradient.py` — NEW file. Lives alongside `ema_engine.py` in the indicators directory, following the separation pattern where `ema_engine.py` handles raw EMA calculation and `ema_gradient.py` handles gradient scoring.
- **Pure engine pattern**: `EMAGradientScorer.score()` receives an `EMAResult` and candle data. It does NOT query the database. The caller provides all inputs.
- **Frozen dataclasses**: ALL config and result types MUST use `@dataclass(frozen=True)`.
- **NOT integrated into confidence_engine.py in this story**: Story 9.1 creates the standalone gradient scorer. The integration into `BaseConfidenceScorer.calculate()` is done in Phase 10 (Epic 13, Story 13.1: 6-Dimension Integration). For now, the scorer is a standalone module that can be called by the orchestrator alongside the confidence scorer.

### Dependency on EMA Engine (Story 3.4)

Story 9.1 imports from `backend/core/indicators/ema_engine.py` (created in Story 3.4):
- `EMAResult`: frozen dataclass with `fast_ema`, `slow_ema`, `price_above_fast`, `price_above_slow`, `fast_period`, `slow_period`
- `EMACalculator`: used to recalculate EMA historical values for slope computation
- `EMAConfig`: may be needed to get period configuration

The EMA engine provides raw calculation; the gradient scorer provides scoring on top of it.

### Scoring Logic (PRD FR-6.1)

```python
def score(self, ema_result: EMAResult, candles: list[CandleData]) -> EMAGradientResult:
    """
    Logic:
    1. If fast_ema or slow_ema is None → return zero result
    2. Determine alignment:
       - fast_ema > slow_ema → LONG alignment
       - fast_ema < slow_ema → SHORT alignment
       - fast_ema == slow_ema → no alignment
    3. If aligned → alignment_score = config.alignment_points (15)
    4. Calculate slope_pct = % change of fast EMA over last N candles
    5. If aligned AND |slope_pct| > steep_threshold → slope_score = steep_points (10)
       If aligned AND |slope_pct| > moderate_threshold → slope_score = moderate_points (5)
       Else → slope_score = 0
    6. total_score = alignment_score + slope_score (max 25)
    """
```

**Slope Calculation Detail:**
- Get the full list of close prices from candles
- Calculate EMA values using `EMACalculator.calculate_ema(closes, fast_period)`
- Take the last `slope_lookback` EMA values
- slope_pct = `(ema_values[-1] - ema_values[-slope_lookback]) / ema_values[-slope_lookback] * 100`
- Use `abs(slope_pct)` for threshold comparison (steep/moderate/flat applies to both bullish and bearish)

### Config Loading Pattern (Follow Exactly)

```python
_EMA_GRADIENT_DB_PARAM_MAP: dict[str, str] = {
    "ema_gradient_alignment_points": "alignment_points",
    "ema_gradient_steep_slope_points": "steep_slope_points",
    "ema_gradient_moderate_slope_points": "moderate_slope_points",
    "ema_gradient_steep_threshold_pct": "steep_threshold_pct",
    "ema_gradient_moderate_threshold_pct": "moderate_threshold_pct",
    "ema_gradient_slope_lookback": "slope_lookback",
}
```

Module-level defaults:
```python
_DEFAULT_ALIGNMENT_POINTS = 15
_DEFAULT_STEEP_SLOPE_POINTS = 10
_DEFAULT_MODERATE_SLOPE_POINTS = 5
_DEFAULT_STEEP_THRESHOLD_PCT = 0.5
_DEFAULT_MODERATE_THRESHOLD_PCT = 0.2
_DEFAULT_SLOPE_LOOKBACK = 3
```

Query should scope with: `WHERE category = 'ema_gradient'` — separate category from the base `'ema'` category used in Story 3.4.

### Seed File Config Params

Category: `ema_gradient` (separate from base `ema` config)

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('ema_gradient_alignment_points', '15', 'int', 'ema_gradient', 0, 25, '15', 'Points awarded for EMA alignment (fast vs slow)', TRUE),
    ('ema_gradient_steep_slope_points', '10', 'int', 'ema_gradient', 0, 15, '10', 'Points for steep EMA slope (>0.5% per candle)', TRUE),
    ('ema_gradient_moderate_slope_points', '5', 'int', 'ema_gradient', 0, 15, '5', 'Points for moderate EMA slope (0.2-0.5% per candle)', TRUE),
    ('ema_gradient_steep_threshold_pct', '0.50', 'float', 'ema_gradient', 0.10, 2.00, '0.50', 'Slope threshold (%) per candle for steep classification', TRUE),
    ('ema_gradient_moderate_threshold_pct', '0.20', 'float', 'ema_gradient', 0.05, 1.00, '0.20', 'Slope threshold (%) per candle for moderate classification', TRUE),
    ('ema_gradient_slope_lookback', '3', 'int', 'ema_gradient', 2, 10, '3', 'Number of candles to calculate EMA slope over', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Existing EMA Engine Context

The current `EMACalculator` in `backend/core/indicators/ema_engine.py`:
- `calculate_ema(closes, period) -> list[float]`: Pure Python EMA, returns full EMA series
- `calculate_for_symbol(symbol, timeframe, candles) -> EMAResult`: Cached result with `fast_ema`, `slow_ema`, `price_above_fast`, `price_above_slow`
- `EMAConfig`: frozen dataclass with `periods: tuple[tuple[str, tuple[int, int]], ...]` (e.g., `("5m", (20, 50))`)
- EMA periods per timeframe: 5M=(20,50), 15M=(13,26), 1H=(9,21) — see `database/seeds/ema_config.sql`

**Important**: The gradient scorer should use `EMACalculator.calculate_ema()` to get the full EMA time series for slope calculation, rather than just the latest value from `EMAResult`.

### Current vs New EMA Scoring

**Current** (Story 3.5 — `confidence_engine.py:score_ema_alignment()`):
- Binary: both above = 20 pts, mixed = 10 pts, none = 0 pts
- Max: 20 points
- No slope consideration

**New** (Story 9.1 — `ema_gradient.py:EMAGradientScorer.score()`):
- Gradient: alignment (0 or 15) + slope (0/5/10) = max 25 points
- Considers slope strength
- Standalone module — does NOT replace the old scorer yet (that happens in Story 13.1)

### Migration Numbering

Check existing migrations in `database/schemas/migrations/` to determine next number. The migration just needs to insert the 6 config params into `system_config` (same as the seed file, but idempotent for production).

### Project Structure Notes

- `backend/core/indicators/ema_gradient.py` — NEW file. Contains `EMAGradientConfig`, `EMAGradientResult`, `EMAGradientScorer`
- `database/seeds/ema_gradient_config.sql` — NEW file. 6 config params
- `database/schemas/migrations/011_add_ema_gradient_config.sql` — NEW file (verify number). Idempotent seed insert
- `tests/test_ema_gradient_scorer.py` — NEW file. Comprehensive test suite

No existing files should be modified (this is a self-contained new feature).

### Testing Pattern

- **Import EMAResult and EMACalculator from Story 3.4**: Tests must import from `backend.core.indicators.ema_engine`.
- **Import CandleData from `backend.core.pattern_detector`**: For creating test candle data.
- **Test all alignment cases**: bullish (fast > slow), bearish (fast < slow), no alignment (equal or None)
- **Test all slope tiers**: steep (>0.5%), moderate (0.2-0.5%), flat (<0.2%) — for both bullish and bearish
- **Test combined scoring**: alignment + slope = 0, 15, 20, or 25 pts
- **Test config loading**: defaults, from_database, partial params, DB error fallback
- **Frozen dataclass**: Both config and result must be immutable
- **Test baseline**: Current tests: ~1964 passed. All new tests must be additive.

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 9 — Story 9.1]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-6.1]
- [Source: _bmad-output/planning-artifacts/architecture.md#6-Dimension Confidence Scoring]
- [Source: _bmad-output/planning-artifacts/architecture.md#Phase 6 Enhanced EMA + VWAP Bands]
- [Source: backend/core/indicators/ema_engine.py — existing EMA calculation engine (Story 3.4)]
- [Source: backend/core/confidence_engine.py — current EMA scoring: score_ema_alignment() binary method]
- [Source: database/seeds/ema_config.sql — existing EMA period configuration]
- [Source: _bmad-output/implementation-artifacts/8-3-fii-dii-confidence-score-adjustment.md — recent story format reference]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 7 tasks and 22 subtasks completed via red-green-refactor cycle
- 34 tests written covering: config (8), result (2), alignment (6), slope (5), boundaries (2), combined (6), trade direction (4), passthrough (1)
- Full regression: 2034 passed, 0 failed, 2 skipped
- Follows frozen dataclass + _DB_PARAM_MAP + from_database pattern established in prior stories
- Pure engine: EMAGradientScorer receives EMAResult + candles, does NOT query DB
- Uses internal EMACalculator instance for slope calculation from raw candle data
- Standalone module — confidence_engine.py NOT modified (integration in Story 13.1)

### Change Log

- 2026-03-12: Story 9.1 implemented — EMA gradient scoring engine with alignment detection (15 pts), slope strength scoring (0/5/10 pts), max 25 pts total
- 2026-03-12: Code review completed — 5 issues found (1H, 2M, 2L), all fixed:
  - H1: Moderate threshold boundary bug — changed `>` to `>=` for 0.2% boundary (AC #2 inclusive)
  - M1: Added moderate slope test — `_make_moderate_candles()` now exercised
  - M2: Added boundary value tests at exact 0.2% and sub-0.2% thresholds
  - L1: Removed unused `EMACalculator` import from test file
  - L2: Fixed `_make_ema_result` truthy check to `is not None`

### File List

- backend/core/indicators/ema_gradient.py (NEW)
- database/seeds/ema_gradient_config.sql (NEW)
- database/schemas/migrations/011_add_ema_gradient_config.sql (NEW)
- tests/test_ema_gradient_scorer.py (NEW)
