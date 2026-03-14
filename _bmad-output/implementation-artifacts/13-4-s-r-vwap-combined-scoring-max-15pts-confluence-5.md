# Story 13.4: S/R + VWAP Combined Scoring (Max 15pts, Confluence +5)

Status: done

## Story

As a trading algorithm,
I want S/R and VWAP combined into a single 10%-weighted dimension scorer,
so that static and dynamic support/resistance are evaluated together with independent scoring and confluence bonus.

## Acceptance Criteria

1. **Given** price is within ±0.3% of any known S/R level, **When** the `SRVWAPCombinedScorer` evaluates, **Then** sr_score = 10 pts.

2. **Given** price is NOT within ±0.3% of any S/R level, **When** the scorer evaluates, **Then** sr_score = 0 pts.

3. **Given** price is within ±0.3% of VWAP, **When** the scorer evaluates, **Then** vwap_score = 10 pts.

4. **Given** price is NOT within ±0.3% of VWAP, **When** the scorer evaluates, **Then** vwap_score = 0 pts.

5. **Given** any S/R level is within ±0.5% of VWAP (alignment detected), **When** both sr_score > 0 and vwap_score > 0, **Then** confluence_score = +5 pts.

6. **Given** S/R and VWAP do NOT align (no S/R within ±0.5% of VWAP), **When** the scorer evaluates, **Then** confluence_score = 0 pts.

7. **Given** any combination of scores, **When** total is calculated, **Then** total_score = min(sr_score + vwap_score + confluence_score, 15).

8. **Given** `SRVWAPCombinedConfig` exists in `system_config` (category `sr_vwap_combined`), **When** config is loaded via `from_database(session)`, **Then** it reads scoring params (sr_tolerance_pct, vwap_tolerance_pct, confluence_tolerance_pct, sr_proximity_pts, vwap_proximity_pts, confluence_bonus_pts, max_score) — with frozen-dataclass defaults fallback.

9. **Given** VWAP is `None` and S/R levels are empty/None, **When** the scorer evaluates, **Then** it returns a zero-score result gracefully.

10. **Given** VWAP is `None` but S/R levels are available, **When** price is near an S/R level, **Then** sr_score = 10 pts (VWAP absence does not block S/R scoring).

11. **Given** S/R levels are empty but VWAP is available, **When** price is near VWAP, **Then** vwap_score = 10 pts (S/R absence does not block VWAP scoring).

12. **Given** an `SRVWAPCombinedResult` is produced, **When** it is returned, **Then** it contains: `symbol`, `timeframe`, `sr_score` (int 0-10), `vwap_score` (int 0-10), `confluence_score` (int 0-5), `total_score` (int 0-15), `price_near_sr` (bool), `price_near_vwap` (bool), `confluence_detected` (bool), `nearest_sr_level` (float|None), `vwap_value` (float|None), `current_price` (float|None).

13. **Given** the sr_vwap normalizer max is already 15 in `_NORMALIZERS`, **When** the `DimensionIntegrationEngine` is checked, **Then** the normalizer remains at max=15 (no change needed).

## Tasks / Subtasks

- [x] Task 1: Create `SRVWAPCombinedConfig` frozen dataclass (AC #8)
  - [x] 1.1: Module-level defaults: `_DEFAULT_SR_TOLERANCE_PCT=0.003`, `_DEFAULT_VWAP_TOLERANCE_PCT=0.003`, `_DEFAULT_CONFLUENCE_TOLERANCE_PCT=0.005`, `_DEFAULT_SR_PROXIMITY_PTS=10`, `_DEFAULT_VWAP_PROXIMITY_PTS=10`, `_DEFAULT_CONFLUENCE_BONUS_PTS=5`, `_DEFAULT_MAX_SCORE=15`
  - [x] 1.2: `_DB_PARAM_MAP` and `_TYPE_MAP` for all params (category: `sr_vwap_combined`)
  - [x] 1.3: `defaults()` and `from_database(session)` classmethods
  - [x] 1.4: Tests: defaults, frozen, DB load, invalid DB fallback, empty DB results

- [x] Task 2: Create `SRVWAPCombinedResult` frozen dataclass (AC #12)
  - [x] 2.1: Fields: `symbol`, `timeframe`, `sr_score` (int), `vwap_score` (int), `confluence_score` (int), `total_score` (int), `price_near_sr` (bool), `price_near_vwap` (bool), `confluence_detected` (bool), `nearest_sr_level` (float|None), `vwap_value` (float|None), `current_price` (float|None)
  - [x] 2.2: Tests: field access, frozen

- [x] Task 3: Create `SRVWAPCombinedScorer` engine (AC #1-7, #9-11)
  - [x] 3.1: Constructor accepts `SRVWAPCombinedConfig | None`
  - [x] 3.2: `score()` method accepting `symbol`, `timeframe`, `current_price: float | None`, `sr_levels: list[float] | None`, `vwap_value: float | None`
  - [x] 3.3: S/R proximity scoring: price within ±sr_tolerance_pct of any sr_level → sr_proximity_pts (10)
  - [x] 3.4: VWAP proximity scoring: price within ±vwap_tolerance_pct of VWAP → vwap_proximity_pts (10)
  - [x] 3.5: Confluence detection: any S/R level within ±confluence_tolerance_pct of VWAP, AND both sr_score > 0 and vwap_score > 0 → confluence_bonus_pts (5)
  - [x] 3.6: Total score capped at max_score (15)
  - [x] 3.7: Graceful handling of None inputs → zero result
  - [x] 3.8: Independent scoring: VWAP None doesn't block S/R, S/R empty doesn't block VWAP
  - [x] 3.9: Tests: each proximity condition, confluence bonus, no confluence, None inputs, independent scoring, boundary values, cap at 15

- [x] Task 4: Verify `DimensionIntegrationEngine` sr_vwap normalizer (AC #13)
  - [x] 4.1: Confirm `_NORMALIZERS["sr_vwap"]["max"]` is already 15 (no change needed)
  - [x] 4.2: Tests: verify normalization (15→100), verify normalizer unchanged

- [x] Task 5: Create DB seed and migration (AC #8)
  - [x] 5.1: `database/seeds/sr_vwap_combined_config.sql` — 7 scoring params
  - [x] 5.2: `database/schemas/migrations/032_add_sr_vwap_combined_config.sql` — idempotent INSERT

- [x] Task 6: Integration and regression tests
  - [x] 6.1: End-to-end: SRVWAPCombinedScorer → DimensionIntegrationEngine with total_score
  - [x] 6.2: Full regression pass

## Dev Notes

### Architecture Pattern
Follow the established **Config/Result/Engine** frozen dataclass pattern used by `rsi_gradient_scorer.py`, `macd_histogram_scorer.py`, and `vwap_pullback_scorer.py`. The `SRVWAPCombinedScorer` is a new standalone scorer that supersedes the existing `VWAPPullbackScorer` (Story 9.3) for the purpose of 6-dimension integration scoring. It does NOT modify or replace `VWAPPullbackScorer` — both can coexist.

### Key Improvement Over VWAPPullbackScorer
The existing `VWAPPullbackScorer` (Story 9.3) only scores VWAP pullback (10 pts) with S/R as a conditional bonus (only awarded IF pullback is detected). This means:
- Price near S/R but NOT near VWAP → 0 points (wrong — S/R is valuable alone)
- S/R confluence only evaluated after pullback

The new `SRVWAPCombinedScorer` fixes this by scoring S/R and VWAP independently:
- Price near S/R alone → 10 pts
- Price near VWAP alone → 10 pts
- Both present + aligned → 10 + 10 + 5 = 25, capped to 15
- Both present + not aligned → 10 + 10 = 20, capped to 15
- Only one present → 10 pts

### S/R + VWAP Combined Scoring Logic
```
Price near S/R zone (±0.3% tolerance)     → 10 pts (static support/resistance)
Price near VWAP (±0.3% tolerance)          → 10 pts (dynamic support/resistance)
S/R and VWAP aligned (±0.5% of each other) → +5 pts confluence bonus
Total capped at                            → 15 pts max
```

### S/R Proximity Detection
- For each level in `sr_levels`, calculate: `abs(current_price - sr_level) / sr_level`
- If any level has distance ≤ `sr_tolerance_pct` (0.003 = 0.3%) → price is near S/R
- Track the nearest matching level for the result
- Use `float` type for sr_levels (not `Decimal` — keep the scorer pure and simple). The caller can convert from Decimal as needed.

### VWAP Proximity Detection
- Calculate: `abs(current_price - vwap_value) / vwap_value`
- If distance ≤ `vwap_tolerance_pct` (0.003 = 0.3%) → price is near VWAP
- Guard against zero VWAP values

### Confluence Detection
- For each S/R level, calculate: `abs(sr_level - vwap_value) / vwap_value`
- If any S/R level has distance ≤ `confluence_tolerance_pct` (0.005 = 0.5%) → alignment detected
- Confluence bonus is ONLY awarded when BOTH `sr_score > 0` AND `vwap_score > 0` (both proximity conditions met)
- This prevents giving confluence bonus when price is far from both levels even though they align with each other

### Independent Scoring (AC #10, #11)
- If `vwap_value` is None but `sr_levels` has values → S/R can still score 10 pts
- If `sr_levels` is empty/None but `vwap_value` is available → VWAP can still score 10 pts
- Confluence can never be detected when either is missing (requires both)

### None/Edge Case Handling
- `current_price` is None → zero result (can't score without price)
- Both `vwap_value` is None AND `sr_levels` is empty/None → zero result
- Zero-value S/R levels should be skipped (avoid division by zero)
- Zero VWAP should be treated as None (avoid division by zero)

### Integration with DimensionIntegrationEngine
The `integrate_from_results()` method extracts `total_score` from `vwap_pullback_result` via `getattr(vwap_pullback_result, "total_score", None)`. Since it uses `getattr`, any object with `total_score` works. The caller can pass an `SRVWAPCombinedResult` instead of `VWAPPullbackResult` without changing the integration engine.

The normalizer `_NORMALIZERS["sr_vwap"]["max"]` is already 15, matching the max_score. No normalizer change needed.

### DB Config Category
Use category `sr_vwap_combined` (distinct from existing `vwap_pullback` category used by VWAPPullbackScorer). This allows both scorers to coexist with independent configuration.

### File Organization
- **New scorer:** `backend/core/indicators/sr_vwap_combined_scorer.py`
- **New seed:** `database/seeds/sr_vwap_combined_config.sql`
- **New migration:** `database/schemas/migrations/032_add_sr_vwap_combined_config.sql`
- **New tests:** `tests/test_sr_vwap_combined_scorer.py`
- **NOT modified:** `backend/core/dimension_integration_engine.py` (normalizer already correct)
- **NOT modified:** `backend/core/indicators/vwap_pullback_scorer.py` (existing scorer preserved)

### Project Structure Notes

- Placed in `backend/core/indicators/` alongside `vwap_pullback_scorer.py`, `rsi_gradient_scorer.py`, `macd_histogram_scorer.py`
- Follows same Config/Result/Scorer naming convention
- Does NOT modify existing `VWAPPullbackScorer` — new scorer is additive
- Database category: `sr_vwap_combined` (distinct from existing `vwap_pullback` category)

### Existing VWAPPullbackScorer Interface (for reference)
```python
class VWAPPullbackScorer:
    def score(self, symbol, timeframe, current_price: Decimal, vwap_value: float | None,
              sr_levels: list[Decimal] | None = None) -> VWAPPullbackResult

class VWAPPullbackResult:
    symbol: str
    timeframe: str
    is_pullback: bool
    pullback_score: int       # 0 or 10
    has_confluence: bool
    confluence_score: int     # 0 or 5
    total_score: int          # 0-15, capped
    price_distance_pct: float | None
    vwap_value: float | None
    matching_sr_level: Decimal | None
```

### Dimension Integration Engine Context
```python
_NORMALIZERS = {
    "order_flow": {"max": 30},
    "ema": {"max": 25},
    "rsi": {"max": 20},
    "macd": {"max": 20},
    "sr_vwap": {"max": 15},   # Already correct — no change needed
    "fii_dii": {"min": -5, "max": 10},
}
```

### Story 13.5 Forward Compatibility
Story 13.5 (Enhanced Volume Profile with Recency Weighting) will add a volume-based bonus (+5 pts for price near High-Volume Node). When that story is implemented, `_NORMALIZERS["sr_vwap"]["max"]` will need to increase from 15 to 20. That normalizer change belongs to Story 13.5, NOT this story.

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Epic 13, Story 13.4]
- [Source: backend/core/indicators/vwap_pullback_scorer.py — VWAPPullbackScorer, VWAPPullbackResult (existing scorer)]
- [Source: backend/core/indicators/rsi_gradient_scorer.py — RSIGradientScorer pattern reference]
- [Source: backend/core/indicators/macd_histogram_scorer.py — MACDHistogramScorer pattern reference]
- [Source: backend/core/dimension_integration_engine.py — _NORMALIZERS["sr_vwap"]["max"] = 15]
- [Source: database/seeds/vwap_pullback_config.sql — existing vwap_pullback category config]
- [Source: _bmad-output/implementation-artifacts/13-3-macd-histogram-acceleration-scoring.md — previous story learnings]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 35 tests pass for S/R+VWAP combined scorer
- All 35 integration engine tests pass (normalizer already correct at max=15)
- Full regression: 2700 passed, 2 skipped
- Migration numbered 032 (follows 031 from Story 13.3)
- S/R and VWAP scored independently (10 pts each) with confluence bonus (+5 pts)
- Total capped at 15 pts, matching existing normalizer
- Independent scoring: S/R works without VWAP and vice versa

### Review Fixes

- **M1**: Fixed `test_no_confluence_sr_vwap_far` — used correct test data where both sr_score and vwap_score > 0 but S/R-VWAP distance > 0.5%
- **M2**: Fixed `_zero_result` to apply same vwap_value zero-check (`vwap_value or None`) for consistency
- **M3**: Simplified redundant truthiness check to `vwap_value or None`

### Change Log

- Created `backend/core/indicators/sr_vwap_combined_scorer.py` — SRVWAPCombinedConfig, SRVWAPCombinedResult, SRVWAPCombinedScorer
- Created `database/seeds/sr_vwap_combined_config.sql` — 7 scoring params
- Created `database/schemas/migrations/032_add_sr_vwap_combined_config.sql` — idempotent INSERT
- Created `tests/test_sr_vwap_combined_scorer.py` — 35 tests covering all 13 ACs

### File List

- `backend/core/indicators/sr_vwap_combined_scorer.py` (NEW)
- `database/seeds/sr_vwap_combined_config.sql` (NEW)
- `database/schemas/migrations/032_add_sr_vwap_combined_config.sql` (NEW)
- `tests/test_sr_vwap_combined_scorer.py` (NEW)
