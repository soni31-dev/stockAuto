# Story 2.2: Dual Candlestick Pattern Detection

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trading algorithm,
I want to detect two-candle patterns (Engulfing, Piercing, Dark Cloud),
so that I can capture stronger reversal signals.

## Acceptance Criteria

1. **Given** two consecutive completed candles
   **When** the pattern detection engine analyzes them
   **Then** it identifies Bullish Engulfing: current green candle's body fully engulfs prior red candle's body (current open ≤ prior close AND current close ≥ prior open)
   **And** Bullish Engulfing direction is LONG (bullish reversal)

2. **Given** two consecutive completed candles
   **When** the pattern detection engine analyzes them
   **Then** it identifies Bearish Engulfing: current red candle's body fully engulfs prior green candle's body (current open ≥ prior close AND current close ≤ prior open)
   **And** Bearish Engulfing direction is SHORT (bearish reversal)

3. **Given** two consecutive completed candles
   **When** the pattern detection engine analyzes them
   **Then** it identifies Piercing Pattern: prior candle is bearish, current candle opens below prior close, current candle closes above 50% into prior body
   **And** Piercing Pattern direction is LONG (bullish reversal)

4. **Given** two consecutive completed candles
   **When** the pattern detection engine analyzes them
   **Then** it identifies Dark Cloud Cover: prior candle is bullish, current candle opens above prior close, current candle closes below 50% into prior body
   **And** Dark Cloud Cover direction is SHORT (bearish reversal)

5. **Given** any detected dual-candle pattern
   **When** the detection result is returned
   **Then** each pattern includes: name, direction (LONG/SHORT), base confidence score (0-100), symbol, timeframe, and timestamp
   **And** dual-candle base confidence scores are +10 pts higher than equivalent single-candle patterns

6. **Given** two candles that do not match any dual pattern
   **When** the pattern detection engine analyzes them
   **Then** an empty list is returned (no false positives)

7. **Given** the pattern detector module
   **When** it processes two candles for dual patterns
   **Then** processing completes in <50ms per candle pair (well within the 2-second budget for 20 symbols)
   **And** the implementation is thread-safe for use by multi-timeframe scanning loops (Epic 3)

## Tasks / Subtasks

- [x] Extend `backend/core/pattern_detector.py` with dual-candle detection methods (AC: #1-6)
  - [x] Add dual-candle detection threshold constants (ENGULFING_CONFIDENCE, PIERCING_CONFIDENCE, DARK_CLOUD_CONFIDENCE)
  - [x] Implement `detect_dual_patterns(prev_candle: CandleData, curr_candle: CandleData) -> list[PatternResult]` method
  - [x] Implement `_is_bullish_engulfing(prev, curr) -> Optional[PatternResult]` with body engulfment check
  - [x] Implement `_is_bearish_engulfing(prev, curr) -> Optional[PatternResult]` with body engulfment check
  - [x] Implement `_is_piercing_pattern(prev, curr) -> Optional[PatternResult]` with 50% penetration check
  - [x] Implement `_is_dark_cloud_cover(prev, curr) -> Optional[PatternResult]` with 50% penetration check
  - [x] Add debug logging for dual pattern detection (consistent with existing single-pattern logging)
  - [x] All methods must be thread-safe (no shared mutable state)

- [x] Create `tests/test_dual_pattern_detector.py` with comprehensive tests (AC: #1-7)
  - [x] Fixture: textbook Bullish Engulfing candles → detected as LONG
  - [x] Fixture: textbook Bearish Engulfing candles → detected as SHORT
  - [x] Fixture: textbook Piercing Pattern candles → detected as LONG
  - [x] Fixture: textbook Dark Cloud Cover candles → detected as SHORT
  - [x] Test: candle pair matching NO dual patterns → empty list
  - [x] Test: two bullish candles → no engulfing (prior must be opposite color)
  - [x] Test: two bearish candles → no engulfing (prior must be opposite color)
  - [x] Test: Piercing Pattern where close is exactly at 50% of prior body → boundary test
  - [x] Test: Piercing Pattern where close is just below 50% → rejected
  - [x] Test: Dark Cloud Cover where close is exactly at 50% → boundary test
  - [x] Test: Dark Cloud Cover where close is just above 50% → rejected
  - [x] Test: Engulfing where bodies are exactly equal size → boundary test (should pass: engulfs means ≥/≤)
  - [x] Test: Engulfing where current body is slightly smaller → rejected
  - [x] Test: confidence scores are within 0-100 range and +10 over single-candle equivalents
  - [x] Test: PatternResult contains all required fields (name, direction, confidence, symbol, timeframe, timestamp)
  - [x] Test: symbol and timeframe propagated correctly from input candles
  - [x] Test: performance — detect_dual_patterns completes in <50ms
  - [x] Test: concurrent detection with ThreadPoolExecutor (thread safety)
  - [x] Test: zero-range candles (both prev and curr) → empty list, no crash

## Dev Notes

### Critical Architecture Requirements

**Technology Stack:**
- **Pattern Detection:** Pure-Python ratio-based detection (same approach as Story 2.1). TA-Lib CDL functions operate on numpy arrays, not individual candle pairs. Pure Python gives better control over thresholds and is more testable.
- **Data Processing:** Use `Decimal` for ALL price calculations (financial precision), NOT floats
- **Dataclasses:** Reuse existing `CandleData` and `PatternResult` from Story 2.1 (both are `@dataclass(frozen=True)`)
- **Thread Safety:** All detection methods must have NO shared mutable state — called from multiple timeframe threads (Epic 3)

**IMPORTANT Design Decision: Extend existing PatternDetector class**
- Add `detect_dual_patterns()` method to the EXISTING `PatternDetector` class in `pattern_detector.py`
- Do NOT create a separate class or file — architecture spec has a single `pattern_detector.py` module
- The scanner loop (Epic 3) will call `detect_single_patterns(candle)` and `detect_dual_patterns(prev, curr)` sequentially
- Reuse existing `Direction` enum, `CandleData`, `PatternResult` dataclasses — do NOT redefine them

**Dual-Candle Pattern Detection Logic:**

```python
# Bullish Engulfing
# Prior candle: bearish (close < open)
# Current candle: bullish (close > open)
# Current body engulfs prior body: curr_open <= prev_close AND curr_close >= prev_open

# Bearish Engulfing
# Prior candle: bullish (close > open)
# Current candle: bearish (close < open)
# Current body engulfs prior body: curr_open >= prev_close AND curr_close <= prev_open

# Piercing Pattern
# Prior candle: bearish (close < open)
# Current candle: bullish (close > open)
# Current opens below prior close: curr_open < prev_close
# Current closes above 50% of prior body: curr_close > prev_close + 0.5 * prev_body

# Dark Cloud Cover
# Prior candle: bullish (close > open)
# Current candle: bearish (close < open)
# Current opens above prior close: curr_open > prev_close
# Current closes below 50% into prior body: curr_close < prev_close - 0.5 * prev_body
```

**Base Confidence Scores (dual-candle patterns):**
- These are BASE scores that will be modified by the 6-dimension confidence engine (Epic 3, Story 3.5)
- Dual-candle patterns get +10 pts over single-candle patterns (per epics spec)
- Suggested base scores: Bullish Engulfing 65, Bearish Engulfing 65, Piercing Pattern 65, Dark Cloud Cover 65
- These values should be configurable constants, not hardcoded magic numbers

**API Design Rules (AR-6 from architecture.md):**
- All JSON fields: snake_case
- No API endpoint required for Story 2.2 — this is a core engine module, not an API route

### Existing Infrastructure (MUST integrate with)

1. **Pattern Detector** (`backend/core/pattern_detector.py`): Contains `Direction` enum, `CandleData` dataclass, `PatternResult` dataclass, `PatternDetector` class with `detect_single_patterns()`. Story 2.2 EXTENDS this file — add `detect_dual_patterns()` method to existing class.

2. **Logging** (`backend/utils/logging.py`): Structured JSON logging with `logging.getLogger(__name__)`. The existing `logger` in pattern_detector.py already has debug logging for single patterns — follow the same pattern for dual patterns.

3. **Configuration** (`backend/core/config.py`): Settings loaded from `config/.env`. Pattern detection thresholds should be MODULE-LEVEL CONSTANTS (same as Story 2.1 thresholds), not env vars. They can move to DB-backed config in a future story.

4. **Audit Log** (`backend/models/audit_log.py`): Has `pattern_detected` and `confidence_score` fields. Integration happens in the execution engine (future epic), not here.

### Patterns to Follow

1. **Same file, same class**: Add methods to existing `PatternDetector` class — do NOT create separate file
2. **Method signature**: `detect_dual_patterns(self, prev_candle: CandleData, curr_candle: CandleData) -> list[PatternResult]`
3. **Private detection methods**: `_is_bullish_engulfing(self, prev, curr) -> Optional[PatternResult]`
4. **Dispatch pattern**: Loop through detector functions like `detect_single_patterns` does
5. **Early return on validation**: Check for zero-range candles, same-color rejection for engulfing, etc.
6. **Debug logging**: Log candle pair being analyzed and patterns detected (consistent with single-pattern logging)
7. **Constants at module level**: `BULLISH_ENGULFING_CONFIDENCE = 65` etc.
8. **Decimal arithmetic**: Use `Decimal` for all price comparisons
9. **PatternResult reuse**: Use the existing frozen dataclass, same fields
10. **Test organization**: Class-based test suites per pattern type, `_candle()` helper reuse

### Patterns to AVOID

1. DO NOT create a new file for dual pattern detection — extend `pattern_detector.py`
2. DO NOT create a new class — add methods to existing `PatternDetector`
3. DO NOT redefine `CandleData`, `PatternResult`, or `Direction` — reuse from existing code
4. DO NOT create API endpoints — this is a core engine module
5. DO NOT create database models/tables — persistence is not in scope
6. DO NOT use float for price calculations — use Decimal
7. DO NOT store state in the PatternDetector instance — must be thread-safe
8. DO NOT hardcode confidence scores without named constants
9. DO NOT implement triple candle patterns — that's Story 2.3
10. DO NOT implement chart patterns — that's Story 2.4
11. DO NOT integrate with the confidence engine — that's Epic 3
12. DO NOT add WebSocket or real-time processing — that's Epic 3
13. DO NOT modify existing `detect_single_patterns()` method — only ADD new methods
14. DO NOT change existing threshold constants or confidence scores — only ADD new ones

### Scope Boundary

This story implements **dual-candle pattern detection logic** only:
- Bullish Engulfing, Bearish Engulfing, Piercing Pattern, Dark Cloud Cover detection from two consecutive OHLC candles
- New `detect_dual_patterns()` method on existing PatternDetector class
- Reuse existing CandleData, PatternResult, Direction data structures
- Pure detection logic with configurable thresholds
- Comprehensive unit tests in separate test file

**NOT in scope:** Single patterns (2.1 — done), triple patterns (2.3), chart patterns (2.4), fake breakouts (2.5), ORB prep (2.6), API endpoints, database persistence, confidence engine integration, WebSocket processing, real-time candle formation, multi-timeframe scanning, volume confirmation rules.

### Project Structure Notes

Files to modify:
```
backend/
├── core/
│   └── pattern_detector.py     (modify) - Add detect_dual_patterns() and 4 private detection methods
```

Files to create:
```
tests/
└── test_dual_pattern_detector.py    (new) - Comprehensive dual pattern detection tests
```

No other files need modification. The dual pattern detector extends the existing standalone module.

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Lines 512-526: Story 2.2 acceptance criteria, +10 pts confidence]
- [Source: _bmad-output/planning-artifacts/epics.md - Lines 492-494: Epic 2 overview]
- [Source: _bmad-output/planning-artifacts/epics.md - Lines 496-510: Story 2.1 for single-candle context]
- [Source: _bmad-output/planning-artifacts/epics.md - Lines 528-542: Story 2.3 for triple pattern context (+20 pts)]
- [Source: _bmad-output/planning-artifacts/architecture.md - Line 4017: pattern_detector.py file location]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 754-759: Threading rationale for pattern detection]
- [Source: _bmad-output/planning-artifacts/architecture.md - Line 175: AR-7 Concurrency model]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 2939-2965: Test patterns for pattern detection]
- [Source: _bmad-output/planning-artifacts/architecture.md - Line 191: NFR-P1 pattern detection <2s per symbol]
- [Source: backend/core/pattern_detector.py - Existing PatternDetector class, CandleData, PatternResult, Direction]
- [Source: tests/test_pattern_detector.py - Test patterns, _candle() helper, class-based organization]
- [Source: _bmad-output/implementation-artifacts/2-1-single-candlestick-pattern-detection.md - Story 2.1 completion notes and learnings]

## Dev Agent Record

### Implementation Plan

Red-Green-Refactor TDD approach:
1. Write 36 failing tests covering all 4 dual patterns, edge cases, boundary conditions, performance, thread safety
2. Extend PatternDetector with detect_dual_patterns() and 4 private detection methods using Decimal arithmetic
3. Verify all tests pass, run full regression suite (319 passed, 0 regressions)

### Debug Log

No issues encountered. Clean extension of existing PatternDetector class.

### Completion Notes

All 7 acceptance criteria met. 39 tests pass (36 original + 3 from code review). Pure-Python ratio-based detection extended for dual patterns. All detection methods are stateless (thread-safe). Detection completes in <1ms per candle pair (well under 50ms budget). Existing single-pattern tests unaffected — 37 still pass. Constants: BULLISH_ENGULFING_CONFIDENCE=65, BEARISH_ENGULFING_CONFIDENCE=65, PIERCING_PATTERN_CONFIDENCE=65, DARK_CLOUD_COVER_CONFIDENCE=65 (all +10 over single-candle base). PIERCING_PENETRATION_RATIO=0.5 for the 50% body penetration threshold.

### File List

- `backend/core/pattern_detector.py` (modified) - Added detect_dual_patterns(), _is_bullish_engulfing(), _is_bearish_engulfing(), _is_piercing_pattern(), _is_dark_cloud_cover(), dual confidence constants, PIERCING_PENETRATION_RATIO, unused param prefixing
- `tests/test_dual_pattern_detector.py` (new) - 39 unit tests covering all dual patterns, boundaries, edge cases, multi-match overlap, doji-as-prior, performance, thread safety

## Change Log

- 2026-03-08: Story created with comprehensive context from architecture, epics, and codebase analysis. Key decisions: extend existing PatternDetector class (not new file), pure-Python ratio-based detection, Decimal for precision, +10 pts confidence over single-candle, separate test file for dual patterns.
- 2026-03-08: Implementation complete. 36 new tests pass, 319 total tests pass (2 skipped). Extended PatternDetector with dual-candle detection. Status → review.
- 2026-03-08: Code review fixes applied. Added 3 tests: dual pattern overlap (engulfing+piercing, engulfing+dark cloud), doji-as-prior edge case. Fixed unused param naming with _ prefix, corrected docstring. 322 total tests pass. Status → done.
