# Story 13.2: RSI Gradient Scoring (50-60 Optimal = 15pts)

Status: done

## Story

As a trading algorithm,
I want RSI gradient scored with optimal zone 50-60 for momentum quality,
so that RSI contributes 15% to confidence via the 6-dimension integration.

## Acceptance Criteria

1. **Given** RSI is calculated for the symbol, **When** the `RSIGradientScorer` evaluates it, **Then** RSI 50-60 (neutral with slight bullish bias) = 15 pts (optimal).

2. **Given** RSI is in an acceptable range, **When** the scorer evaluates it, **Then** RSI 40-50 or 60-70 = 10 pts (acceptable).

3. **Given** RSI is at an extreme, **When** the scorer evaluates it, **Then** RSI <30 or >70 = 5 pts (caution, possible reversal).

4. **Given** RSI is between 30-40, **When** the scorer evaluates it, **Then** it returns a transitional score between extreme (5) and acceptable (10) — assign 7 pts for this intermediate zone.

5. **Given** the RSI gradient (change over lookback candles), **When** direction aligns with trade (increasing for LONG, decreasing for SHORT), **Then** +5 pts bonus is added.

6. **Given** the RSI gradient does NOT align with trade direction, **When** the scorer evaluates it, **Then** no bonus is added (0 pts bonus).

7. **Given** `RSIGradientConfig` exists in `system_config` (category `rsi_gradient`), **When** config is loaded via `from_database(session)`, **Then** it reads scoring params (optimal_min, optimal_max, optimal_pts, acceptable_pts, extreme_pts, gradient_bonus_pts, lookback) — with frozen-dataclass defaults fallback.

8. **Given** RSI value is `None` (insufficient data), **When** the scorer evaluates it, **Then** it returns a zero-score result gracefully.

9. **Given** an `RSIGradientResult` is produced, **When** it is returned, **Then** it contains: `symbol`, `timeframe`, `zone_score` (int 0-15), `gradient_score` (int 0-5), `total_score` (int 0-20), `rsi_value` (float|None), `rsi_zone` (str: "optimal"|"acceptable"|"intermediate"|"extreme"|"none"), `gradient_direction` (str: "increasing"|"decreasing"|"flat"|"none"), `trade_direction` (str).

10. **Given** the RSI dimension max is now 20 (15 zone + 5 gradient), **When** the `DimensionIntegrationEngine` normalizer is checked, **Then** the RSI normalizer max should be updated from 10 to 20 in `_NORMALIZERS`.

## Tasks / Subtasks

- [x] Task 1: Create `RSIGradientConfig` frozen dataclass (AC #7)
  - [x] 1.1: Module-level defaults: `_DEFAULT_OPTIMAL_MIN=50`, `_DEFAULT_OPTIMAL_MAX=60`, `_DEFAULT_OPTIMAL_PTS=15`, `_DEFAULT_ACCEPTABLE_PTS=10`, `_DEFAULT_INTERMEDIATE_PTS=7`, `_DEFAULT_EXTREME_PTS=5`, `_DEFAULT_GRADIENT_BONUS_PTS=5`, `_DEFAULT_GRADIENT_LOOKBACK=3`
  - [x] 1.2: `_DB_PARAM_MAP` and `_TYPE_MAP` for all params (category: `rsi_gradient`)
  - [x] 1.3: `defaults()` and `from_database(session)` classmethods
  - [x] 1.4: Tests: defaults, frozen, DB load, invalid DB fallback

- [x] Task 2: Create `RSIGradientResult` frozen dataclass (AC #9)
  - [x] 2.1: Fields: `symbol`, `timeframe`, `zone_score` (int), `gradient_score` (int), `total_score` (int), `rsi_value` (float|None), `rsi_zone` (str), `gradient_direction` (str), `trade_direction` (str)
  - [x] 2.2: Tests: field access, frozen

- [x] Task 3: Create `RSIGradientScorer` engine (AC #1-6, #8)
  - [x] 3.1: Constructor accepts `RSIGradientConfig | None`
  - [x] 3.2: `score()` method accepting `rsi_value: float | None`, `previous_rsi_values: list[float]`, `trade_direction: str`
  - [x] 3.3: Zone scoring: 50-60→15pts, 40-50 or 60-70→10pts, 30-40→7pts, <30 or >70→5pts
  - [x] 3.4: Gradient bonus: +5pts if RSI direction aligns (increasing for LONG, decreasing for SHORT)
  - [x] 3.5: Graceful handling of None RSI → zero result
  - [x] 3.6: Tests: each zone, gradient bonus, no bonus, None RSI, boundary values

- [x] Task 4: Update `DimensionIntegrationEngine` RSI normalizer (AC #10)
  - [x] 4.1: Update `_NORMALIZERS["rsi"]["max"]` from 10 to 20
  - [x] 4.2: Update existing integration tests that depend on RSI max=10
  - [x] 4.3: Tests: verify new normalization (20→100)

- [x] Task 5: Create DB seed and migration (AC #7)
  - [x] 5.1: `database/seeds/rsi_gradient_config.sql` — scoring params
  - [x] 5.2: `database/schemas/migrations/030_add_rsi_gradient_config.sql` — idempotent INSERT

- [x] Task 6: Integration and regression tests
  - [x] 6.1: End-to-end: RSIGradientScorer → DimensionIntegrationEngine with RSI total_score
  - [x] 6.2: Full regression pass

## Dev Notes

### Architecture Pattern
Follow the established **Config/Result/Engine** frozen dataclass pattern. The RSI gradient scorer is a new standalone scorer, NOT a modification to the existing `RSICalculator` in `rsi_engine.py`. The existing `RSICalculator` handles raw RSI calculation; this new scorer adds scoring on top of the raw value.

### RSI Zone Scoring Logic
```
RSI 50-60 → 15 pts (optimal - neutral with slight bullish bias)
RSI 40-50 → 10 pts (acceptable lower)
RSI 60-70 → 10 pts (acceptable upper)
RSI 30-40 → 7 pts (intermediate - transitional zone)
RSI <30   → 5 pts (extreme oversold)
RSI >70   → 5 pts (extreme overbought)
```

### Gradient Bonus Logic
- Look at last N RSI values (default lookback=3)
- If RSI is increasing (latest > earliest) AND trade_direction == "LONG" → +5 pts
- If RSI is decreasing (latest < earliest) AND trade_direction == "SHORT" → +5 pts
- Otherwise → 0 pts bonus

### Integration with DimensionIntegrationEngine
The `integrate_from_results()` in Story 13.1 currently takes `rsi_score: float | int | None`. The new RSI gradient scorer produces `RSIGradientResult.total_score` (max 20) which gets passed as the `rsi` parameter to `integrate()`. The normalizer max must be updated from 10 to 20.

**CRITICAL**: Updating the normalizer changes the normalization for existing tests. Any test in `test_dimension_integration_engine.py` that passes `rsi=8` and expects `rsi: 8/10*100=80` will now get `rsi: 8/20*100=40`. These tests must be updated.

### File Organization
- **New scorer:** `backend/core/indicators/rsi_gradient_scorer.py`
- **New seed:** `database/seeds/rsi_gradient_config.sql`
- **New migration:** `database/schemas/migrations/030_add_rsi_gradient_config.sql`
- **New tests:** `tests/test_rsi_gradient_scorer.py`
- **Modified:** `backend/core/dimension_integration_engine.py` (normalizer update)
- **Modified:** `tests/test_dimension_integration_engine.py` (normalizer update)

### Project Structure Notes

- Placed in `backend/core/indicators/` alongside `ema_gradient.py` and `rsi_engine.py`
- Follows same Config/Result/Scorer naming as `ema_gradient.py`
- Does NOT modify `rsi_engine.py` — scoring is a separate concern from calculation

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Epic 13, Story 13.2]
- [Source: backend/core/indicators/rsi_engine.py — RSICalculator, RSIResult (calculation only)]
- [Source: backend/core/indicators/ema_gradient.py — EMAGradientScorer pattern reference]
- [Source: backend/core/dimension_integration_engine.py — _NORMALIZERS["rsi"]["max"] currently 10]
- [Source: backend/core/confidence_engine.py — score_rsi() simple 0-10 scoring (to be superseded)]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 36 tests pass for RSI gradient scorer (after review fixes)
- All 35 integration engine tests pass (updated for RSI max=20)
- Full regression: 2635 passed, 2 skipped
- Migration numbered 030 (follows 029 from Story 13.1)
- RSI zone scoring with gradient bonus (max 20 pts)
- DimensionIntegrationEngine RSI normalizer updated from max=10 to max=20

### Review Changes

- M1: Added `gradient_lookback` enforcement in `_score_gradient` — slices `previous_values[-config.gradient_lookback:]`
- L1: Added `TestFractionalBoundaries` — RSI 49.99 (acceptable) and 39.99 (intermediate) boundary tests
- L2: Added `TestGradientLookbackEnforced` — verifies lookback config is respected
- L3: Added `TestFromDatabaseExpanded` — verifies `gradient_bonus_pts` and `intermediate_pts` DB param loading

### Change Log

- Created `backend/core/indicators/rsi_gradient_scorer.py` — RSIGradientConfig, RSIGradientResult, RSIGradientScorer
- Created `database/seeds/rsi_gradient_config.sql` — 8 scoring params
- Created `database/schemas/migrations/030_add_rsi_gradient_config.sql` — idempotent INSERT
- Created `tests/test_rsi_gradient_scorer.py` — 36 tests covering all 10 ACs
- Modified `backend/core/dimension_integration_engine.py` — `_NORMALIZERS["rsi"]["max"]` from 10 to 20
- Modified `tests/test_dimension_integration_engine.py` — updated RSI values for new max=20 normalization

### File List

- `backend/core/indicators/rsi_gradient_scorer.py` (NEW)
- `database/seeds/rsi_gradient_config.sql` (NEW)
- `database/schemas/migrations/030_add_rsi_gradient_config.sql` (NEW)
- `tests/test_rsi_gradient_scorer.py` (NEW)
- `backend/core/dimension_integration_engine.py` (MODIFIED)
- `tests/test_dimension_integration_engine.py` (MODIFIED)
