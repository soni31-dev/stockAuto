# Story 2.3: Triple Candlestick Pattern Detection

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trading algorithm,
I want to detect three-candle patterns (Morning Star, Evening Star, Three White Soldiers, Three Black Crows),
so that I can identify the strongest reversal and trend signals.

## Acceptance Criteria

1. **Given** three consecutive completed candles
   **When** the pattern detection engine analyzes them
   **Then** it identifies Morning Star: first candle bearish (strong body), second candle has small body (doji-like), third candle bullish that closes above 50% into first candle's body
   **And** Morning Star direction is LONG (bullish reversal)

2. **Given** three consecutive completed candles
   **When** the pattern detection engine analyzes them
   **Then** it identifies Evening Star: first candle bullish (strong body), second candle has small body (doji-like), third candle bearish that closes below 50% into first candle's body
   **And** Evening Star direction is SHORT (bearish reversal)

3. **Given** three consecutive completed candles
   **When** the pattern detection engine analyzes them
   **Then** it identifies Three White Soldiers: 3 consecutive strong bullish candles, each opening within the prior candle's body and closing progressively higher
   **And** Three White Soldiers direction is LONG (bullish trend)

4. **Given** three consecutive completed candles
   **When** the pattern detection engine analyzes them
   **Then** it identifies Three Black Crows: 3 consecutive strong bearish candles, each opening within the prior candle's body and closing progressively lower
   **And** Three Black Crows direction is SHORT (bearish trend)

5. **Given** any detected triple-candle pattern
   **When** the detection result is returned
   **Then** each pattern includes: name, direction (LONG/SHORT), base confidence score (0-100), symbol, timeframe, and timestamp
   **And** triple-candle base confidence scores are +20 pts higher than equivalent single-candle patterns

6. **Given** three candles that do not match any triple pattern
   **When** the pattern detection engine analyzes them
   **Then** an empty list is returned (no false positives)

7. **Given** the pattern detector module
   **When** it processes three candles for triple patterns
   **Then** processing completes in <50ms per candle triplet (well within the 2-second budget for 20 symbols)
   **And** the implementation is thread-safe for use by multi-timeframe scanning loops (Epic 3)

## Tasks / Subtasks

- [x] Extend `backend/core/pattern_detector.py` with triple-candle detection methods (AC: #1-6)
  - [x] Add triple-candle confidence constants (MORNING_STAR_CONFIDENCE, EVENING_STAR_CONFIDENCE, THREE_WHITE_SOLDIERS_CONFIDENCE, THREE_BLACK_CROWS_CONFIDENCE)
  - [x] Add triple-candle detection threshold constants (STAR_SMALL_BODY_RATIO, SOLDIERS_MIN_BODY_RATIO, STAR_PENETRATION_RATIO)
  - [x] Implement `detect_triple_patterns(first: CandleData, second: CandleData, third: CandleData) -> list[PatternResult]` method
  - [x] Implement `_is_morning_star(first, second, third) -> Optional[PatternResult]`
  - [x] Implement `_is_evening_star(first, second, third) -> Optional[PatternResult]`
  - [x] Implement `_is_three_white_soldiers(first, second, third) -> Optional[PatternResult]`
  - [x] Implement `_is_three_black_crows(first, second, third) -> Optional[PatternResult]`
  - [x] Add debug logging for triple pattern detection (consistent with existing logging)
  - [x] All methods must be thread-safe (no shared mutable state)

- [x] Create `tests/test_triple_pattern_detector.py` with comprehensive tests (AC: #1-7)
  - [x] Fixture: textbook Morning Star candles → detected as LONG
  - [x] Fixture: textbook Evening Star candles → detected as SHORT
  - [x] Fixture: textbook Three White Soldiers candles → detected as LONG
  - [x] Fixture: textbook Three Black Crows candles → detected as SHORT
  - [x] Test: Morning Star where third candle closes exactly at 50% of first body → boundary
  - [x] Test: Morning Star where third candle closes just below 50% → rejected
  - [x] Test: Evening Star where third candle closes exactly at 50% of first body → boundary
  - [x] Test: Evening Star where third candle closes just above 50% → rejected
  - [x] Test: Morning Star with second candle body too large → rejected (not doji-like)
  - [x] Test: Three White Soldiers where a candle opens outside prior body → rejected
  - [x] Test: Three White Soldiers where closes are not progressively higher → rejected
  - [x] Test: candle triplet matching NO triple patterns → empty list
  - [x] Test: confidence scores are within 0-100 range and +20 over single-candle equivalents
  - [x] Test: PatternResult contains all required fields (name, direction, confidence, symbol, timeframe, timestamp)
  - [x] Test: symbol and timeframe propagated correctly from input candles
  - [x] Test: performance — detect_triple_patterns completes in <50ms
  - [x] Test: concurrent detection with ThreadPoolExecutor (thread safety)
  - [x] Test: all zero-range candles → empty list, no crash

## Dev Notes

### Critical Architecture Requirements

**Technology Stack:**
- **Pattern Detection:** Pure-Python ratio-based detection (same approach as Stories 2.1/2.2). No TA-Lib dependency.
- **Data Processing:** Use `Decimal` for ALL price calculations (financial precision), NOT floats
- **Dataclasses:** Reuse existing `CandleData` and `PatternResult` from Story 2.1 (both are `@dataclass(frozen=True)`)
- **Thread Safety:** All detection methods must have NO shared mutable state — called from multiple timeframe threads (Epic 3)

**IMPORTANT Design Decision: Extend existing PatternDetector class**
- Add `detect_triple_patterns()` method to the EXISTING `PatternDetector` class in `pattern_detector.py`
- Do NOT create a separate class or file — architecture spec has a single `pattern_detector.py` module
- The scanner loop (Epic 3) will call `detect_single_patterns(candle)`, `detect_dual_patterns(prev, curr)`, and `detect_triple_patterns(first, second, third)` sequentially
- Reuse existing `Direction` enum, `CandleData`, `PatternResult` dataclasses — do NOT redefine them

**Triple-Candle Pattern Detection Logic:**

```python
# Morning Star (Bullish Reversal)
# 1st candle: bearish (close < open) with strong body
# 2nd candle: small body (≤30% of its own range) — doji-like indecision
# 3rd candle: bullish (close > open) that closes above 50% into 1st candle's body
# 3rd candle close >= first_close + 0.5 * first_body

# Evening Star (Bearish Reversal)
# 1st candle: bullish (close > open) with strong body
# 2nd candle: small body (≤30% of its own range) — doji-like indecision
# 3rd candle: bearish (close < open) that closes below 50% into 1st candle's body
# 3rd candle close <= first_close - 0.5 * first_body

# Three White Soldiers (Bullish Trend)
# All 3 candles: bullish (close > open)
# Each candle: strong body (≥50% of its own range)
# Each candle opens within prior candle's body: prev_open <= curr_open <= prev_close
# Closes progressively higher: first_close < second_close < third_close

# Three Black Crows (Bearish Trend)
# All 3 candles: bearish (close < open)
# Each candle: strong body (≥50% of its own range)
# Each candle opens within prior candle's body: prev_close <= curr_open <= prev_open
# Closes progressively lower: first_close > second_close > third_close
```

**Detection Threshold Constants:**
```python
# Morning Star / Evening Star
STAR_SMALL_BODY_RATIO = Decimal("0.30")    # 2nd candle body ≤ 30% of its range
STAR_PENETRATION_RATIO = Decimal("0.5")     # 3rd candle penetrates 50% into 1st body

# Three White Soldiers / Three Black Crows
SOLDIERS_MIN_BODY_RATIO = Decimal("0.50")   # Each candle body ≥ 50% of its range
```

**Base Confidence Scores (triple-candle patterns):**
- These are BASE scores that will be modified by the 6-dimension confidence engine (Epic 3, Story 3.5)
- Triple-candle patterns get +20 pts over single-candle patterns (per epics spec)
- Suggested base scores: Morning Star 75, Evening Star 75, Three White Soldiers 75, Three Black Crows 75
- These values should be configurable constants, not hardcoded magic numbers

### Existing Infrastructure (MUST integrate with)

1. **Pattern Detector** (`backend/core/pattern_detector.py`): Contains `Direction` enum, `CandleData` dataclass, `PatternResult` dataclass, `PatternDetector` class with `detect_single_patterns()` and `detect_dual_patterns()`. Story 2.3 EXTENDS this file — add `detect_triple_patterns()` method.

2. **Existing Constants:** Single-candle: HAMMER=55, SHOOTING_STAR=55, DOJI=40, MARUBOZU=60. Dual-candle: all at 65. Thresholds: SMALL_BODY_MAX_RATIO=0.30, DOJI_TOLERANCE=0.001, MARUBOZU_BODY_MIN_RATIO=0.90, PIERCING_PENETRATION_RATIO=0.5.

3. **Logging** (`backend/utils/logging.py`): Structured JSON logging. The existing `logger` in pattern_detector.py has debug logging for single and dual patterns — follow the same pattern.

4. **Dispatch Pattern:** Both `detect_single_patterns` and `detect_dual_patterns` loop through a tuple of private detector functions. Follow the same pattern for `detect_triple_patterns`.

### Patterns to Follow

1. **Same file, same class**: Add methods to existing `PatternDetector` class
2. **Method signature**: `detect_triple_patterns(self, first: CandleData, second: CandleData, third: CandleData) -> list[PatternResult]`
3. **Private detection methods**: `_is_morning_star(self, first, second, third, ...) -> Optional[PatternResult]`
4. **Dispatch pattern**: Loop through detector functions like `detect_single_patterns` and `detect_dual_patterns` do
5. **Pre-compute shared values**: Calculate bodies/ranges upfront in the public method, pass to private methods
6. **Unused params prefix**: Use `_` prefix for parameters needed for uniform dispatch signature but not used (learned from Story 2.2 review)
7. **Debug logging**: Log candle triplet analysis and patterns detected
8. **Constants at module level**: `MORNING_STAR_CONFIDENCE = 75` etc.
9. **Decimal arithmetic**: Use `Decimal` for all price comparisons
10. **Test organization**: Class-based test suites per pattern type, `_candle()` helper reuse

### Patterns to AVOID

1. DO NOT create a new file for triple pattern detection — extend `pattern_detector.py`
2. DO NOT create a new class — add methods to existing `PatternDetector`
3. DO NOT redefine `CandleData`, `PatternResult`, or `Direction` — reuse from existing code
4. DO NOT create API endpoints — this is a core engine module
5. DO NOT create database models/tables — persistence is not in scope
6. DO NOT use float for price calculations — use Decimal
7. DO NOT store state in the PatternDetector instance — must be thread-safe
8. DO NOT hardcode confidence scores without named constants
9. DO NOT implement chart patterns — that's Story 2.4
10. DO NOT integrate with the confidence engine — that's Epic 3
11. DO NOT modify existing `detect_single_patterns()` or `detect_dual_patterns()` methods
12. DO NOT change existing threshold constants or confidence scores — only ADD new ones
13. DO NOT reuse `SMALL_BODY_MAX_RATIO` for the star pattern middle candle — create a dedicated `STAR_SMALL_BODY_RATIO` constant even if the value is the same, so each pattern's thresholds can be tuned independently

### Scope Boundary

This story implements **triple-candle pattern detection logic** only:
- Morning Star, Evening Star, Three White Soldiers, Three Black Crows detection from three consecutive OHLC candles
- New `detect_triple_patterns()` method on existing PatternDetector class
- Reuse existing CandleData, PatternResult, Direction data structures
- Pure detection logic with configurable thresholds
- Comprehensive unit tests in separate test file

**NOT in scope:** Single patterns (2.1 — done), dual patterns (2.2 — done), chart patterns (2.4), fake breakouts (2.5), ORB prep (2.6), API endpoints, database persistence, confidence engine integration, WebSocket processing, real-time candle formation, multi-timeframe scanning, volume confirmation rules, Abandoned Baby pattern (not in epics AC).

### Project Structure Notes

Files to modify:
```
backend/
├── core/
│   └── pattern_detector.py     (modify) - Add detect_triple_patterns() and 4 private detection methods
```

Files to create:
```
tests/
└── test_triple_pattern_detector.py    (new) - Comprehensive triple pattern detection tests
```

No other files need modification. The triple pattern detector extends the existing standalone module.

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Lines 528-542: Story 2.3 acceptance criteria, +20 pts confidence]
- [Source: _bmad-output/planning-artifacts/epics.md - Lines 492-494: Epic 2 overview]
- [Source: _bmad-output/planning-artifacts/epics.md - Lines 496-526: Stories 2.1/2.2 for single/dual context]
- [Source: _bmad-output/planning-artifacts/architecture.md - Line 4017: pattern_detector.py file location]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 2946-2965: Morning Star test fixture and PatternDetector usage]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 754-759: Threading rationale for pattern detection]
- [Source: _bmad-output/planning-artifacts/architecture.md - Line 191: NFR-P1 pattern detection <2s per symbol]
- [Source: backend/core/pattern_detector.py - Existing PatternDetector class with single and dual detection]
- [Source: tests/test_dual_pattern_detector.py - Test patterns, _candle() helper, class-based organization]
- [Source: _bmad-output/implementation-artifacts/2-2-dual-candlestick-pattern-detection.md - Story 2.2 learnings: unused param prefixing, dispatch pattern, overlap testing]

## Dev Agent Record

### Implementation Plan

Red-Green-Refactor TDD approach:
1. Write 27 failing tests covering all 4 triple patterns, edge cases, boundary conditions, performance, thread safety
2. Extend PatternDetector with detect_triple_patterns() and 4 private detection methods using Decimal arithmetic
3. Verify all tests pass, run full regression suite (349 passed, 0 regressions)

### Debug Log

No issues encountered. Clean extension of existing PatternDetector class following established dual-candle patterns.

### Completion Notes

All 7 acceptance criteria met. 32 tests pass (27 original + 5 from code review). Pure-Python ratio-based detection extended for triple patterns. All detection methods are stateless (thread-safe). Detection completes in <1ms per candle triplet (well under 50ms budget). Existing single-pattern (37) and dual-pattern (39) tests unaffected. Constants: MORNING_STAR_CONFIDENCE=75, EVENING_STAR_CONFIDENCE=75, THREE_WHITE_SOLDIERS_CONFIDENCE=75, THREE_BLACK_CROWS_CONFIDENCE=75 (all +20 over single-candle base). Thresholds: STAR_FIRST_BODY_MIN_RATIO=0.50, STAR_SMALL_BODY_RATIO=0.30, STAR_PENETRATION_RATIO=0.5, SOLDIERS_MIN_BODY_RATIO=0.50. Dedicated STAR_FIRST_BODY_MIN_RATIO for star first candle "strong body" check (decoupled from SOLDIERS_MIN_BODY_RATIO).

### File List

- `backend/core/pattern_detector.py` (modified) - Added detect_triple_patterns(), _is_morning_star(), _is_evening_star(), _is_three_white_soldiers(), _is_three_black_crows(), triple confidence constants, triple threshold constants (including dedicated STAR_FIRST_BODY_MIN_RATIO), unused param prefixing
- `tests/test_triple_pattern_detector.py` (new) - 32 unit tests covering all triple patterns, boundaries, edge cases, weak body rejection, symmetric coverage, performance, thread safety

## Change Log

- 2026-03-08: Story created with comprehensive context from architecture, epics, and codebase analysis. Key decisions: extend existing PatternDetector class, pure-Python ratio-based detection, Decimal for precision, +20 pts confidence over single-candle, separate test file, dedicated threshold constants per pattern type.
- 2026-03-08: Implementation complete. 27 new tests pass, 349 total tests pass (2 skipped). Extended PatternDetector with triple-candle detection. Status → review.
- 2026-03-08: Code review fixes applied. Added 5 tests: Three Black Crows boundary (opens outside, non-progressive), Evening Star second candle too large, Morning/Evening Star first candle weak body. Added dedicated STAR_FIRST_BODY_MIN_RATIO constant. Removed unused pytest import. 354 total tests pass. Status → done.
