# Story 13.5: Enhanced Volume Profile with Recency Weighting

Status: done

## Story

As a trading algorithm,
I want volume profile to use recency weighting and dynamic lookback,
so that recent volume concentrations matter more than old data and price near High-Volume Nodes adds +5 pts to the S/R+VWAP dimension.

## Acceptance Criteria

1. **Given** price-volume history for the last 20 days, **When** the `VolumeProfileScorer` builds the profile, **Then** it uses a configurable lookback window (default 20 days).

2. **Given** daily volume data, **When** recency weighting is applied, **Then** days 1-5 are weighted 2×, days 6-10 weighted 1.5×, days 11-20 weighted 1×.

3. **Given** recency-weighted volume aggregated by price level, **When** HVN identification runs, **Then** price levels with volume >150% of the weighted average are marked as High-Volume Nodes.

4. **Given** recency-weighted volume aggregated by price level, **When** LVN identification runs, **Then** price levels with volume <50% of the weighted average are marked as Low-Volume Nodes.

5. **Given** current price is within ±0.3% of any HVN level, **When** the scorer evaluates, **Then** hvn_bonus = 5 pts.

6. **Given** current price is NOT near any HVN level (or near LVN only), **When** the scorer evaluates, **Then** hvn_bonus = 0 pts.

7. **Given** `VolumeProfileConfig` exists in `system_config` (category `volume_profile`), **When** config is loaded via `from_database(session)`, **Then** it reads scoring params (lookback_days, recency_weight_recent, recency_weight_mid, recency_weight_old, hvn_threshold_pct, lvn_threshold_pct, hvn_bonus_pts, hvn_tolerance_pct) — with frozen-dataclass defaults fallback.

8. **Given** price-volume history is empty or None, **When** the scorer evaluates, **Then** it returns a zero-bonus result gracefully with `profile_available=False`.

9. **Given** a `VolumeProfileResult` is produced, **When** it is returned, **Then** it contains: `symbol`, `timeframe`, `hvn_levels` (list[float]), `lvn_levels` (list[float]), `hvn_bonus` (int 0-5), `price_near_hvn` (bool), `nearest_hvn_level` (float|None), `profile_available` (bool), `total_levels_analyzed` (int).

10. **Given** the S/R+VWAP dimension max is now 20 (15 from combined scorer + 5 HVN bonus), **When** the `DimensionIntegrationEngine` normalizer is checked, **Then** the sr_vwap normalizer max should be updated from 15 to 20 in `_NORMALIZERS`.

11. **Given** current price is None, **When** the scorer evaluates, **Then** it returns a zero-bonus result gracefully.

## Tasks / Subtasks

- [x] Task 1: Create `VolumeProfileConfig` frozen dataclass (AC #7)
  - [x] 1.1: Module-level defaults: `_DEFAULT_LOOKBACK_DAYS=20`, `_DEFAULT_RECENCY_WEIGHT_RECENT=2.0`, `_DEFAULT_RECENCY_WEIGHT_MID=1.5`, `_DEFAULT_RECENCY_WEIGHT_OLD=1.0`, `_DEFAULT_RECENT_DAYS=5`, `_DEFAULT_MID_DAYS=10`, `_DEFAULT_HVN_THRESHOLD_PCT=1.5`, `_DEFAULT_LVN_THRESHOLD_PCT=0.5`, `_DEFAULT_HVN_BONUS_PTS=5`, `_DEFAULT_HVN_TOLERANCE_PCT=0.003`
  - [x] 1.2: `_DB_PARAM_MAP` and `_TYPE_MAP` for all params (category: `volume_profile`)
  - [x] 1.3: `defaults()` and `from_database(session)` classmethods
  - [x] 1.4: Tests: defaults, frozen, DB load, invalid DB fallback, empty DB results

- [x] Task 2: Create `VolumeProfileResult` frozen dataclass (AC #9)
  - [x] 2.1: Fields: `symbol`, `timeframe`, `hvn_levels` (list[float]), `lvn_levels` (list[float]), `hvn_bonus` (int), `price_near_hvn` (bool), `nearest_hvn_level` (float|None), `profile_available` (bool), `total_levels_analyzed` (int)
  - [x] 2.2: Tests: field access, frozen

- [x] Task 3: Create `VolumeProfileScorer.build_profile()` method (AC #1-4)
  - [x] 3.1: Constructor accepts `VolumeProfileConfig | None`
  - [x] 3.2: `build_profile()` method accepting `price_volume_history: list[tuple[float, float, int]] | None` — each tuple is `(price_level, volume, day_age)` where day_age 0 = most recent
  - [x] 3.3: Apply recency weights: day_age 0-4 → recency_weight_recent (2×), day_age 5-9 → recency_weight_mid (1.5×), day_age ≥10 → recency_weight_old (1×)
  - [x] 3.4: Aggregate weighted volume by price_level
  - [x] 3.5: Calculate weighted average volume across all levels
  - [x] 3.6: Identify HVN: levels with weighted volume > hvn_threshold_pct × average (>150%)
  - [x] 3.7: Identify LVN: levels with weighted volume < lvn_threshold_pct × average (<50%)
  - [x] 3.8: Return `(hvn_levels, lvn_levels)` as sorted lists
  - [x] 3.9: Tests: recency weighting applied correctly, HVN/LVN identification, empty input, single level

- [x] Task 4: Create `VolumeProfileScorer.score()` method (AC #5, #6, #8, #11)
  - [x] 4.1: `score()` method accepting `symbol`, `timeframe`, `current_price: float | None`, `price_volume_history: list[tuple[float, float, int]] | None`
  - [x] 4.2: Build profile via `build_profile()`, then check HVN proximity
  - [x] 4.3: HVN proximity: current_price within ±hvn_tolerance_pct of any HVN → hvn_bonus_pts (5)
  - [x] 4.4: No HVN proximity → hvn_bonus = 0
  - [x] 4.5: Graceful handling of None/empty inputs → zero result with `profile_available=False`
  - [x] 4.6: Tests: HVN proximity scoring, no HVN proximity, None inputs, empty history

- [x] Task 5: Update `DimensionIntegrationEngine` sr_vwap normalizer (AC #10)
  - [x] 5.1: Update `_NORMALIZERS["sr_vwap"]["max"]` from 15 to 20
  - [x] 5.2: Update existing integration tests that depend on sr_vwap max=15
  - [x] 5.3: Tests: verify new normalization (20→100)

- [x] Task 6: Create DB seed and migration (AC #7)
  - [x] 6.1: `database/seeds/volume_profile_config.sql` — scoring params
  - [x] 6.2: `database/schemas/migrations/033_add_volume_profile_config.sql` — idempotent INSERT

- [x] Task 7: Integration and regression tests
  - [x] 7.1: End-to-end: VolumeProfileScorer → combined with SRVWAPCombinedScorer total_score → DimensionIntegrationEngine
  - [x] 7.2: Full regression pass

## Dev Notes

### Architecture Pattern
Follow the established **Config/Result/Engine** frozen dataclass pattern used by `rsi_gradient_scorer.py`, `macd_histogram_scorer.py`, and `sr_vwap_combined_scorer.py`. The `VolumeProfileScorer` is a new standalone scorer that produces an HVN bonus to be added to the S/R+VWAP dimension score.

### Volume Profile Scoring Flow
```
price_volume_history (raw input)
    ↓
VolumeProfileScorer.build_profile()
    ↓ apply recency weights (2×/1.5×/1×)
    ↓ aggregate by price level
    ↓ identify HVN (>150% avg) and LVN (<50% avg)
    ↓
VolumeProfileScorer.score()
    ↓ check current_price near HVN (±0.3%)
    ↓
VolumeProfileResult (hvn_bonus: 0 or 5)
    ↓
Caller combines: sr_vwap_total = SRVWAPCombinedResult.total_score + VolumeProfileResult.hvn_bonus
    ↓ max possible: 15 + 5 = 20
    ↓
DimensionIntegrationEngine.integrate(sr_vwap=sr_vwap_total)
    ↓ normalizer max=20 → normalize to 0-100
```

### Recency Weighting Logic
```python
def _get_recency_weight(self, day_age: int) -> float:
    if day_age < self.config.recent_days:       # 0-4
        return self.config.recency_weight_recent  # 2.0×
    elif day_age < self.config.mid_days:          # 5-9
        return self.config.recency_weight_mid     # 1.5×
    else:                                          # 10+
        return self.config.recency_weight_old      # 1.0×
```

### HVN/LVN Identification
```
weighted_volumes = {price_level: sum(volume * recency_weight)}
avg_volume = mean(weighted_volumes.values())
HVN = [level for level, vol in weighted_volumes.items() if vol > avg_volume * hvn_threshold_pct]
LVN = [level for level, vol in weighted_volumes.items() if vol < avg_volume * lvn_threshold_pct]
```

### Input Data Format
The scorer receives `price_volume_history: list[tuple[float, float, int]] | None`:
- Each tuple: `(price_level, volume, day_age)`
- `price_level`: The price bucket (e.g., 1000.0, 1000.5, 1001.0)
- `volume`: Volume traded at this price level on this day
- `day_age`: 0 = most recent day, 1 = yesterday, ..., 19 = oldest

The caller/orchestrator is responsible for:
- Bucketing raw candle prices into price levels
- Extracting volume per level per day from historical data
- Passing the structured data to the scorer

### HVN Proximity Scoring
- For each HVN level, calculate: `abs(current_price - hvn_level) / hvn_level`
- If any HVN has distance ≤ `hvn_tolerance_pct` (0.003 = 0.3%) → hvn_bonus = hvn_bonus_pts (5)
- Track the nearest matching HVN for the result
- LVN levels are identified but do NOT add bonus points (0 pts per AC #6)

### Integration with S/R+VWAP Dimension
The caller combines:
```python
sr_vwap_total = sr_vwap_combined_result.total_score + volume_profile_result.hvn_bonus
# sr_vwap_total: 0-20 (15 max from combined + 5 max from HVN)
engine.integrate(sr_vwap=sr_vwap_total)
```

### Normalizer Update (CRITICAL)
The `_NORMALIZERS["sr_vwap"]["max"]` must change from 15 to 20. This affects all integration tests using `sr_vwap=X` values:
- `test_weighted_formula` — `sr_vwap=12` (12/15=80%) → change to `sr_vwap=16` (16/20=80%)
- `test_final_score_capped` — `sr_vwap=15` → change to `sr_vwap=20`
- `test_one_missing_redistributes` — `sr_vwap=15` → change to `sr_vwap=20`
- `test_all_max` — `sr_vwap=15` → change to `sr_vwap=20`
- `test_mixed_scores` — `sr_vwap=7` (7/15≈46.7%) → change to `sr_vwap=9` (9/20=45%) or `sr_vwap=10` (10/20=50%) — choose value that preserves test intent
- Other tests using `sr_vwap=` values — verify proportional normalization preserved

Follow the same update pattern as Stories 13.2 (RSI 10→20) and 13.3 (MACD 10→20).

### Edge Cases
- Empty `price_volume_history` → `profile_available=False`, hvn_bonus=0
- None `price_volume_history` → same as empty
- `current_price` is None → zero result
- All volumes identical → no HVN or LVN (all at 100% of average)
- Single price level → that level IS the average, so no HVN (not >150%)
- Very few data points → profile may be unreliable but scorer still works

### File Organization
- **New scorer:** `backend/core/indicators/volume_profile_scorer.py`
- **New seed:** `database/seeds/volume_profile_config.sql`
- **New migration:** `database/schemas/migrations/033_add_volume_profile_config.sql`
- **New tests:** `tests/test_volume_profile_scorer.py`
- **Modified:** `backend/core/dimension_integration_engine.py` (normalizer update)
- **Modified:** `tests/test_dimension_integration_engine.py` (normalizer update)

### Project Structure Notes

- Placed in `backend/core/indicators/` alongside `sr_vwap_combined_scorer.py`, `rsi_gradient_scorer.py`, etc.
- Follows same Config/Result/Scorer naming convention
- Does NOT modify `sr_vwap_combined_scorer.py` — volume profile bonus is additive at the caller level
- Database category: `volume_profile` (new category)

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Epic 13, Story 13.5]
- [Source: backend/core/indicators/sr_vwap_combined_scorer.py — SRVWAPCombinedScorer (Story 13.4)]
- [Source: backend/core/indicators/rsi_gradient_scorer.py — RSIGradientScorer pattern reference]
- [Source: backend/core/dimension_integration_engine.py — _NORMALIZERS["sr_vwap"]["max"] currently 15]
- [Source: _bmad-output/implementation-artifacts/13-4-s-r-vwap-combined-scoring-max-15pts-confluence-5.md — previous story learnings]
- [Source: _bmad-output/implementation-artifacts/13-3-macd-histogram-acceleration-scoring.md — normalizer update pattern]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 30 tests pass for volume profile scorer (28 original + 2 boundary tests from review)
- All 35 integration engine tests pass (normalizer updated from 15 to 20)
- Updated 2 Story 13.4 tests (normalizer assertions updated from 15→20)
- Full regression: 2730 passed, 2 skipped
- Migration numbered 033 (follows 032 from Story 13.4)
- Recency-weighted volume profile with HVN/LVN identification
- HVN proximity bonus: +5 pts when price within ±0.3% of High-Volume Node
- Pure engine pattern: receives price-volume history via parameters, no DB access

### Review Fixes

- **M1**: Fixed `_score_hvn_proximity` to find truly nearest HVN (minimum distance) instead of first sorted match within tolerance
- **M2**: Added boundary tests for recency weight transitions (day_age=4→5, day_age=9→10)
- **M3**: Changed `test_mixed_scores` sr_vwap from 10 (50%) to 9 (45%) for closer proportional equivalence to original 7/15 (46.67%)

### File List

- `backend/core/indicators/volume_profile_scorer.py` (NEW)
- `tests/test_volume_profile_scorer.py` (NEW)
- `database/seeds/volume_profile_config.sql` (NEW)
- `database/schemas/migrations/033_add_volume_profile_config.sql` (NEW)
- `backend/core/dimension_integration_engine.py` (MODIFIED — sr_vwap normalizer max 15→20, docstring)
- `tests/test_dimension_integration_engine.py` (MODIFIED — sr_vwap values updated proportionally)
- `tests/test_sr_vwap_combined_scorer.py` (MODIFIED — normalizer assertions updated 15→20)
