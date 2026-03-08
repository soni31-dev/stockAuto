# Story 2.4: Chart Pattern Detection (Double Top/Bottom, H&S, Triangles)

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trading algorithm,
I want to detect chart patterns (Double Top/Bottom, Head & Shoulders, Triangles),
so that I can trade breakouts and reversals beyond candlestick patterns.

## Acceptance Criteria

1. **Given** 20-50 historical candles for a symbol
   **When** the chart pattern analyzer evaluates them
   **Then** it identifies Double Top: two swing-high peaks at similar price (within tolerance), with a valley (swing low) between them
   **And** Double Top direction is SHORT (bearish reversal)
   **And** support level = neckline (valley low), resistance level = average of two peaks

2. **Given** 20-50 historical candles for a symbol
   **When** the chart pattern analyzer evaluates them
   **Then** it identifies Double Bottom: two swing-low troughs at similar price (within tolerance), with a peak (swing high) between them
   **And** Double Bottom direction is LONG (bullish reversal)
   **And** support level = average of two troughs, resistance level = neckline (peak high)

3. **Given** 20-50 historical candles for a symbol
   **When** the chart pattern analyzer evaluates them
   **Then** it identifies Head & Shoulders: three swing highs where middle (head) is highest, left and right shoulders at similar height
   **And** Head & Shoulders direction is SHORT (bearish reversal)
   **And** support level = neckline (average of two troughs between shoulders), resistance level = head high

4. **Given** 20-50 historical candles for a symbol
   **When** the chart pattern analyzer evaluates them
   **Then** it identifies Triangle Breakout: converging trendlines (series of lower highs and higher lows) with breakout confirmation on the last candle
   **And** Triangle Breakout direction is LONG if upward breakout, SHORT if downward breakout
   **And** support level = lower trendline value at breakout, resistance level = upper trendline value at breakout

5. **Given** any detected chart pattern
   **When** the detection result is returned
   **Then** each pattern includes: name, direction (LONG/SHORT), base confidence score (0-100), symbol, timeframe, timestamp, support_level (Decimal), resistance_level (Decimal)
   **And** chart pattern base confidence scores are set at 80 (highest tier — multi-candle structural patterns)

6. **Given** historical candles that do not match any chart pattern
   **When** the chart pattern analyzer evaluates them
   **Then** an empty list is returned (no false positives)

7. **Given** fewer than 20 candles or more than 50 candles
   **When** the chart pattern analyzer is called
   **Then** an empty list is returned (insufficient or excessive data — no crash)

8. **Given** the pattern detector module
   **When** it processes 20-50 candles for chart patterns
   **Then** processing completes in <100ms per symbol (well within the 2-second budget for 20 symbols)
   **And** the implementation is thread-safe for use by multi-timeframe scanning loops (Epic 3)

## Tasks / Subtasks

- [x] Add `ChartPatternResult` frozen dataclass to `backend/core/pattern_detector.py` (AC: #5)
  - [x] Fields: name, direction, confidence, symbol, timeframe, timestamp, support_level (Decimal), resistance_level (Decimal)
  - [x] Frozen dataclass for thread safety (same pattern as CandleData, PatternResult)

- [x] Add chart pattern confidence and threshold constants to `backend/core/pattern_detector.py` (AC: #1-5)
  - [x] DOUBLE_TOP_CONFIDENCE = 80
  - [x] DOUBLE_BOTTOM_CONFIDENCE = 80
  - [x] HEAD_AND_SHOULDERS_CONFIDENCE = 80
  - [x] TRIANGLE_BREAKOUT_CONFIDENCE = 80
  - [x] SWING_WINDOW_SIZE = 5 (candles on each side for swing detection)
  - [x] PRICE_SIMILARITY_TOLERANCE = Decimal("0.015") (1.5% tolerance for "similar price" peaks/troughs)
  - [x] SHOULDER_HEIGHT_TOLERANCE = Decimal("0.02") (2% tolerance for shoulder height matching)
  - [x] MIN_CHART_PATTERN_CANDLES = 20
  - [x] MAX_CHART_PATTERN_CANDLES = 50
  - [x] TRIANGLE_MIN_TOUCH_POINTS = 4 (minimum swing points: 2 highs + 2 lows)

- [x] Implement swing detection helpers in `PatternDetector` (AC: #1-4)
  - [x] `_find_swing_highs(candles, window) -> list[tuple[int, CandleData]]` — returns (index, candle) tuples
  - [x] `_find_swing_lows(candles, window) -> list[tuple[int, CandleData]]` — returns (index, candle) tuples
  - [x] Both helpers must be stateless (no shared mutable state)

- [x] Implement `detect_chart_patterns(candles: list[CandleData]) -> list[ChartPatternResult]` on `PatternDetector` (AC: #1-8)
  - [x] Input validation: return empty list if len(candles) < 20 or > 50
  - [x] Pre-compute swing highs and swing lows once, pass to all detectors
  - [x] Dispatch pattern: loop through tuple of private detector functions (same as single/dual/triple)
  - [x] Debug logging consistent with existing patterns

- [x] Implement `_is_double_top(candles, swing_highs, swing_lows, ...) -> Optional[ChartPatternResult]` (AC: #1)
  - [x] Find two swing highs at similar price (within PRICE_SIMILARITY_TOLERANCE)
  - [x] At least one swing low between them (the valley/neckline)
  - [x] Direction: SHORT, support = neckline low, resistance = avg of two peaks

- [x] Implement `_is_double_bottom(candles, swing_highs, swing_lows, ...) -> Optional[ChartPatternResult]` (AC: #2)
  - [x] Find two swing lows at similar price (within PRICE_SIMILARITY_TOLERANCE)
  - [x] At least one swing high between them (the peak/neckline)
  - [x] Direction: LONG, support = avg of two troughs, resistance = neckline high

- [x] Implement `_is_head_and_shoulders(candles, swing_highs, swing_lows, ...) -> Optional[ChartPatternResult]` (AC: #3)
  - [x] Find three swing highs where middle (head) is highest
  - [x] Left and right shoulder highs within SHOULDER_HEIGHT_TOLERANCE of each other
  - [x] At least one swing low between left shoulder–head and head–right shoulder (neckline points)
  - [x] Direction: SHORT, support = neckline avg, resistance = head high

- [x] Implement `_is_triangle_breakout(candles, swing_highs, swing_lows, ...) -> Optional[ChartPatternResult]` (AC: #4)
  - [x] Need at least TRIANGLE_MIN_TOUCH_POINTS swing points (2+ highs + 2+ lows)
  - [x] Highs must be descending (lower highs) or lows must be ascending (higher lows) — converging
  - [x] Breakout: last candle closes above upper trendline (LONG) or below lower trendline (SHORT)
  - [x] Calculate trendline values at breakout candle index using linear interpolation
  - [x] Direction based on breakout side, S/R from trendline values

- [x] Create `tests/test_chart_pattern_detector.py` with comprehensive tests (AC: #1-8)
  - [x] Helper: `_make_flat_candles`, `_make_double_top_candles`, etc. to generate candle lists from price sequences
  - [x] Test: textbook Double Top → detected as SHORT with correct S/R levels
  - [x] Test: textbook Double Bottom → detected as LONG with correct S/R levels
  - [x] Test: textbook Head & Shoulders → detected as SHORT with correct S/R levels
  - [x] Test: textbook Triangle Breakout upward → detected as LONG with correct S/R levels
  - [x] Test: textbook Triangle Breakout downward → detected as SHORT with correct S/R levels
  - [x] Test: Double Top peaks differ by more than tolerance → rejected
  - [x] Test: Double Bottom troughs differ by more than tolerance → rejected
  - [x] Test: H&S shoulders differ by more than tolerance → rejected
  - [x] Test: H&S where a "shoulder" is higher than "head" → rejected (not H&S)
  - [x] Test: Triangle without breakout confirmation → rejected
  - [x] Test: Triangle with fewer than TRIANGLE_MIN_TOUCH_POINTS → rejected
  - [x] Test: fewer than 20 candles → empty list, no crash
  - [x] Test: more than 50 candles → empty list, no crash
  - [x] Test: exactly 20 candles with valid pattern → accepted (no crash)
  - [x] Test: random/flat candles matching NO chart pattern → empty list
  - [x] Test: confidence scores are all 80 and within 0-100
  - [x] Test: ChartPatternResult contains all required fields (name, direction, confidence, symbol, timeframe, timestamp, support_level, resistance_level)
  - [x] Test: symbol and timeframe propagated correctly from input candles
  - [x] Test: support_level and resistance_level are Decimal type
  - [x] Test: performance — detect_chart_patterns completes in <100ms for 50 candles
  - [x] Test: concurrent detection with ThreadPoolExecutor (thread safety)

## Dev Notes

### Critical Architecture Requirements

**Technology Stack:**
- **Pattern Detection:** Pure-Python ratio-based detection (same approach as Stories 2.1/2.2/2.3). No TA-Lib dependency — despite architecture doc mentioning TA-Lib, all existing pattern detection is pure Python for better threshold control and testability.
- **Data Processing:** Use `Decimal` for ALL price calculations (financial precision), NOT floats
- **Dataclasses:** Reuse existing `CandleData`, `Direction` enum. Create NEW `ChartPatternResult` frozen dataclass alongside `PatternResult` — chart patterns have additional S/R level fields.
- **Thread Safety:** All detection methods must have NO shared mutable state — called from multiple timeframe threads (Epic 3)

**IMPORTANT Design Decisions:**

1. **New `ChartPatternResult` dataclass (NOT extending PatternResult):**
   - The AC requires support/resistance levels per pattern — `PatternResult` doesn't have these fields
   - Create a new `@dataclass(frozen=True)` with all PatternResult fields PLUS `support_level: Decimal` and `resistance_level: Decimal`
   - Do NOT modify existing `PatternResult` — it's used by single/dual/triple patterns which don't have S/R
   - Do NOT use inheritance — keep it simple with a standalone frozen dataclass

2. **Extend existing PatternDetector class (same file):**
   - Add `detect_chart_patterns()` method to the EXISTING `PatternDetector` class in `pattern_detector.py`
   - Do NOT create a separate class or file — architecture spec has a single `pattern_detector.py` module
   - The scanner loop (Epic 3) will call all four detect methods sequentially

3. **Fundamentally different input shape:**
   - Candlestick patterns: 1-3 individual CandleData objects
   - Chart patterns: `list[CandleData]` of 20-50 candles
   - This requires swing high/low detection as a pre-processing step before pattern matching

4. **Swing Detection is a building block, NOT a separate module:**
   - Implement as private methods `_find_swing_highs()` and `_find_swing_lows()` on PatternDetector
   - A swing high = candle whose high is greater than highs of SWING_WINDOW_SIZE candles on each side
   - A swing low = candle whose low is less than lows of SWING_WINDOW_SIZE candles on each side
   - Do NOT create a separate `support_resistance.py` — that's a different module for Volume Profile + S/R zones (separate epic)

**Chart Pattern Detection Logic:**

```python
# Swing Detection (prerequisite for all chart patterns)
# swing high at index i: candle[i].high > max(candle[i-w:i].high) AND candle[i].high > max(candle[i+1:i+w+1].high)
# swing low at index i: candle[i].low < min(candle[i-w:i].low) AND candle[i].low < min(candle[i+1:i+w+1].low)
# w = SWING_WINDOW_SIZE (default 5)

# "Similar price" check helper:
# abs(price_a - price_b) / max(price_a, price_b) <= PRICE_SIMILARITY_TOLERANCE

# Double Top (Bearish Reversal)
# 1. Find two swing highs at similar price (within tolerance)
# 2. At least one swing low between them (the valley)
# 3. Peaks must be separated by enough candles (second peak index > first peak index + SWING_WINDOW_SIZE)
# Direction: SHORT
# support = valley swing low's low price (neckline)
# resistance = (peak1.high + peak2.high) / 2

# Double Bottom (Bullish Reversal)
# 1. Find two swing lows at similar price (within tolerance)
# 2. At least one swing high between them (the peak)
# 3. Troughs must be separated by enough candles
# Direction: LONG
# support = (trough1.low + trough2.low) / 2
# resistance = peak swing high's high price (neckline)

# Head & Shoulders (Bearish Reversal)
# 1. Find three swing highs where head (middle) is the highest
# 2. Left shoulder and right shoulder highs within SHOULDER_HEIGHT_TOLERANCE of each other
# 3. Head high > left shoulder high AND head high > right shoulder high
# 4. At least one swing low between left shoulder–head and head–right shoulder
# Direction: SHORT
# support = avg of the two neckline swing lows (neckline)
# resistance = head swing high's high price

# Triangle Breakout
# 1. Need >= TRIANGLE_MIN_TOUCH_POINTS swing points (at least 2 swing highs + 2 swing lows)
# 2. Upper trendline: connect swing highs — must be descending or flat
# 3. Lower trendline: connect swing lows — must be ascending or flat
# 4. Lines must converge (upper descending OR lower ascending, or both)
# 5. Breakout: last candle in the list breaks above upper trendline OR below lower trendline
# 6. Trendline value at breakout: linear interpolation from first to last swing point
# Direction: LONG if close > upper trendline, SHORT if close < lower trendline
# support = lower trendline value at last candle index
# resistance = upper trendline value at last candle index
```

**Detection Threshold Constants:**
```python
# Chart pattern confidence
DOUBLE_TOP_CONFIDENCE = 80
DOUBLE_BOTTOM_CONFIDENCE = 80
HEAD_AND_SHOULDERS_CONFIDENCE = 80
TRIANGLE_BREAKOUT_CONFIDENCE = 80

# Swing detection
SWING_WINDOW_SIZE = 5  # candles on each side to confirm swing point

# Price similarity
PRICE_SIMILARITY_TOLERANCE = Decimal("0.015")   # 1.5% for double top/bottom peak matching
SHOULDER_HEIGHT_TOLERANCE = Decimal("0.02")      # 2% for H&S shoulder height matching

# Input bounds
MIN_CHART_PATTERN_CANDLES = 20
MAX_CHART_PATTERN_CANDLES = 50

# Triangle
TRIANGLE_MIN_TOUCH_POINTS = 4  # minimum 2 swing highs + 2 swing lows
```

**Trendline Calculation (Triangle):**
```python
# Linear interpolation between two swing points to get trendline value at any index:
# Given swing points (idx1, price1) and (idx2, price2):
# trendline_value_at(idx) = price1 + (price2 - price1) * (idx - idx1) / (idx2 - idx1)
# Use Decimal arithmetic for precision
```

### Existing Infrastructure (MUST integrate with)

1. **Pattern Detector** (`backend/core/pattern_detector.py`, 606 lines): Contains `Direction` enum, `CandleData` dataclass, `PatternResult` dataclass, `PatternDetector` class with `detect_single_patterns()`, `detect_dual_patterns()`, `detect_triple_patterns()`. Story 2.4 EXTENDS this file — add `ChartPatternResult` dataclass and `detect_chart_patterns()` method.

2. **Existing Constants (22 total):** Single-candle confidence: HAMMER=55, SHOOTING_STAR=55, DOJI=40, MARUBOZU=60. Dual-candle confidence: all at 65. Triple-candle confidence: all at 75. Detection thresholds: SMALL_BODY_MAX_RATIO=0.30, DOJI_TOLERANCE=0.001, MARUBOZU_BODY_MIN_RATIO=0.90, PIERCING_PENETRATION_RATIO=0.5, STAR_FIRST_BODY_MIN_RATIO=0.50, STAR_SMALL_BODY_RATIO=0.30, STAR_PENETRATION_RATIO=0.5, SOLDIERS_MIN_BODY_RATIO=0.50.

3. **Logging** (`backend/utils/logging.py`): Structured JSON logging. The existing `logger` in pattern_detector.py has debug logging for single, dual, and triple patterns — follow the same pattern.

4. **Dispatch Pattern:** All three existing detect methods loop through a tuple of private detector functions. Follow the same pattern for `detect_chart_patterns`.

5. **Confidence Hierarchy:** Single=40-60, Dual=65 (+10), Triple=75 (+20). Chart patterns at 80 continue this progression for the most complex multi-candle structural patterns.

### Patterns to Follow

1. **Same file, same class**: Add methods to existing `PatternDetector` class
2. **Method signature**: `detect_chart_patterns(self, candles: list[CandleData]) -> list[ChartPatternResult]`
3. **Private detection methods**: `_is_double_top(self, candles, swing_highs, swing_lows) -> Optional[ChartPatternResult]`
4. **Dispatch pattern**: Loop through detector functions like existing detect methods do
5. **Pre-compute shared values**: Calculate swing highs/lows upfront in the public method, pass to private methods
6. **Unused params prefix**: Use `_` prefix for parameters needed for uniform dispatch signature but not used
7. **Debug logging**: Log candle count, swing points found, and patterns detected
8. **Constants at module level**: `DOUBLE_TOP_CONFIDENCE = 80` etc.
9. **Decimal arithmetic**: Use `Decimal` for all price comparisons and S/R level calculations
10. **Frozen dataclass**: `ChartPatternResult` must be `@dataclass(frozen=True)` for thread safety
11. **Test organization**: Class-based test suites per pattern type, helper for generating candle lists

### Patterns to AVOID

1. DO NOT create a new file for chart pattern detection — extend `pattern_detector.py`
2. DO NOT create a new class for detection — add methods to existing `PatternDetector`
3. DO NOT modify existing `PatternResult` — create a new `ChartPatternResult` alongside it
4. DO NOT redefine `CandleData` or `Direction` — reuse from existing code
5. DO NOT create API endpoints — this is a core engine module
6. DO NOT create database models/tables — persistence is not in scope
7. DO NOT use float for price calculations — use Decimal
8. DO NOT store state in the PatternDetector instance — must be thread-safe
9. DO NOT hardcode confidence scores without named constants
10. DO NOT implement fake breakouts — that's Story 2.5
11. DO NOT implement ORB setups — that's Story 2.6
12. DO NOT integrate with the confidence engine — that's Epic 3
13. DO NOT modify existing `detect_single_patterns()`, `detect_dual_patterns()`, or `detect_triple_patterns()` methods
14. DO NOT change existing threshold constants or confidence scores — only ADD new ones
15. DO NOT create `support_resistance.py` — that's a separate module for a different epic (Volume Profile + S/R zones)
16. DO NOT use TA-Lib — all existing pattern detection is pure Python; maintain consistency
17. DO NOT use numpy — keep pure Python with Decimal for consistency with existing code
18. DO NOT implement Inverse Head & Shoulders — only standard H&S per AC (can be added in future)

### Scope Boundary

This story implements **chart pattern detection logic** only:
- Double Top, Double Bottom, Head & Shoulders, Triangle Breakout detection from 20-50 historical OHLC candles
- Swing high/low detection as internal helper methods
- New `ChartPatternResult` dataclass with support/resistance levels
- New `detect_chart_patterns()` method on existing PatternDetector class
- Pure detection logic with configurable thresholds
- Comprehensive unit tests in separate test file

**NOT in scope:** Single patterns (2.1 — done), dual patterns (2.2 — done), triple patterns (2.3 — done), fake breakouts (2.5), ORB prep (2.6), Inverse Head & Shoulders, support_resistance.py module, Volume Profile, API endpoints, database persistence, confidence engine integration, WebSocket processing, real-time candle formation, multi-timeframe scanning.

### Project Structure Notes

Files to modify:
```
backend/
├── core/
│   └── pattern_detector.py     (modify) - Add ChartPatternResult, detect_chart_patterns(), swing helpers, 4 private detection methods
```

Files to create:
```
tests/
└── test_chart_pattern_detector.py    (new) - Comprehensive chart pattern detection tests
```

No other files need modification. The chart pattern detector extends the existing standalone module.

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Lines 544-558: Story 2.4 acceptance criteria, S/R levels requirement]
- [Source: _bmad-output/planning-artifacts/epics.md - Lines 492-494: Epic 2 overview]
- [Source: _bmad-output/planning-artifacts/architecture.md - Line 4017: pattern_detector.py file location]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 4012-4023: Core business logic directory structure]
- [Source: _bmad-output/planning-artifacts/architecture.md - Line 4022: support_resistance.py as separate module]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 754-759: Threading rationale for pattern detection]
- [Source: _bmad-output/planning-artifacts/architecture.md - Line 191: NFR-P1 pattern detection <2s per symbol]
- [Source: backend/core/pattern_detector.py - Existing PatternDetector class (606 lines, 22 constants, 3 public + 12 private methods)]
- [Source: tests/test_triple_pattern_detector.py - Test patterns, _candle() helper, class-based organization]
- [Source: _bmad-output/implementation-artifacts/2-3-triple-candlestick-pattern-detection.md - Story 2.3 learnings: dedicated constants, dispatch pattern, unused param prefixing]
- [Source: _bmad-output/implementation-artifacts/2-2-dual-candlestick-pattern-detection.md - Story 2.2 learnings: dispatch pattern, overlap testing, constant independence]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Implementation Plan

Red-Green-Refactor TDD approach:
1. Write 29 failing tests covering all 4 chart patterns, edge cases, boundary conditions, input validation, performance, thread safety
2. Add ChartPatternResult frozen dataclass with support_level and resistance_level fields
3. Add 10 chart pattern constants (4 confidence + 6 thresholds)
4. Implement _find_swing_highs() and _find_swing_lows() static helpers
5. Implement _prices_similar() static helper for percentage-based price matching
6. Implement detect_chart_patterns() public method with dispatch pattern
7. Implement 4 private chart pattern detection methods
8. Verify all tests pass, run full regression suite (383 passed, 0 regressions)

### Debug Log

Initial H&S test fixture had 30 candles with right shoulder peak at index 29 — insufficient room for swing window of 5 candles after the peak. Fixed by extending fixture to 40 candles with peaks at indices 7 (left shoulder), 17 (head), 27 (right shoulder), ensuring 5+ candles of decline after each peak for proper swing detection.

### Completion Notes

All 8 acceptance criteria met. 29 tests pass. Pure-Python ratio-based chart pattern detection using swing high/low analysis. All detection methods are stateless (thread-safe via @staticmethod for helpers and no shared mutable state). Detection completes in <1ms per call (well under 100ms budget). Existing single-pattern (37), dual-pattern (39), and triple-pattern (32) tests unaffected — 383 total pass.

Constants: DOUBLE_TOP_CONFIDENCE=80, DOUBLE_BOTTOM_CONFIDENCE=80, HEAD_AND_SHOULDERS_CONFIDENCE=80, TRIANGLE_BREAKOUT_CONFIDENCE=80. Thresholds: SWING_WINDOW_SIZE=5, PRICE_SIMILARITY_TOLERANCE=0.015, SHOULDER_HEIGHT_TOLERANCE=0.02, MIN_CHART_PATTERN_CANDLES=20, MAX_CHART_PATTERN_CANDLES=50, TRIANGLE_MIN_TOUCH_POINTS=4.

New ChartPatternResult dataclass created alongside PatternResult with additional support_level and resistance_level Decimal fields. PatternResult not modified.

### File List

- `backend/core/pattern_detector.py` (modified) - Added ChartPatternResult dataclass, detect_chart_patterns(), _find_swing_highs(), _find_swing_lows(), _prices_similar(), _is_double_top(), _is_double_bottom(), _is_head_and_shoulders(), _is_triangle_breakout(), 10 chart pattern constants, updated module docstring
- `tests/test_chart_pattern_detector.py` (new) - 29 unit tests covering all chart patterns, S/R levels, boundaries, rejections, input validation, confidence, result fields, performance, thread safety

## Change Log

- 2026-03-08: Story created with comprehensive context from architecture, epics, and codebase analysis. Key decisions: new ChartPatternResult dataclass with S/R levels (not modifying PatternResult), pure-Python swing detection helpers, extend existing PatternDetector class, Decimal for all price math, confidence at 80 (highest tier), separate test file for chart patterns.
- 2026-03-08: Implementation complete. 29 new tests pass, 383 total tests pass (2 skipped). Extended PatternDetector with chart pattern detection. Status → review.
- 2026-03-08: Code review fixes applied. Fixed vacuous conditional assertion in test_symbol_timeframe_propagated, unused neckline_idx variables (→ _neckline_idx), added support level accuracy assertions for Double Top and H&S, updated class docstring, fixed float arithmetic in test helper. 383 total tests pass. Status → done.
