# Story 9.3: VWAP Pullback Detection with S/R Confluence Bonus

Status: done

## Story

As a trading algorithm,
I want +10 bonus points when price pulls back to VWAP, and +5 more if VWAP aligns with S/R,
so that high-probability mean-reversion entries are rewarded.

## Acceptance Criteria

1. **Given** current price and VWAP value are known, **When** the VWAP pullback scorer evaluates the signal, **Then** it awards **+10 pts** if price is within **±0.3%** of VWAP (pullback zone).

2. **Given** a pullback is detected (price within ±0.3% of VWAP), **When** the scorer checks S/R confluence, **Then** it awards **+5 pts bonus** if the VWAP level aligns with a known support/resistance zone within **±0.5% tolerance**.

3. **Given** no pullback is detected (price outside ±0.3% of VWAP), **When** the scorer evaluates, **Then** the total score is **0 pts** — the S/R confluence bonus is NOT awarded without a pullback.

4. **Given** S/R zones are provided as a list of price levels (from pivot points, previous day high/low, or swing highs/lows), **When** confluence is checked, **Then** the scorer tests if the VWAP value is within ±0.5% of **any** S/R level. Multiple matching S/R levels do NOT stack — the confluence bonus is awarded once (max +5 pts).

5. **Given** VWAP pullback config params exist in `system_config`, **When** the config is loaded, **Then** `VWAPPullbackConfig` reads: `vwap_pullback_tolerance_pct` (float, default 0.003), `vwap_sr_confluence_tolerance_pct` (float, default 0.005), `vwap_pullback_points` (int, default 10), `vwap_sr_confluence_bonus` (int, default 5), `vwap_pullback_max_score` (int, default 15) — all with frozen-dataclass defaults fallback.

6. **Given** the scorer calculates a result, **When** the result is returned, **Then** it is a `VWAPPullbackResult` frozen dataclass with: `symbol`, `timeframe`, `is_pullback`, `pullback_score`, `has_confluence`, `confluence_score`, `total_score`, `price_distance_pct`, `vwap_value`, `matching_sr_level` (Decimal | None).

7. **Given** VWAP data is unavailable (None), **When** the scorer evaluates, **Then** it returns `total_score=0`, `is_pullback=False`, `has_confluence=False`, `price_distance_pct=None` and logs a WARNING.

8. **Given** an empty S/R levels list is provided, **When** the scorer evaluates a pullback, **Then** the pullback score (+10) is still awarded but confluence bonus is 0.

9. **Given** the VWAP pullback score is capped at 15 pts total, **When** the total is calculated, **Then** `total_score = min(pullback_score + confluence_score, max_score)`.

## Tasks / Subtasks

- [x] Task 1: Create `VWAPPullbackConfig` frozen dataclass (AC: #5)
  - [x] 1.1 `VWAPPullbackConfig` with fields: `pullback_tolerance_pct`, `sr_confluence_tolerance_pct`, `pullback_points`, `sr_confluence_bonus`, `max_score`
  - [x] 1.2 `_VWAP_PB_DB_PARAM_MAP` dict mapping DB param names to class fields
  - [x] 1.3 `defaults()` classmethod, `from_database(session)` classmethod with per-param try/except
  - [x] 1.4 Module-level defaults: `_DEFAULT_PULLBACK_TOLERANCE_PCT = 0.003`, etc.
- [x] Task 2: Create `VWAPPullbackResult` frozen dataclass (AC: #6)
  - [x] 2.1 Fields: `symbol`, `timeframe`, `is_pullback`, `pullback_score`, `has_confluence`, `confluence_score`, `total_score`, `price_distance_pct`, `vwap_value`, `matching_sr_level`
  - [x] 2.2 `price_distance_pct` is `float | None` (None when VWAP unavailable)
  - [x] 2.3 `matching_sr_level` is `Decimal | None` (first matching S/R level, or None)
  - [x] 2.4 `vwap_value` is `float | None`
- [x] Task 3: Create `VWAPPullbackScorer` engine class (AC: #1, #2, #3, #4, #7, #8, #9)
  - [x] 3.1 `__init__(self, config: VWAPPullbackConfig | None = None)` storing config
  - [x] 3.2 `score(self, symbol: str, timeframe: str, current_price: Decimal, vwap_value: float | None, sr_levels: list[Decimal] | None = None) -> VWAPPullbackResult` — core method
  - [x] 3.3 Pullback detection: `abs(float(current_price) - vwap_value) / vwap_value <= config.pullback_tolerance_pct`
  - [x] 3.4 Confluence detection (only if pullback detected): `abs(vwap_value - float(sr_level)) / float(sr_level) <= config.sr_confluence_tolerance_pct` for any sr_level
  - [x] 3.5 Total score: `min(pullback_score + confluence_score, config.max_score)`
  - [x] 3.6 Null handling: vwap_value is None → return zero result with `price_distance_pct=None`
  - [x] 3.7 Logging: log pullback detection and confluence matches at INFO level
- [x] Task 4: Create database seed for config params (AC: #5)
  - [x] 4.1 `database/seeds/vwap_pullback_config.sql` — 5 config params with `ON CONFLICT DO NOTHING`
- [x] Task 5: Create database migration (AC: #5)
  - [x] 5.1 `database/schemas/migrations/012_add_vwap_pullback_config.sql` — idempotent INSERT (012 since 011 taken by ema_gradient)
- [x] Task 6: Create comprehensive tests in `tests/test_vwap_pullback_scorer.py` (all ACs)
  - [x] 6.1 Config tests: defaults, from_database, partial DB values, DB error fallback, frozen immutability
  - [x] 6.2 Pullback detection: price within ±0.3% of VWAP → 10 pts, price outside → 0 pts
  - [x] 6.3 Boundary tests: price at exactly ±0.3% threshold (inclusive)
  - [x] 6.4 Confluence tests: VWAP within ±0.5% of S/R level → +5, outside → 0
  - [x] 6.5 Multiple S/R levels: only first match stored, bonus awarded once (not stacked)
  - [x] 6.6 No pullback + S/R match: total = 0 (confluence only with pullback)
  - [x] 6.7 Pullback + no S/R levels: total = 10
  - [x] 6.8 Pullback + empty S/R list: total = 10
  - [x] 6.9 Full combo: pullback (10) + confluence (5) = 15
  - [x] 6.10 Score cap: total never exceeds max_score (15)
  - [x] 6.11 VWAP is None: total = 0, is_pullback=False, price_distance_pct=None
  - [x] 6.12 Custom config: non-default tolerance values work correctly
  - [x] 6.13 Result frozen immutability test
  - [x] 6.14 Decimal precision: price as Decimal, VWAP as float, tolerance works correctly

## Dev Notes

### Critical Architecture Constraints

- **File location**: `backend/core/indicators/vwap_pullback_scorer.py` — **NEW file**. Lives in `backend/core/indicators/` alongside `vwap_engine.py`. Separate file because this is a scoring engine (not VWAP calculation), following the pattern where `ema_engine.py` (calculation) and `ema_gradient.py` (scoring) are separate files.
- **Pure engine pattern**: `VWAPPullbackScorer.score()` receives current price (Decimal), VWAP value (float), and S/R levels (list[Decimal]). It does **NOT** query the database or call VWAPCalculator. The caller provides all inputs.
- **Frozen dataclasses**: ALL config and result types MUST use `@dataclass(frozen=True)`.
- **NOT integrated into confidence_engine.py in this story**: Story 9.3 creates the standalone pullback scorer. Integration into `BaseConfidenceScorer.calculate()` is done in Phase 10 (Epic 13, Story 13.4: S/R + VWAP Combined Scoring). For now, the scorer is a standalone module.
- **No caching needed**: Unlike `VWAPCalculator.calculate_for_symbol()` which caches expensive VWAP series computation, the pullback scorer does a simple percentage comparison. Caching would add complexity with no benefit.

### Dependency on Story 9.2 (VWAP SD Bands)

Story 9.3 consumes the VWAP value produced by `VWAPCalculator` (Story 6.2). It does **NOT** directly depend on Story 9.2's SD bands or `VWAPBandsResult`. However, in the orchestrator, the caller may use Story 9.2's `price_zone == "NEAR_VWAP"` as a pre-filter before calling this scorer. The scorer itself only needs the raw VWAP value and current price.

**Important**: The `vwap_value` parameter is a `float` (from `VWAPResult.vwap_value` or `VWAPBandsResult.vwap_value`), while `current_price` is a `Decimal` (from `CandleData.close`). The scorer must handle this type mismatch — convert Decimal to float for percentage calculation.

### S/R Levels — Where They Come From

The scorer receives S/R levels as `list[Decimal]`. It does **NOT** generate them. The caller (orchestrator) collects S/R levels from:

1. **Chart patterns** (already implemented): `ChartPatternResult.support_level` and `ChartPatternResult.resistance_level` from `backend/core/pattern_detector.py` (lines 65-66)
2. **Previous day high/low**: Available from daily candle data (`CandleData.high`, `CandleData.low`)
3. **Pivot points**: Standard pivot = `(prev_high + prev_low + prev_close) / 3` — can be computed by caller
4. **Swing highs/lows**: Not yet implemented in a dedicated module

For Story 9.3's scope, the scorer accepts whatever S/R levels the caller provides. It does NOT implement S/R zone discovery — that responsibility belongs to the caller or a future dedicated S/R module.

### Pullback Detection Logic

```python
def score(
    self,
    symbol: str,
    timeframe: str,
    current_price: Decimal,
    vwap_value: float | None,
    sr_levels: list[Decimal] | None = None,
) -> VWAPPullbackResult:
    """
    Logic:
    1. If vwap_value is None → return zero result
    2. Calculate price_distance_pct = |float(current_price) - vwap_value| / vwap_value
    3. If price_distance_pct <= pullback_tolerance_pct → pullback detected (+10)
    4. If pullback detected AND any sr_level within ±0.5% of vwap_value → confluence (+5)
    5. total_score = min(pullback_score + confluence_score, max_score)
    """
```

**Tolerance formula** (percentage-based, same as `VWAPCalculator.calculate_consistency`):
```python
# Pullback: |current_price - vwap| / vwap <= 0.003
price_distance_pct = abs(float(current_price) - vwap_value) / vwap_value

# Confluence: |vwap - sr_level| / sr_level <= 0.005
sr_distance_pct = abs(vwap_value - float(sr_level)) / float(sr_level)
```

### Config Loading Pattern (Follow Exactly)

```python
_VWAP_PB_DB_PARAM_MAP: dict[str, str] = {
    "vwap_pullback_tolerance_pct": "pullback_tolerance_pct",
    "vwap_sr_confluence_tolerance_pct": "sr_confluence_tolerance_pct",
    "vwap_pullback_points": "pullback_points",
    "vwap_sr_confluence_bonus": "sr_confluence_bonus",
    "vwap_pullback_max_score": "max_score",
}
```

Module-level defaults:
```python
_DEFAULT_PULLBACK_TOLERANCE_PCT = 0.003
_DEFAULT_SR_CONFLUENCE_TOLERANCE_PCT = 0.005
_DEFAULT_PULLBACK_POINTS = 10
_DEFAULT_SR_CONFLUENCE_BONUS = 5
_DEFAULT_MAX_SCORE = 15
```

Query should scope with: `WHERE category = 'vwap_pullback'` — separate from the base `'vwap'` category used in Story 6.2.

### Seed File Config Params

Category: `vwap_pullback` (separate from base `vwap` config)

```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('vwap_pullback_tolerance_pct', '0.003', 'float', 'vwap_pullback', 0.001, 0.010, '0.003', 'VWAP pullback zone width (±0.3% of VWAP)', TRUE),
    ('vwap_sr_confluence_tolerance_pct', '0.005', 'float', 'vwap_pullback', 0.002, 0.020, '0.005', 'S/R confluence tolerance (±0.5% of S/R level)', TRUE),
    ('vwap_pullback_points', '10', 'int', 'vwap_pullback', 0, 15, '10', 'Points awarded for VWAP pullback detection', TRUE),
    ('vwap_sr_confluence_bonus', '5', 'int', 'vwap_pullback', 0, 10, '5', 'Bonus points for S/R confluence with VWAP', TRUE),
    ('vwap_pullback_max_score', '15', 'int', 'vwap_pullback', 5, 25, '15', 'Maximum total VWAP pullback + confluence score', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Migration Numbering

Next migration is `011_add_vwap_pullback_config.sql` (after existing `010_create_fii_dii_bias_log.sql`). The migration should contain the same INSERT as the seed file — idempotent for production.

### Existing Code Context

**VWAPCalculator** (`backend/core/indicators/vwap_engine.py`):
- `calculate_vwap(candles) -> list[float]`: Cumulative VWAP per candle, daily reset
- `calculate_for_symbol(symbol, tf, candles) -> VWAPResult`: Cached, returns `vwap_value: float | None`
- Story 9.2 adds `calculate_bands_for_symbol() -> VWAPBandsResult` with `vwap_value`, `price_zone`

**ChartPatternResult** (`backend/core/pattern_detector.py:56-66`):
- `support_level: Decimal` — from detected chart patterns
- `resistance_level: Decimal` — from detected chart patterns
- These are the primary S/R level sources available today

**BaseConfidenceScorer** (`backend/core/confidence_engine.py`):
- Current scoring: pattern(0-40) + EMA(0-20) + volume(0-10) + RSI(0-10) + MACD(0-10) = max 90
- S/R+VWAP dimension (10% weight) added in Story 13.4
- **DO NOT modify `confidence_engine.py` in this story**

### Caller Integration Pattern (Phase 10)

The orchestrator will use the pullback scorer like:
```python
# After confidence calculation
confidence_result = scorer.calculate(pattern, ema, candles, rsi, macd, event_adj)

# Get VWAP value
vwap_result = vwap_calc.calculate_for_symbol(symbol, timeframe, candles)

# Collect S/R levels from chart patterns and other sources
sr_levels = [pattern.support_level, pattern.resistance_level]  # + pivot points, prev day H/L

# Score VWAP pullback
pullback_result = pullback_scorer.score(symbol, timeframe, current_price, vwap_result.vwap_value, sr_levels)

# Combine scores (Phase 10 integration)
final_score = min(confidence_result.total_score + pullback_result.total_score, 100)
```

### Testing Pattern

- **Use Decimal for prices**: `from decimal import Decimal` — all `current_price` and `sr_levels` values should be Decimal
- **Test tolerance boundaries**: exact boundary (0.3% distance) should be inclusive (≤ not <)
- **Test type handling**: Decimal price + float VWAP must work without errors
- **Test zero VWAP edge case**: If `vwap_value == 0.0`, division by zero must be handled (return zero result)
- **Test negative distance**: Price above and below VWAP both count as pullback (uses `abs()`)
- **Reuse test helper patterns** from `tests/test_vwap_engine.py` for CandleData creation if needed
- **Test baseline**: Current tests: ~2000 passed. All new tests must be additive.

### Edge Cases to Handle

1. **VWAP is 0.0**: Division by zero — return zero result, log warning
2. **S/R level is 0**: Division by zero in confluence check — skip that level
3. **Price exactly at VWAP**: `price_distance_pct = 0.0` → always a pullback (within tolerance)
4. **VWAP exactly at S/R level**: `sr_distance_pct = 0.0` → always confluence (within tolerance)
5. **Very large price distance**: No pullback, no confluence → total = 0
6. **Negative prices**: Should not occur for stock prices, no need to handle

### Project Structure Notes

- `backend/core/indicators/vwap_pullback_scorer.py` — NEW file. Contains `VWAPPullbackConfig`, `VWAPPullbackResult`, `VWAPPullbackScorer`
- `database/seeds/vwap_pullback_config.sql` — NEW file. 5 config params
- `database/schemas/migrations/011_add_vwap_pullback_config.sql` — NEW file. Idempotent seed insert
- `tests/test_vwap_pullback_scorer.py` — NEW file. Comprehensive test suite

No existing files should be modified (this is a self-contained new feature).

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 9 — Story 9.3]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-6.3 — VWAP Pullback Detection]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-10.4 — S/R + VWAP Combined (max 15pts, confluence +5)]
- [Source: _bmad-output/planning-artifacts/architecture.md#6-Dimension — S/R+VWAP 10% weight]
- [Source: backend/core/indicators/vwap_engine.py — VWAPCalculator and VWAPResult (Story 6.2)]
- [Source: backend/core/pattern_detector.py:56-66 — ChartPatternResult with support_level/resistance_level]
- [Source: backend/core/confidence_engine.py — existing confidence scoring pattern]
- [Source: _bmad-output/implementation-artifacts/9-2-vwap-with-1sd-and-2sd-bands.md — Story 9.2 spec (VWAP bands prerequisite)]
- [Source: _bmad-output/implementation-artifacts/9-1-ema-gradient-scoring-25-pts-max.md — Story 9.1 spec (indicator scoring pattern reference)]
- [Source: backend/core/fii_dii_adjustment.py — frozen dataclass + _DB_PARAM_MAP pattern reference]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
- Migration numbered 012 (not 011 as story originally specified) since 011 was taken by Story 9.1 ema_gradient

### Completion Notes List
- All 6 tasks implemented and verified
- 33 tests written: 7 config, 2 result, 6 pullback detection, 8 confluence, 2 score cap, 8 edge cases
- All 33 tests pass
- Full regression: 2097 passed, 2 skipped (pre-existing)
- Pure engine pattern: scorer receives data, does NOT query DB
- Frozen dataclasses for Config and Result
- from_database() with per-param try/except and fallback to defaults
- Code review fixes: exact confluence boundary test, caplog WARNING verification tests

### Change Log
- Created `backend/core/indicators/vwap_pullback_scorer.py` — VWAPPullbackConfig, VWAPPullbackResult, VWAPPullbackScorer
- Created `tests/test_vwap_pullback_scorer.py` — 33 comprehensive tests
- Created `database/seeds/vwap_pullback_config.sql` — 5 config params (category: vwap_pullback)
- Created `database/schemas/migrations/012_add_vwap_pullback_config.sql` — idempotent INSERT
- Code review: Fixed confluence boundary test to use exact 0.5% boundary (M1)
- Code review: Added caplog WARNING tests for VWAP None and zero (M2)

### File List
- `backend/core/indicators/vwap_pullback_scorer.py` (NEW)
- `tests/test_vwap_pullback_scorer.py` (NEW)
- `database/seeds/vwap_pullback_config.sql` (NEW)
- `database/schemas/migrations/012_add_vwap_pullback_config.sql` (NEW)
