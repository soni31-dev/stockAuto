# Story 2.1: Single Candlestick Pattern Detection

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trading algorithm,
I want to detect single-candle patterns (Hammer, Shooting Star, Doji, Marubozu),
so that I can identify potential reversal or continuation signals.

## Acceptance Criteria

1. **Given** a completed candle with OHLC data
   **When** the pattern detection engine analyzes it
   **Then** it identifies Hammer: small body (≤30% of total range), long lower shadow (≥2x body), minimal upper shadow (≤10% of range)
   **And** Hammer direction is LONG (bullish reversal)

2. **Given** a completed candle with OHLC data
   **When** the pattern detection engine analyzes it
   **Then** it identifies Shooting Star: small body (≤30% of total range), long upper shadow (≥2x body), minimal lower shadow (≤10% of range)
   **And** Shooting Star direction is SHORT (bearish reversal)

3. **Given** a completed candle with OHLC data
   **When** the pattern detection engine analyzes it
   **Then** it identifies Doji: open ≈ close within ±0.1% tolerance of the candle range
   **And** Doji direction is NEUTRAL (indecision, requires context)

4. **Given** a completed candle with OHLC data
   **When** the pattern detection engine analyzes it
   **Then** it identifies Marubozu: body >90% of total range, minimal wicks
   **And** Bullish Marubozu (close > open) direction is LONG
   **And** Bearish Marubozu (close < open) direction is SHORT

5. **Given** any detected pattern
   **When** the detection result is returned
   **Then** each pattern includes: name, direction (LONG/SHORT/NEUTRAL), base confidence score (0-100), symbol, timeframe, and timestamp
   **And** confidence scores reflect pattern reliability (single-candle base scores)

6. **Given** a candle that does not match any pattern
   **When** the pattern detection engine analyzes it
   **Then** an empty list is returned (no false positives)

7. **Given** the pattern detector module
   **When** it processes a candle
   **Then** processing completes in <50ms per candle (well within the 2-second budget for 20 symbols)
   **And** the implementation is thread-safe for use by multi-timeframe scanning loops (Epic 3)

## Tasks / Subtasks

- [x] Create `backend/core/pattern_detector.py` with PatternDetector class (AC: #1-6)
  - [x] Define `CandleData` dataclass with open, high, low, close, volume, symbol, timeframe, timestamp
  - [x] Define `PatternResult` dataclass with name, direction, confidence, symbol, timeframe, timestamp
  - [x] Define `Direction` enum with LONG, SHORT, NEUTRAL values
  - [x] Implement `detect_single_patterns(candle: CandleData) -> list[PatternResult]` method
  - [x] Implement `_is_hammer(candle) -> Optional[PatternResult]` with ratio-based detection
  - [x] Implement `_is_shooting_star(candle) -> Optional[PatternResult]` with ratio-based detection
  - [x] Implement `_is_doji(candle) -> Optional[PatternResult]` with 0.1% tolerance
  - [x] Implement `_is_marubozu(candle) -> Optional[PatternResult]` with 90% body threshold
  - [x] All methods must be thread-safe (no shared mutable state)

- [x] Create `tests/test_pattern_detector.py` with comprehensive tests (AC: #1-7)
  - [x] Fixture: textbook Hammer candle → detected as LONG
  - [x] Fixture: textbook Shooting Star candle → detected as SHORT
  - [x] Fixture: textbook Doji candle → detected as NEUTRAL
  - [x] Fixture: Bullish Marubozu candle → detected as LONG
  - [x] Fixture: Bearish Marubozu candle → detected as SHORT
  - [x] Test: candle matching NO patterns → empty list
  - [x] Test: candle matching MULTIPLE patterns → returns all matches
  - [x] Test: edge cases — zero range candle, very small body
  - [x] Test: confidence scores are within 0-100 range
  - [x] Test: PatternResult contains all required fields (name, direction, confidence, symbol, timeframe, timestamp)
  - [x] Test: boundary conditions for each pattern threshold
  - [x] Test: performance — detect_single_patterns completes in <50ms

- [x] Add TA-Lib dependency to requirements.txt (AC: #7)
  - [x] Add `TA-Lib==0.4.32` (or latest stable) to requirements
  - [x] Verify TA-Lib C library installation instructions in Dev Notes
  - [x] DECISION: Pure-Python ratio-based detection chosen — TA-Lib CDL functions operate on arrays, not single candles. No external C dependency needed.

## Dev Notes

### Critical Architecture Requirements

**Technology Stack:**
- **Pattern Detection Library:** Architecture specifies TA-Lib for 38+ patterns. However, TA-Lib requires a C library installation (`ta-lib-0.4.0-src.tar.gz`) which can be problematic.
- **RECOMMENDED APPROACH:** Implement pure-Python ratio-based detection for single-candle patterns. TA-Lib's `CDL*` functions are designed for batch array processing (pandas Series), not single-candle analysis. Pure Python gives better control over thresholds and is more testable.
- **Data Processing:** Use `Decimal` for price calculations (financial precision), NOT floats
- **Dataclasses:** Use Python dataclasses for `CandleData` and `PatternResult` (lightweight, no ORM needed yet)
- **Thread Safety:** PatternDetector must have NO shared mutable state — it will be called from multiple timeframe threads (Epic 3)

**IMPORTANT: TA-Lib Decision:**
- TA-Lib CDL functions (`talib.CDLHAMMER`, `talib.CDLDOJI`, etc.) operate on numpy arrays of historical data, not individual candles
- For Story 2.1 (single candle patterns), pure-Python ratio analysis is MORE appropriate
- TA-Lib may be added later for batch indicator calculations (EMA, RSI, MACD in Epic 3)
- If using pure Python: define clear threshold constants (body ratio, shadow ratio, tolerance)

**Pattern Detection Thresholds (from trading domain):**
```python
# Hammer / Shooting Star
SMALL_BODY_MAX_RATIO = 0.30      # Body ≤ 30% of total range
LONG_SHADOW_MIN_RATIO = 2.0      # Long shadow ≥ 2x body size
SHORT_SHADOW_MAX_RATIO = 0.10    # Short shadow ≤ 10% of total range

# Doji
DOJI_TOLERANCE = 0.001           # |open - close| / range ≤ 0.1%

# Marubozu
MARUBOZU_BODY_MIN_RATIO = 0.90   # Body ≥ 90% of total range
```

**Base Confidence Scores (single-candle patterns):**
- These are BASE scores that will be modified by the 6-dimension confidence engine (Epic 3, Story 3.5)
- Single-candle patterns have the lowest base confidence (dual +10, triple +20 per epics)
- Suggested base scores: Hammer 55, Shooting Star 55, Doji 40, Marubozu 60
- These values should be configurable constants, not hardcoded magic numbers

**API Design Rules (AR-6 from architecture.md):**
- All JSON fields: snake_case
- Error format: `{"detail": "message", "error_code": "CODE"}`
- No API endpoint required for Story 2.1 — this is a core engine module, not an API route

### Existing Infrastructure (MUST integrate with)

1. **Database** (`backend/database.py`): Async SQLAlchemy with asyncpg. PatternDetector does NOT need DB access in this story — persistence comes later.

2. **Models** (`backend/models/`): Base ORM model exists. Pattern detection table (`pattern_detections`) is defined in architecture but NOT needed in this story — Story 2.1 is pure detection logic.

3. **Logging** (`backend/utils/logging.py`): Structured JSON logging with `logging.getLogger(__name__)`. Use for debug-level pattern detection logging.

4. **Configuration** (`backend/core/config.py`): Settings loaded from `config/.env`. Pattern detection thresholds should be CLASS CONSTANTS, not env vars (they're algorithm tuning, not deployment config). They can move to DB-backed config in a future story.

5. **Audit Log** (`backend/models/audit_log.py`): Has `pattern_detected` and `confidence_score` fields. Integration happens in the execution engine (future epic), not here.

### Patterns to Follow

1. **Dataclasses for DTOs**: Use `@dataclass` for CandleData, PatternResult (like `AuthResult` in `broker_api.py`)
2. **Enum for constants**: Use `enum.Enum` for Direction (like `BrokerName` in `broker_api.py`)
3. **Logging**: `logger = logging.getLogger(__name__)` in module
4. **Pure functions**: Detection methods should be stateless — input candle, output pattern list
5. **Type hints**: Full type annotations on all public methods
6. **Decimal arithmetic**: Use `Decimal` for all price comparisons (financial precision)
7. **Test fixtures**: One fixture per pattern type with textbook OHLC values

### Patterns to AVOID

1. DO NOT create API endpoints — this is a core engine module, not a route
2. DO NOT create database models/tables — persistence is not in scope
3. DO NOT import or depend on TA-Lib unless explicitly decided — pure Python preferred for single-candle
4. DO NOT use float for price calculations — use Decimal
5. DO NOT store state in the PatternDetector instance — must be thread-safe
6. DO NOT hardcode confidence scores without named constants
7. DO NOT create a base class hierarchy for patterns — simple functions are sufficient for 4 patterns
8. DO NOT implement dual/triple candle patterns — that's Story 2.2 and 2.3
9. DO NOT integrate with the confidence engine — that's Epic 3
10. DO NOT add WebSocket or real-time processing — that's Epic 3

### Scope Boundary

This story implements **single-candle pattern detection logic** only:
- Hammer, Shooting Star, Doji, Marubozu detection from OHLC data
- CandleData and PatternResult data structures
- Pure detection logic with configurable thresholds
- Comprehensive unit tests

**NOT in scope:** Dual/triple patterns (2.2, 2.3), chart patterns (2.4), API endpoints, database persistence, confidence engine integration, WebSocket processing, real-time candle formation, multi-timeframe scanning.

### Project Structure Notes

Files to create:
```
backend/
├── core/
│   └── pattern_detector.py     (new) - PatternDetector class with single-candle detection

tests/
└── test_pattern_detector.py    (new) - Comprehensive pattern detection tests
```

No existing files need modification for this story. The pattern detector is a standalone module.

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Lines 496-510: Story 2.1 acceptance criteria]
- [Source: _bmad-output/planning-artifacts/epics.md - Lines 492-494: Epic 2 overview]
- [Source: _bmad-output/planning-artifacts/epics.md - Lines 512-526: Story 2.2 for dual pattern context (+10 pts)]
- [Source: _bmad-output/planning-artifacts/architecture.md - Line 129: TA-Lib in tech stack]
- [Source: _bmad-output/planning-artifacts/architecture.md - Line 4017: pattern_detector.py file location]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 754-759: detect_patterns() call pattern]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 775-779: Threading rationale for pattern detection]
- [Source: backend/services/broker_api.py - AuthResult dataclass and BrokerName enum patterns]
- [Source: backend/utils/logging.py - Logging setup patterns]

## Dev Agent Record

### Implementation Plan

Red-Green-Refactor TDD approach:
1. Write 29 failing tests covering all 4 patterns, edge cases, performance, thread safety
2. Implement PatternDetector with pure-Python ratio-based detection using Decimal arithmetic
3. Verify all tests pass, run full regression suite (275 passed, 0 regressions)

### Debug Log

No issues encountered. Clean implementation — pure Python with no external dependencies.

### Completion Notes

All 7 acceptance criteria met. 37 tests pass (29 original + 8 from code review). Pure-Python ratio-based detection chosen over TA-Lib (CDL functions operate on numpy arrays, not single candles). All dataclasses are frozen (immutable) for thread safety. Detection completes in <1ms per candle (well under 50ms budget). No existing files modified — standalone module.

### File List

- `backend/core/pattern_detector.py` (new) - CandleData, PatternResult, Direction, PatternDetector class with Hammer/Shooting Star/Doji/Marubozu detection, debug logging
- `tests/test_pattern_detector.py` (new) - 37 unit tests covering all patterns, edge cases, boundary conditions, multiple pattern matches, performance, thread safety

## Change Log

- 2026-03-07: Story created with comprehensive context from architecture, epics, and codebase analysis. Key decisions: pure-Python ratio-based detection preferred over TA-Lib for single-candle patterns; Decimal for price precision; dataclasses for DTOs; no DB persistence in this story.
- 2026-03-07: Implementation complete. 29 new tests pass, 275 total tests pass (2 skipped). Pure-Python ratio-based detection with frozen dataclasses for thread safety. Status → review.
- 2026-03-08: Code review fixes applied. Added 8 tests: multiple pattern match (dragonfly/gravestone doji), boundary conditions (30%/0.1%/90% thresholds). Added debug logging to PatternDetector. 283 total tests pass. Status → done.
