# Story 13.1: 6-Dimension Integration with Final Weighting

Status: done

## Story

As a trading algorithm,
I want all 6 dimensions integrated into a single 100-point confidence score with precise weighting,
so that trade quality is evaluated holistically using the weighted formula.

## Acceptance Criteria

1. **Given** all individual dimension scores are available, **When** the `DimensionIntegrationEngine` combines them, **Then** `final_score = (order_flow_normalized * 0.30) + (ema_normalized * 0.20) + (rsi_normalized * 0.15) + (macd_normalized * 0.15) + (sr_vwap_normalized * 0.10) + (fii_dii_normalized * 0.10)` — producing a score from 0 to 100.

2. **Given** each dimension has its own native scoring range, **When** normalization is applied, **Then** each dimension score is mapped to the 0–100 scale using its known max: OBI Gradient max=30, EMA Gradient max=25, RSI raw max=15 (Story 13.2 will add gradient scorer — for now use base 0–10 from ConfidenceResult.rsi_score), MACD raw max=10 (from ConfidenceResult.macd_score), VWAP Pullback max=15, FII/DII adjustment range=[-5, +10] mapped to [0, 100].

3. **Given** the final weighted score exceeds 100 after summation, **When** the result is produced, **Then** the score is capped at 100.

4. **Given** a dimension score is `None` (unavailable data), **When** the engine integrates, **Then** that dimension is excluded from the weighted sum AND its weight is redistributed proportionally among available dimensions — so the total always represents the best available information.

5. **Given** the integration is complete, **When** the `DimensionIntegrationResult` is returned, **Then** it contains: `final_score` (int 0–100), `dimension_breakdown` (dict of dimension name → normalized score), `dimension_weights` (dict of dimension name → actual weight used), `dimensions_available` (int count), `dimensions_missing` (list of missing dimension names), `raw_scores` (dict of dimension name → original un-normalized score).

6. **Given** configuration exists in `system_config` (category `dimension_weights`), **When** config is loaded via `from_database(session)`, **Then** it reads 6 weight params (floats summing to 1.0) — with frozen-dataclass defaults fallback.

7. **Given** a position's confidence breakdown needs to be stored, **When** the result is produced, **Then** `to_json()` returns a dict suitable for JSONB storage in the positions table, containing all dimension scores and the final weighted result.

8. **Given** the `DimensionIntegrationEngine` receives all 6 dimension results, **When** results come from their respective engines/scorers, **Then** it accepts them as typed result objects OR raw numeric values — flexible input interface.

9. **Given** all weights sum to 1.0 in the default config, **When** custom weights are loaded from DB that don't sum to 1.0, **Then** the engine normalizes them to sum to 1.0 before applying.

10. **Given** zero dimensions are available (all None), **When** the engine integrates, **Then** it returns `final_score=0` with a reason of "no_dimensions_available".

## Tasks / Subtasks

- [x] Task 1: Create `DimensionWeightConfig` frozen dataclass (AC #6, #9)
  - [x] 1.1: Module-level defaults: `_DEFAULT_ORDER_FLOW_WEIGHT=0.30`, `_DEFAULT_EMA_WEIGHT=0.20`, `_DEFAULT_RSI_WEIGHT=0.15`, `_DEFAULT_MACD_WEIGHT=0.15`, `_DEFAULT_SR_VWAP_WEIGHT=0.10`, `_DEFAULT_FII_DII_WEIGHT=0.10`
  - [x] 1.2: `_DB_PARAM_MAP` and `_TYPE_MAP` for 6 weight params (category: `dimension_weights`)
  - [x] 1.3: `defaults()` and `from_database(session)` classmethods following existing pattern
  - [x] 1.4: Auto-normalize weights to sum to 1.0 in constructor
  - [x] 1.5: Tests: defaults sum to 1.0, custom weights normalized, frozen, DB load, invalid DB fallback

- [x] Task 2: Create `DimensionIntegrationResult` frozen dataclass (AC #5, #7)
  - [x] 2.1: Fields: `final_score` (int), `dimension_breakdown` (dict), `dimension_weights` (dict), `dimensions_available` (int), `dimensions_missing` (tuple), `raw_scores` (dict), `symbol` (str), `timeframe` (str)
  - [x] 2.2: `to_json()` method returning dict for JSONB storage
  - [x] 2.3: Tests: field access, to_json structure, frozen

- [x] Task 3: Create `DimensionIntegrationEngine` (AC #1, #2, #3, #4, #8, #10)
  - [x] 3.1: Constructor accepts `DimensionWeightConfig | None`
  - [x] 3.2: Dimension normalization constants: `_NORMALIZERS = {"order_flow": 30, "ema": 25, "rsi": 10, "macd": 10, "sr_vwap": 15, "fii_dii": {"min": -5, "max": 10}}`
  - [x] 3.3: `integrate()` method accepting keyword args for each dimension score (all Optional)
  - [x] 3.4: Normalization: `normalized = (raw / max) * 100`, clamped 0–100; FII/DII uses linear map from [-5,+10] to [0,100]
  - [x] 3.5: Weight redistribution when dimensions are missing (proportional)
  - [x] 3.6: Final score capping at 100
  - [x] 3.7: Tests: all 6 present, missing 1-2, all missing, cap at 100, weight redistribution, FII/DII negative handling

- [x] Task 4: Create `integrate_from_results()` convenience method (AC #8)
  - [x] 4.1: Accept typed result objects: `OBIGradientResult`, `EMAGradientResult`, `RSIResult`, `MACDResult`, `VWAPPullbackResult`, `FIIDIIAdjustmentResult`
  - [x] 4.2: Extract raw scores from each result object
  - [x] 4.3: Delegate to `integrate()` with extracted values
  - [x] 4.4: Tests: pass typed results, verify same output as raw values

- [x] Task 5: Create DB seed and migration (AC #6)
  - [x] 5.1: `database/seeds/dimension_weights_config.sql` — 6 weight params
  - [x] 5.2: `database/schemas/migrations/029_add_dimension_weights_config.sql` — idempotent INSERT

- [x] Task 6: Integration and regression tests
  - [x] 6.1: End-to-end test: construct all 6 result objects, call `integrate_from_results()`, verify weighted formula
  - [x] 6.2: Boundary tests: all zeroes, all max scores, mixed
  - [x] 6.3: Full regression pass

## Dev Notes

### Architecture Pattern
Follow the established **Config/Result/Engine** frozen dataclass pattern used throughout Epics 9–12:
- Module-level `_DEFAULT_*` constants
- `_DB_PARAM_MAP: dict[str, str]` and `_TYPE_MAP: dict[str, type]`
- `@dataclass(frozen=True)` for Config and Result
- `defaults()` and `from_database(session)` classmethods on Config
- Pure engine: receives data via parameters, no DB/WS access in engine methods

### Existing Dimension Scorers (Input Sources)

| Dimension | Source Engine | Result Class | Raw Score Range | Max |
|-----------|-------------|-------------|----------------|-----|
| Order Flow | `obi_gradient_scorer.py` | `OBIGradientResult` | `total_score` | 30 |
| EMA | `indicators/ema_gradient.py` | `EMAGradientResult` | `total_score` | 25 |
| RSI | `confidence_engine.py` | `ConfidenceResult` | `rsi_score` | 10 |
| MACD | `confidence_engine.py` | `ConfidenceResult` | `macd_score` | 10 |
| S/R+VWAP | `indicators/vwap_pullback_scorer.py` | `VWAPPullbackResult` | `total_score` | 15 |
| FII/DII | `fii_dii_adjustment.py` | `FIIDIIAdjustmentResult` | `adjustment_points` | [-5, +10] |

**Note on RSI/MACD:** Stories 13.2 and 13.3 will add dedicated gradient scorers with higher max ranges. For now, use the base scores from `ConfidenceResult` (max 10 each). The normalizer constants should be configurable to accommodate future upgrades.

### FII/DII Normalization
FII/DII has a signed range [-5, +10]. Normalize to 0–100 using linear mapping:
`normalized = ((adjustment_points - (-5)) / (10 - (-5))) * 100 = ((adjustment_points + 5) / 15) * 100`

### Weight Redistribution Algorithm
When dimensions are missing:
1. Sum the weights of available dimensions
2. Scale each available weight by `1.0 / sum_of_available_weights`
3. This ensures available weights always sum to 1.0

Example: If FII/DII is missing (weight=0.10), remaining weights sum to 0.90. Each weight is scaled by `1/0.90 ≈ 1.111`. So Order Flow becomes `0.30 * 1.111 = 0.333`, etc.

### File Organization
- **New engine:** `backend/core/dimension_integration_engine.py`
- **New seed:** `database/seeds/dimension_weights_config.sql`
- **New migration:** `database/schemas/migrations/029_add_dimension_weights_config.sql`
- **New tests:** `tests/test_dimension_integration_engine.py`

### Project Structure Notes

- Alignment with unified project structure: new engine follows `backend/core/{feature}_engine.py` pattern
- Config category: `dimension_weights` (consistent with existing categories: `obi`, `volume_delta`, `obi_scoring`, etc.)
- Import paths for result types: `from backend.core.obi_gradient_scorer import OBIGradientResult`, etc.

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Epic 13, Story 13.1]
- [Source: _bmad-output/planning-artifacts/architecture.md — Phase 10: 6-Dimension Confidence Engine]
- [Source: backend/core/confidence_engine.py — BaseConfidenceScorer, ConfidenceResult]
- [Source: backend/core/obi_gradient_scorer.py — OBIGradientResult (max 30)]
- [Source: backend/core/indicators/ema_gradient.py — EMAGradientResult (max 25)]
- [Source: backend/core/indicators/rsi_engine.py — RSIResult (calculation only)]
- [Source: backend/core/indicators/macd_engine.py — MACDResult (calculation only)]
- [Source: backend/core/indicators/vwap_pullback_scorer.py — VWAPPullbackResult (max 15)]
- [Source: backend/core/fii_dii_adjustment.py — FIIDIIAdjustmentResult (range -5 to +10)]
- [Source: database/schemas/system_config.sql — system_config table]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 35 tests pass (after review fixes)
- Full regression: 2599 passed, 2 skipped
- Migration numbered 029 (follows 028 from Story 12.5)
- 6-dimension weighted integration engine with normalization and weight redistribution

### Review Changes

- M1: Added zero-max guard in `_normalize` to prevent division by zero
- M2: Added `TestNegativeNonFIIDII` — verifies negative non-FII/DII scores clamp to 0
- L1: Added `TestNormalizerCoverage` — verifies all 6 dimensions have normalizer entries

### Change Log

- Created `backend/core/dimension_integration_engine.py` — DimensionWeightConfig, DimensionIntegrationResult, DimensionIntegrationEngine
- Created `database/seeds/dimension_weights_config.sql` — 6 weight params
- Created `database/schemas/migrations/029_add_dimension_weights_config.sql` — idempotent INSERT
- Created `tests/test_dimension_integration_engine.py` — 32 tests covering all 10 ACs

### File List

- `backend/core/dimension_integration_engine.py` (NEW)
- `database/seeds/dimension_weights_config.sql` (NEW)
- `database/schemas/migrations/029_add_dimension_weights_config.sql` (NEW)
- `tests/test_dimension_integration_engine.py` (NEW)
