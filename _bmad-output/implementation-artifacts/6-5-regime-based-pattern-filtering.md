# Story 6.5: Regime-Based Pattern Filtering

Status: done

## Story

As a trading algorithm,
I want certain patterns filtered out based on market regime,
so that I only trade patterns suited to current market conditions and avoid false signals in incompatible regimes.

## Acceptance Criteria

1. **Given** each detected pattern, **when** the regime filter evaluates it, **then** patterns are classified with a `pattern_type` tag: `"reversal"`, `"continuation"`, `"breakout"`, or `"special"`. Classification is defined in a `PATTERN_TYPE_MAP` dict keyed by pattern name.

2. **Given** the regime is RANGING, **when** a pattern is detected, **then** only patterns tagged as types in `RANGING_ALLOWED_PATTERN_TYPES` (default: `["reversal"]`) are allowed. Patterns tagged `"continuation"` or `"breakout"` are blocked.

3. **Given** the regime is VOLATILE, **when** a pattern is detected, **then** only patterns with base confidence >= `VOLATILE_MIN_PATTERN_MODIFIER` (default: 10, interpreted as confidence >= base_line + modifier, i.e. confidence >= 70 when baseline is 60) are allowed. Low-reliability patterns are blocked.

4. **Given** the regime is TRENDING or NEUTRAL, **when** a pattern is detected, **then** all pattern types are allowed (no filtering applied).

5. **Given** a pattern is blocked by the regime filter, **when** the block is logged, **then** it logs reason `"REGIME_PATTERN_MISMATCH"` with details: pattern name, pattern type, regime, and the specific filter rule that blocked it (e.g., "Pattern type not allowed in RANGING regime" or "Pattern reliability too low for VOLATILE regime").

6. **Given** the filter configuration, **then** `ENABLE_PATTERN_FILTERING` (boolean, default: true), `RANGING_ALLOWED_PATTERN_TYPES` (string, default: "reversal"), and `VOLATILE_MIN_PATTERN_MODIFIER` (int, default: 10, range 5-15) are stored in `system_config` table with category `'pattern_filtering'`.

7. **Given** `ENABLE_PATTERN_FILTERING` is false, **when** any pattern is detected in any regime, **then** the filter allows all patterns through (filter is disabled). Disabling is logged.

8. **Given** a pattern has no classification in `PATTERN_TYPE_MAP` (unrecognized name), **when** the filter evaluates it, **then** the pattern is allowed through with a warning log: "Pattern not classified: {name}, allowing by default".

## Tasks / Subtasks

- [x] Task 1: Create PatternFilterConfig frozen dataclass with database loading (AC: #6, #7)
  - [x]1.1 Create `backend/core/pattern_filter.py` with module-level defaults: `DEFAULT_ENABLE_PATTERN_FILTERING = True`, `DEFAULT_RANGING_ALLOWED_TYPES = ["reversal"]`, `DEFAULT_VOLATILE_MIN_CONFIDENCE = 70` (baseline 60 + modifier 10)
  - [x]1.2 Add `PatternFilterConfig` frozen dataclass with fields: `enabled: bool`, `ranging_allowed_types: tuple[str, ...]`, `volatile_min_confidence: int`
  - [x]1.3 Add `defaults()` classmethod and `from_database(session)` classmethod loading from `system_config` WHERE category = 'pattern_filtering'
  - [x]1.4 Create `database/seeds/pattern_filter_config.sql` with 3 parameters
  - [x]1.5 Write unit tests for PatternFilterConfig (defaults, frozen, from_database success/error/partial/empty)

- [x] Task 2: Define pattern type classification map (AC: #1)
  - [x]2.1 Add `PATTERN_TYPE_MAP: dict[str, str]` mapping all existing pattern names to their type (`"reversal"`, `"continuation"`, `"breakout"`, `"special"`). See Dev Notes for full mapping.
  - [x]2.2 Add `get_pattern_type(pattern_name: str) -> str | None` helper that looks up the map, returns None for unrecognized patterns
  - [x]2.3 Write unit tests: known pattern lookups, all patterns covered, unrecognized pattern returns None

- [x] Task 3: Implement PatternFilterResult and RegimePatternFilter (AC: #2, #3, #4, #5, #7, #8)
  - [x]3.1 Add `PatternFilterResult` frozen dataclass with fields: `pattern_name: str`, `pattern_type: str | None`, `regime: str`, `allowed: bool`, `reason: str | None`
  - [x]3.2 Add `RegimePatternFilter.__init__(config: PatternFilterConfig | None = None)` with counter dict `_filter_stats: dict[str, int]` tracking blocks per regime
  - [x]3.3 Implement `evaluate(pattern: PatternResult | ChartPatternResult, regime: MarketRegime) -> PatternFilterResult` — core filtering logic:
    - If `config.enabled` is False → allow, reason=None
    - If regime is TRENDING or NEUTRAL → allow, reason=None
    - If regime is RANGING → check pattern_type in config.ranging_allowed_types
    - If regime is VOLATILE → check pattern.confidence >= config.volatile_min_confidence
    - If pattern_type is None (unrecognized) → allow with warning log
  - [x]3.4 Implement `evaluate_batch(patterns: list[PatternResult | ChartPatternResult], regime: MarketRegime) -> list[PatternFilterResult]`
  - [x]3.5 Add `get_filter_stats() -> dict[str, int]` returning counts per regime
  - [x]3.6 Add `reset_stats()` to clear counters
  - [x]3.7 Write unit tests for evaluate: RANGING blocks breakout, RANGING allows reversal, VOLATILE blocks low-confidence, VOLATILE allows high-confidence, TRENDING/NEUTRAL allow all, disabled filter allows all, unrecognized pattern allowed with warning, batch filtering, filter stats

- [x] Task 4: Verify all existing tests still pass (AC: all)
  - [x]4.1 Run full test suite — expect 1542 baseline + new filter tests, 0 failures

## Dev Notes

### Architecture & Patterns

- **File location**: `backend/core/pattern_filter.py` — a filtering/decision layer in `core/`, NOT in `indicators/`. Similar placement to `market_regime.py`.
- **No new ORM model**: This story doesn't need a database table. Filter blocking is logged via the existing audit trail system (`backend/utils/audit.py`). Filter stats are in-memory counters.
- **No dashboard integration**: Dashboard "Ignore Regime Filter" checkbox is Epic 14 scope. This story only implements the `ENABLE_PATTERN_FILTERING` config toggle.
- **No integration with trade entry logic**: This story creates the filter engine. The caller (future trade entry story) will invoke `evaluate()` when deciding whether to act on a pattern.

### Pattern Type Classification Map

Based on patterns in `backend/core/pattern_detector.py`:

```python
PATTERN_TYPE_MAP: dict[str, str] = {
    # Single-candle REVERSAL patterns
    "Hammer": "reversal",
    "Shooting Star": "reversal",
    "Doji": "reversal",
    "Marubozu": "continuation",  # strong momentum, continuation signal
    # Dual-candle REVERSAL patterns
    "Bullish Engulfing": "reversal",
    "Bearish Engulfing": "reversal",
    "Piercing Pattern": "reversal",
    "Dark Cloud Cover": "reversal",
    # Triple-candle REVERSAL patterns
    "Morning Star": "reversal",
    "Evening Star": "reversal",
    "Three White Soldiers": "continuation",  # strong directional, continuation
    "Three Black Crows": "continuation",  # strong directional, continuation
    # Chart REVERSAL patterns
    "Double Top": "reversal",
    "Double Bottom": "reversal",
    "Head & Shoulders": "reversal",
    # Chart BREAKOUT patterns
    "Triangle Breakout": "breakout",
    # SPECIAL patterns
    "Fake Breakout": "special",  # reversal-intent but special detection
}
```

**Rationale for key decisions**:
- **Marubozu → continuation**: Strong body with no shadows signals momentum continuation
- **Three White Soldiers / Three Black Crows → continuation**: Directional patterns
- **Fake Breakout → special**: PRD says special patterns always allowed; fake breakouts are reversal-intent but have unique detection logic
- **Epics say "Hammer, Shooting Star blocked in strong TRENDING"**: This is NOT implemented here. Epics specify ADX >35 for blocking reversals in trending, but PRD FR-2.5 says TRENDING allows all patterns. **Use PRD** — all patterns allowed in TRENDING. Strong-trending reversal filtering could be a future enhancement.

### Confidence Thresholds for VOLATILE Filter

PRD FR-2.5 AC#3: "block all patterns with base modifier < 10". The "base modifier" concept:
- Baseline confidence is ~60 (rough average of simple patterns)
- Modifier = confidence - baseline
- So "modifier >= 10" means confidence >= 70

Pattern confidence and VOLATILE eligibility (with default volatile_min_confidence=70):
| Pattern | Confidence | Allowed in VOLATILE? |
|---------|-----------|---------------------|
| Doji | 40 | NO |
| Hammer | 55 | NO |
| Shooting Star | 55 | NO |
| Marubozu | 60 | NO |
| Bullish Engulfing | 65 | NO |
| Bearish Engulfing | 65 | NO |
| Piercing Pattern | 65 | NO |
| Dark Cloud Cover | 65 | NO |
| Morning Star | 75 | YES |
| Evening Star | 75 | YES |
| Three White Soldiers | 75 | YES |
| Three Black Crows | 75 | YES |
| Double Top | 80 | YES |
| Double Bottom | 80 | YES |
| Head & Shoulders | 80 | YES |
| Triangle Breakout | 80 | YES |
| Fake Breakout | 85 | YES |

### Dependencies

- `MarketRegime` enum from `backend/core/market_regime.py` (Story 6.4)
- `PatternResult`, `ChartPatternResult` from `backend/core/pattern_detector.py` (Epic 2)
- Config pattern: `system_config` table with `from_database(session)` classmethod

### Previous Story Learnings (Story 6.4)

- Frozen dataclasses for config and result types
- `_DB_PARAM_MAP` for mapping DB parameter names to field names
- `from_database()` with try/except returning defaults on error
- Code review found: DEBUG-level logging should be WARNING for operational signals
- Use strict inequality for boundary checks (> not >=, < not <=) and test boundaries

### Test Baseline

- Current: 1542 tests collected
- Expected after: 1542 + ~30-40 new filter tests

### Key References

- PRD FR-2.5: Regime-Based Pattern Filtering — `_bmad-output/planning-artifacts/prd.md` lines 1726-1749
- Epics Story 6.5: `_bmad-output/planning-artifacts/epics.md` lines 1139-1153
- Market regime: `backend/core/market_regime.py` — `MarketRegime` enum
- Pattern detector: `backend/core/pattern_detector.py` — `PatternResult`, `ChartPatternResult`, pattern names and confidence values
- Confidence engine: `backend/core/confidence_engine.py` — existing `classify_pattern()` method
- Config pattern: `database/seeds/regime_config.sql` for seed file format reference

## Dev Agent Record

### Implementation Plan

- Task 1: PatternFilterConfig frozen dataclass with `enabled`, `ranging_allowed_types`, `volatile_min_confidence` fields. `from_database()` loads from system_config WHERE category = 'pattern_filtering'. Seed SQL with 3 parameters.
- Task 2: PATTERN_TYPE_MAP dict classifying all 17 patterns as reversal/continuation/breakout/special. `get_pattern_type()` helper returns None for unrecognized.
- Task 3: PatternFilterResult frozen dataclass + RegimePatternFilter with `evaluate()` (core filtering: disabled→allow, TRENDING/NEUTRAL→allow, unrecognized→warn+allow, RANGING→check type, VOLATILE→check confidence), `evaluate_batch()`, `get_filter_stats()`, `reset_stats()`.
- Task 4: Full regression verified.

### Debug Log

No issues encountered during implementation.

### Completion Notes

- All 4 tasks complete, all 8 ACs satisfied
- 75 new tests across 13 test classes covering config (5+6), pattern type map (20), filter result (3), RANGING filtering (7), VOLATILE filtering (9), TRENDING/NEUTRAL (7), disabled (2), unrecognized (2), batch (3), stats (4), logging (4), chart patterns (3)
- RANGING blocks continuation and breakout, allows reversal (configurable)
- VOLATILE blocks patterns with confidence < volatile_min_confidence (default 70)
- TRENDING and NEUTRAL allow all patterns
- Unrecognized patterns allowed with WARNING log
- Disabled filter logs pattern name when allowing through
- Filter stats track blocks per regime
- Full regression: 1615 passed, 2 skipped, 0 failed

## File List

- `backend/core/pattern_filter.py` (NEW) — Regime-based pattern filtering engine with config, PATTERN_TYPE_MAP, PatternFilterResult, RegimePatternFilter
- `database/seeds/pattern_filter_config.sql` (NEW) — 3 config parameters for system_config table
- `tests/test_pattern_filter.py` (NEW) — 75 tests across 13 test classes

## Change Log

- 2026-03-11: Story 6.5 implemented — regime-based pattern filtering with PATTERN_TYPE_MAP (17 patterns), RANGING type filtering, VOLATILE confidence filtering, batch evaluation, and filter statistics. 74 tests added, 0 regressions.
- 2026-03-11: Code review fixes — F1: added disabled filter logging (AC#7); F2: fixed test_disabled_filter_logs with real assertions; F3: changed DEFAULT_RANGING_ALLOWED_TYPES from mutable list to tuple; F4: renamed misleading test name; F5: added test_unknown_db_param_ignored; F6: removed unused import. 1 test added, 1615 passed.

## Code Review Findings & Fixes

| # | Severity | Finding | Fix |
|---|----------|---------|-----|
| F1 | HIGH | No log when filter is disabled (AC#7 says "Disabling is logged") | Added `logger.info("Pattern filter disabled, allowing %s")` |
| F2 | MEDIUM | `test_disabled_filter_logs` had zero assertions — placeholder test | Added assertions for "disabled" and pattern name in log |
| F3 | MEDIUM | `DEFAULT_RANGING_ALLOWED_TYPES` was mutable list, inconsistent with frozen dataclass pattern | Changed to `tuple[str, ...] = ("reversal",)` |
| F4 | MEDIUM | `test_volatile_boundary_exactly_at_default_threshold` misleading name (used custom threshold 75) | Renamed to `test_volatile_boundary_exactly_at_custom_threshold` |
| F5 | MEDIUM | No test for unknown DB parameter names being silently ignored | Added `test_unknown_db_param_ignored` |
| F6 | LOW | Unused import `patch` in test file | Removed |
