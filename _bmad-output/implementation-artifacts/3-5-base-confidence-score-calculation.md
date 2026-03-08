# Story 3.5: Base Confidence Score Calculation

Status: done

## Story

As a trading algorithm,
I want a base confidence score combining pattern strength, EMA alignment, and volume,
so that I only trade high-quality setups.

## Acceptance Criteria

1. **Given** a pattern is detected with EMA and volume data, **when** the base confidence scorer evaluates it, **then** pattern type contributes 0-40 points (single=20, dual=30, triple=40).
2. **Given** a pattern is detected with EMA data, **when** the scorer evaluates EMA alignment, **then** price above both EMAs=20 points, mixed alignment=10, below both=0.
3. **Given** a pattern is detected with volume data, **when** the scorer evaluates volume, **then** volume >150% avg=10 points, >100% avg=5, <100% avg=0.
4. **Given** pattern, EMA, and volume scores are calculated, **when** summed, **then** total base confidence is max 70 points in Phase 0.3.
5. **Given** a calculated confidence score, **when** the result is returned, **then** a `trade_allowed` boolean is set to `False` if confidence <50 (threshold enforcement logic is Story 3.7, but the boolean flag is computed here).
6. **Given** scoring parameters are stored in the database, **when** the system loads configuration, **then** it reads from `system_config` with fallback to code defaults on DB error.

## Tasks / Subtasks

- [x] Task 1: Create `ConfidenceConfig` frozen dataclass (AC: #1, #2, #3, #6)
  - [x] 1.1: Define frozen dataclass with fields: `pattern_scores` (tuple of (str, int) for single/dual/triple/chart), `ema_scores` (tuple of (str, int) for both/mixed/none), `volume_thresholds` (tuple of (str, float|int) for high_pct/high_score/normal_pct/normal_score), `volume_avg_period` (int, default 20), `min_confidence` (int, default 50)
  - [x] 1.2: Add `defaults()` and `from_database(session)` classmethods (follow established pattern)
  - [x] 1.3: Add getter methods: `get_pattern_score(pattern_type: str) -> int`, `get_ema_score(alignment: str) -> int`
  - [x] 1.4: Write TDD tests for defaults, from_database with mock, DB error fallback, empty DB, partial DB, frozen immutability, getters for known/unknown types
- [x] Task 2: Create `ConfidenceResult` frozen dataclass (AC: #1, #2, #3, #4, #5)
  - [x] 2.1: Define frozen dataclass with fields: `symbol` (str), `timeframe` (str), `pattern_score` (int), `ema_score` (int), `volume_score` (int), `total_score` (int), `max_possible` (int), `trade_allowed` (bool), `pattern_name` (str), `pattern_type` (str)
  - [x] 2.2: Write TDD tests for creation with values, creation at threshold boundary, immutability
- [x] Task 3: Implement `BaseConfidenceScorer` class (AC: #1, #2, #3, #4, #5)
  - [x] 3.1: Create `__init__(self, config: ConfidenceConfig | None = None)`
  - [x] 3.2: Implement `classify_pattern(self, pattern: PatternResult | ChartPatternResult) -> str` — returns "single", "dual", "triple", or "chart" based on pattern confidence ranges (≤60=single, 61-69=dual, ≥70=triple/chart). `ChartPatternResult` always returns "chart".
  - [x] 3.3: Implement `score_pattern(self, pattern: PatternResult | ChartPatternResult) -> int` — maps classified type to score (single=20, dual=30, triple=40, chart=40)
  - [x] 3.4: Implement `score_ema_alignment(self, ema_result: EMAResult) -> int` — price_above_fast AND price_above_slow=20, either one=10, neither=0
  - [x] 3.5: Implement `score_volume(self, candles: list[CandleData], period: int | None = None) -> int` — calculate avg volume over last `period` candles (excluding current), compare current volume ratio: >150%=10, >100%=5, <100%=0. Returns 0 if insufficient data.
  - [x] 3.6: Implement `calculate(self, pattern: PatternResult | ChartPatternResult, ema_result: EMAResult | None, candles: list[CandleData]) -> ConfidenceResult` — orchestrates all 3 scorers, sums total, sets trade_allowed = total >= min_confidence
  - [x] 3.7: Implement `calculate_batch(self, entries: list[tuple[PatternResult | ChartPatternResult, EMAResult | None, list[CandleData]]]) -> list[ConfidenceResult]` — batch with per-entry error handling
  - [x] 3.8: Write TDD tests: pattern classification for each type, pattern scoring, EMA alignment all 3 cases, EMA with None result, volume scoring all 3 tiers, volume with insufficient data, full calculate with all components, calculate at threshold boundary (49 vs 50), calculate_batch with errors, max score = 70
- [x] Task 4: Create confidence config seed data (AC: #6)
  - [x] 4.1: Create seed file at `database/seeds/confidence_config.sql` with scoring parameters
- [x] Task 5: Run all tests and verify zero regressions (AC: #1-#6)
  - [x] 5.1: Run full test suite — all 582+ existing tests must pass (625 passed, 0 failed, 2 skipped)
  - [x] 5.2: Verify new tests pass (target: 25+ new tests) — 43 new tests passing

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/confidence_engine.py` — matches architecture doc (`backend/core/confidence_engine.py`). This is NOT in `indicators/` because confidence scoring is a higher-level orchestrator that consumes indicator outputs.
- **Follow established frozen dataclass pattern** from Stories 3.1-3.4:
  - `ConfidenceConfig` with `defaults()` + `from_database(session)` + `_DB_PARAM_MAP`
  - `ConfidenceResult` frozen dataclass for computed values
  - `BaseConfidenceScorer` class with optional config
- **Import existing types** — consume outputs from previous stories, do NOT recreate:
  - `from backend.core.pattern_detector import PatternResult, ChartPatternResult, CandleData`
  - `from backend.core.indicators.ema_engine import EMAResult`
- **Do NOT modify existing files** — PatternResult, CandleData, EMAResult are complete

### Scoring Formula

```
Base Confidence = Pattern Score + EMA Score + Volume Score

Pattern Score (0-40):
  - Single candlestick (PatternResult.confidence ≤ 60): 20 pts
  - Dual candlestick (PatternResult.confidence 61-69): 30 pts
  - Triple candlestick / Chart / Fake Breakout (PatternResult.confidence ≥ 70): 40 pts
  - ChartPatternResult (any): 40 pts

EMA Alignment Score (0-20):
  - price_above_fast=True AND price_above_slow=True: 20 pts
  - price_above_fast=True XOR price_above_slow=True: 10 pts
  - Both False (or EMAResult is None): 0 pts

Volume Score (0-10):
  - current_volume / avg_volume > 1.5: 10 pts
  - current_volume / avg_volume > 1.0: 5 pts
  - current_volume / avg_volume ≤ 1.0: 0 pts
  - Insufficient data (< volume_avg_period candles): 0 pts

Max Phase 0.3 Score: 70 pts
Trade Allowed Threshold: ≥ 50 pts
```

### Pattern Classification Logic

Classify pattern type using `PatternResult.confidence` value ranges (deterministic per pattern type in pattern_detector.py):

```python
def classify_pattern(self, pattern) -> str:
    if isinstance(pattern, ChartPatternResult):
        return "chart"
    if pattern.confidence <= 60:
        return "single"
    elif pattern.confidence <= 69:
        return "dual"
    else:
        return "triple"
```

Rationale: Pattern confidence values are assigned deterministically in `PatternDetector`:
- Single candlestick: 40-60 (Hammer=55, Doji=40, Marubozu=60, etc.)
- Dual candlestick: 65 (all types)
- Triple candlestick: 75 (all types)
- Chart patterns: 80 (all types, via ChartPatternResult)
- Fake breakout: 85

### Volume Calculation

```python
def score_volume(self, candles: list[CandleData], period: int | None = None) -> int:
    avg_period = period or self.config.volume_avg_period  # default 20
    if len(candles) < 2:  # Need at least current + 1 historical
        return 0
    current_volume = candles[-1].volume
    # Exclude current candle from average
    historical = candles[-(avg_period + 1):-1] if len(candles) > avg_period else candles[:-1]
    if not historical:
        return 0
    avg_volume = sum(c.volume for c in historical) / len(historical)
    if avg_volume <= 0:
        return 0
    ratio = current_volume / avg_volume
    if ratio > 1.5:
        return 10
    elif ratio > 1.0:
        return 5
    else:
        return 0
```

### Module-Level Constants

```python
DEFAULT_PATTERN_SCORES = (("single", 20), ("dual", 30), ("triple", 40), ("chart", 40))
DEFAULT_EMA_SCORES = (("both", 20), ("mixed", 10), ("none", 0))
DEFAULT_VOLUME_THRESHOLDS = (("high_pct", 1.5), ("high_score", 10), ("normal_pct", 1.0), ("normal_score", 5))
DEFAULT_VOLUME_AVG_PERIOD = 20
DEFAULT_MIN_CONFIDENCE = 50
MAX_BASE_SCORE = 70
```

### `_DB_PARAM_MAP` Pattern

```python
_DB_PARAM_MAP: dict[str, str] = {
    "confidence_pattern_single": "pattern_single",
    "confidence_pattern_dual": "pattern_dual",
    "confidence_pattern_triple": "pattern_triple",
    "confidence_pattern_chart": "pattern_chart",
    "confidence_ema_both": "ema_both",
    "confidence_ema_mixed": "ema_mixed",
    "confidence_volume_high_pct": "volume_high_pct",
    "confidence_volume_high_score": "volume_high_score",
    "confidence_volume_normal_pct": "volume_normal_pct",
    "confidence_volume_normal_score": "volume_normal_score",
    "confidence_volume_avg_period": "volume_avg_period",
    "confidence_min_threshold": "min_confidence",
}
```

### `from_database` Reconstruction

```
1. Start with default values for all fields
2. For each DB row matching _DB_PARAM_MAP:
   - Map parameter_name to field_name via _DB_PARAM_MAP
   - Group pattern_* scores, ema_* scores, volume_* thresholds
   - Cast to appropriate type (int for scores/periods, float for percentages)
3. Reconstruct tuples from grouped values
4. Return cls(pattern_scores=..., ema_scores=..., volume_thresholds=..., ...)
```

### Data Flow

```
TimeframeScanner output:
  ScanResult(timeframe, symbol, patterns=[PatternResult, ...], candles=[CandleData, ...])
    ↓
EMACalculator output (Story 3.4):
  EMAResult(symbol, timeframe, fast_ema, slow_ema, price_above_fast, price_above_slow)
    ↓
BaseConfidenceScorer.calculate(pattern, ema_result, candles):
  1. classify_pattern(pattern) → "single"/"dual"/"triple"/"chart"
  2. score_pattern(pattern) → 0-40
  3. score_ema_alignment(ema_result) → 0-20
  4. score_volume(candles) → 0-10
  5. total = pattern_score + ema_score + volume_score
  6. trade_allowed = total >= min_confidence
    ↓
ConfidenceResult(symbol, timeframe, pattern_score, ema_score, volume_score,
                 total_score, max_possible=70, trade_allowed, pattern_name, pattern_type)
    ↓
(Story 3.7 will use trade_allowed for enforcement + logging)
```

### Handling None EMAResult

When `ema_result` is `None` (no EMA data available), EMA alignment score = 0. This is a valid case — the scorer must handle it gracefully without error.

### Seed Data

Create `database/seeds/confidence_config.sql`:
```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('confidence_pattern_single', '20', 'int', 'confidence', 0, 50, '20', 'Score for single candlestick pattern', TRUE),
    ('confidence_pattern_dual', '30', 'int', 'confidence', 0, 50, '30', 'Score for dual candlestick pattern', TRUE),
    ('confidence_pattern_triple', '40', 'int', 'confidence', 0, 50, '40', 'Score for triple candlestick pattern', TRUE),
    ('confidence_pattern_chart', '40', 'int', 'confidence', 0, 50, '40', 'Score for chart pattern', TRUE),
    ('confidence_ema_both', '20', 'int', 'confidence', 0, 30, '20', 'Score when price above both EMAs', TRUE),
    ('confidence_ema_mixed', '10', 'int', 'confidence', 0, 30, '10', 'Score when price above one EMA', TRUE),
    ('confidence_volume_high_pct', '1.5', 'float', 'confidence', 1.0, 5.0, '1.5', 'Volume ratio threshold for high score', TRUE),
    ('confidence_volume_high_score', '10', 'int', 'confidence', 0, 20, '10', 'Score for high volume', TRUE),
    ('confidence_volume_normal_pct', '1.0', 'float', 'confidence', 0.5, 3.0, '1.0', 'Volume ratio threshold for normal score', TRUE),
    ('confidence_volume_normal_score', '5', 'int', 'confidence', 0, 20, '5', 'Score for normal volume', TRUE),
    ('confidence_volume_avg_period', '20', 'int', 'confidence', 5, 100, '20', 'Number of candles for volume average', TRUE),
    ('confidence_min_threshold', '50', 'int', 'confidence', 0, 100, '50', 'Minimum confidence to allow trade', TRUE)
ON CONFLICT (parameter_name) DO NOTHING;
```

### Testing Standards

- **Separate test file**: `tests/test_confidence_engine.py`
- **TDD approach**: Write tests first (RED), implement (GREEN), refactor
- **Test categories**:
  - ConfidenceConfig: defaults, from_database, DB error fallback, empty DB, partial DB, frozen immutability, get_pattern_score known/unknown, get_ema_score known/unknown
  - ConfidenceResult: creation with values, threshold boundary, immutability
  - **Pattern classification**:
    - Single candlestick (confidence=55) → "single"
    - Dual candlestick (confidence=65) → "dual"
    - Triple candlestick (confidence=75) → "triple"
    - ChartPatternResult → "chart"
    - Fake breakout (confidence=85) → "triple" (≥70 bucket)
  - **Pattern scoring**:
    - single → 20, dual → 30, triple → 40, chart → 40
  - **EMA alignment scoring**:
    - Both above → 20
    - One above → 10
    - Neither above → 0
    - None EMAResult → 0
  - **Volume scoring**:
    - >150% average → 10
    - >100% average → 5
    - ≤100% average → 0
    - Insufficient data → 0
    - Zero average volume → 0
  - **Full calculate**:
    - All dimensions contributing → correct total
    - Max score = 70 (40+20+10)
    - Threshold boundary: 49 → trade_allowed=False, 50 → trade_allowed=True
    - With None EMA → still works (EMA score=0)
  - **Batch**:
    - Multiple entries → correct results
    - Error in one entry doesn't crash others
    - Empty input → empty list
- **Use real `PatternResult` and `CandleData`** from `pattern_detector` — construct with Decimal prices
- **Use real `EMAResult`** from `ema_engine`
- **pytest.raises for immutability**
- **All 582 existing tests must pass** after implementation

### What NOT To Do

- Do NOT install TA-Lib or add it to requirements.txt (not needed for confidence scoring)
- Do NOT modify `PatternResult`, `ChartPatternResult`, or `CandleData` in `pattern_detector.py`
- Do NOT modify `EMAResult` or `EMACalculator` in `ema_engine.py`
- Do NOT modify existing files in `backend/core/execution/` — those are complete
- Do NOT implement RSI or MACD scoring (Story 3.6 scope)
- Do NOT implement threshold enforcement with order blocking/logging (Story 3.7 scope)
- Do NOT implement the full 6-dimension `ConfidenceEngine` from architecture — that's Epic 13 scope
- Do NOT create database models/tables for confidence_scores — that's future scope
- Do NOT scale scores to 0-100 range — keep raw 0-70 for Phase 0.3
- Do NOT add `pattern_type` field to PatternResult — classify via confidence value ranges instead
- Do NOT use pandas for volume average — pure Python `sum()/len()` is sufficient

### Project Structure Notes

- `backend/core/confidence_engine.py` — New file (config + scorer + result dataclasses)
- `database/seeds/confidence_config.sql` — New file (12 config parameters)
- `tests/test_confidence_engine.py` — New file (all tests)
- No modifications to existing files required

### Previous Story Intelligence (Stories 3.1-3.4)

Key learnings to apply:
- **Frozen dataclass config pattern proven** across 4 stories — `defaults()` + `from_database(session)` with `_DB_PARAM_MAP`
- **from_database must handle errors** — try/except with logger.warning, return defaults on failure
- **Module-level constants must match seed values** — prevents drift between code and DB
- **Per-item error handling** — wrap per-entry operations in try/except in batch methods
- **Unused imports cause code review issues** — only import what you actually use
- **Category naming is singular** — `exit_window`, `timeframe_priority`, `scanner`, `ema`, `confidence`
- **get_X() methods return zero/default for unknown** — `get_priority()` returns 0, `get_window_minutes()` returns 0, `get_periods()` returns (0,0)
- **Test helpers at module level** — `_make_*` functions for reusable test data
- **from_database preserves default ordering** — not alphabetical sorting (Story 3.4 fix)
- **Guard against edge cases** — period<=0, empty lists, None values (Story 3.4 fix)
- **All existing tests must pass** (current count: 582)

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Epic 3, Story 3.5]
- [Source: _bmad-output/planning-artifacts/architecture.md - Confidence Engine, Indicator Cache, Technical Stack]
- [Source: _bmad-output/implementation-artifacts/3-4-timeframe-specific-ema-configuration.md - EMAResult dataclass, Dev learnings]
- [Source: backend/core/indicators/ema_engine.py - EMAResult with price_above_fast/slow booleans]
- [Source: backend/core/pattern_detector.py - PatternResult, ChartPatternResult, CandleData, confidence value ranges]
- [Source: backend/core/timeframe_scanner.py - ScanResult data flow]

## Change Log

- 2026-03-08: Initial TDD implementation of base confidence score calculation (43 tests)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed from_database field ordering bug: `volume_avg_period` field matched `volume_` prefix before specific field check — reordered conditionals to check exact fields first

### Completion Notes List

- ConfidenceConfig frozen dataclass with pattern_scores, ema_scores, volume_thresholds, volume_avg_period, min_confidence + defaults() + from_database(session) classmethods
- from_database handles DB errors gracefully with fallback to defaults, uses _DB_PARAM_MAP for parameter mapping
- from_database preserves default ordering for tuple reconstruction (learned from Story 3.4)
- Specific field checks (volume_avg_period, min_confidence) evaluated before prefix-based checks to avoid false matches
- get_pattern_score() returns score for known types (single=20, dual=30, triple=40, chart=40), 0 for unknown
- get_ema_score() returns score for known alignments (both=20, mixed=10, none=0), 0 for unknown
- ConfidenceResult frozen dataclass with symbol, timeframe, pattern/ema/volume scores, total, max_possible, trade_allowed, pattern_name, pattern_type
- BaseConfidenceScorer with classify_pattern using PatternResult.confidence ranges (≤60=single, 61-69=dual, ≥70=triple) and isinstance check for ChartPatternResult→"chart"
- score_volume excludes current candle from average, handles insufficient data and zero average gracefully
- calculate orchestrates all 3 scorers, sums total, sets trade_allowed = total >= min_confidence
- calculate_batch with per-entry error handling (try/except + logger.warning)
- 12 seed parameters in system_config with ON CONFLICT DO NOTHING (category: confidence)
- 43 new tests covering all 6 ACs: config defaults/DB/error/partial, result creation/immutability, pattern classification all types, pattern scoring, EMA alignment all cases including None, volume scoring all tiers including edge cases, full calculate with threshold boundaries (49 vs 50), batch with errors
- Full suite: 625 passed, 0 failed, 2 skipped — zero regressions

### File List

- backend/core/confidence_engine.py (new)
- database/seeds/confidence_config.sql (new)
- tests/test_confidence_engine.py (new)
