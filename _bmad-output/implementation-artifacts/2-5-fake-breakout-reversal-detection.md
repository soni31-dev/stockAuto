# Story 2.5: Fake Breakout Reversal Detection

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trading algorithm,
I want to detect fake breakout reversals and have all pattern detection thresholds configurable via database,
so that I can trade when price breaks a level but immediately reverses, and tune detection parameters at runtime without code changes.

## Acceptance Criteria

### Part A: Fake Breakout Reversal Detection

1. **Given** a candle whose wick breaks above a resistance level but whose close is below the resistance
   **When** the fake breakout detector analyzes it (same-candle fake breakout)
   **Then** it flags a Fake Breakout Reversal with direction SHORT
   **And** the result includes the broken resistance level and the close price

2. **Given** a candle whose wick breaks below a support level but whose close is above the support
   **When** the fake breakout detector analyzes it (same-candle fake breakout)
   **Then** it flags a Fake Breakout Reversal with direction LONG
   **And** the result includes the broken support level and the close price

3. **Given** two consecutive candles where the first closes beyond a resistance level and the second closes back below it
   **When** the fake breakout detector analyzes them (next-candle reversal)
   **Then** it flags a Fake Breakout Reversal with direction SHORT
   **And** the result includes the broken level, reversal confirmation candle, and direction

4. **Given** two consecutive candles where the first closes beyond a support level and the second closes back above it
   **When** the fake breakout detector analyzes them (next-candle reversal)
   **Then** it flags a Fake Breakout Reversal with direction LONG
   **And** the result includes the broken level, reversal confirmation candle, and direction

5. **Given** any detected fake breakout pattern
   **When** the detection result is returned
   **Then** each pattern includes: name ("Fake Breakout"), direction (LONG/SHORT), base confidence score, symbol, timeframe, timestamp, support_level, resistance_level
   **And** fake breakout base confidence is 85 (highest tier — trapped traders create strong reversals)

6. **Given** candles that do not break any provided S/R level, or break and do NOT reverse
   **When** the fake breakout detector analyzes them
   **Then** an empty list is returned (no false positives)

7. **Given** the fake breakout detector
   **When** it processes candles against S/R levels
   **Then** processing completes in <10ms per call
   **And** the implementation is thread-safe for use by multi-timeframe scanning loops (Epic 3)

### Part B: Configurable Pattern Detection Thresholds

8. **Given** the PatternDetector module has 32+ hardcoded threshold and confidence constants
   **When** a PatternConfig is created with `PatternConfig.defaults()`
   **Then** it returns a frozen dataclass containing all threshold and confidence values matching current hardcoded defaults

9. **Given** a database session with system_config rows for pattern detection parameters
   **When** `PatternConfig.from_database(session)` is called
   **Then** it loads all pattern_detection category parameters from the system_config table
   **And** falls back to hardcoded defaults for any missing parameters
   **And** returns a frozen PatternConfig dataclass

10. **Given** a PatternDetector initialized with a PatternConfig
    **When** detection methods run
    **Then** they use threshold and confidence values from the config instead of module-level constants
    **And** module-level constants remain as the DEFAULT values (backward compatibility)

11. **Given** no PatternConfig is provided to PatternDetector
    **When** PatternDetector() is constructed with no arguments
    **Then** it uses PatternConfig.defaults() automatically (backward compatible — all existing tests pass unchanged)

12. **Given** the database/seeds/system_config.sql file
    **When** it is applied to the database
    **Then** it inserts all 32+ pattern detection parameters with correct values, types, categories, min/max ranges, and descriptions
    **And** uses ON CONFLICT DO NOTHING for safe re-runs

## Tasks / Subtasks

- [x] Create `PatternConfig` frozen dataclass in `backend/core/pattern_detector.py` (AC: #8-11)
  - [x] Fields for all 32 existing constants + new fake breakout constants (total ~35 fields)
  - [x] `@classmethod defaults()` returning PatternConfig with current hardcoded values
  - [x] `@classmethod from_database(session)` loading from system_config table with fallback to defaults
  - [x] Frozen for thread safety

- [x] Refactor `PatternDetector.__init__` to accept optional `PatternConfig` (AC: #10-11)
  - [x] `__init__(self, config: PatternConfig | None = None)` — defaults to `PatternConfig.defaults()`
  - [x] Store as `self.config` (immutable, thread-safe)
  - [x] Update class docstring

- [x] Refactor all detection methods to read from `self.config` instead of module-level constants (AC: #10)
  - [x] `detect_single_patterns` and its 4 private detectors: read from self.config
  - [x] `detect_dual_patterns` and its 4 private detectors: read from self.config
  - [x] `detect_triple_patterns` and its 4 private detectors: read from self.config
  - [x] `detect_chart_patterns` and its helpers/detectors: read from self.config
  - [x] Module-level constants remain unchanged (backward compat, used by PatternConfig.defaults())

- [x] Create `database/seeds/system_config.sql` with all pattern detection parameters (AC: #12)
  - [x] INSERT for all 32 existing constants with category='pattern_detection'
  - [x] INSERT for new fake breakout constants
  - [x] Each row: parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable
  - [x] ON CONFLICT (parameter_name) DO NOTHING for idempotent re-runs

- [x] Add fake breakout confidence and threshold constants (AC: #1-5)
  - [x] FAKE_BREAKOUT_CONFIDENCE = 85
  - [x] FAKE_BREAKOUT_TOLERANCE = Decimal("0.002") — 0.2% tolerance for "closing back within"

- [x] Implement `detect_fake_breakouts()` on `PatternDetector` (AC: #1-7)
  - [x] Method signature: `detect_fake_breakouts(self, prev_candle: CandleData, curr_candle: CandleData, support_levels: list[Decimal], resistance_levels: list[Decimal]) -> list[ChartPatternResult]`
  - [x] Same-candle detection on curr_candle: wick breaks level but close is within
  - [x] Next-candle detection: prev_candle closes beyond level, curr_candle closes back within
  - [x] Direction: SHORT for failed upward breakout, LONG for failed downward breakout
  - [x] S/R in result: broken level + reversal close level
  - [x] Debug logging consistent with existing patterns
  - [x] Dispatch pattern not needed here (single detector, but checks multiple levels)

- [x] Create `tests/test_fake_breakout_detector.py` with comprehensive tests (AC: #1-7)
  - [x] Test: same-candle fake breakout above resistance → SHORT
  - [x] Test: same-candle fake breakout below support → LONG
  - [x] Test: next-candle fake breakout above resistance → SHORT
  - [x] Test: next-candle fake breakout below support → LONG
  - [x] Test: candle breaks level and stays beyond → no detection (legitimate breakout)
  - [x] Test: candle doesn't break any level → empty list
  - [x] Test: empty S/R level lists → empty list, no crash
  - [x] Test: multiple levels broken simultaneously → multiple results
  - [x] Test: confidence score is 85
  - [x] Test: ChartPatternResult fields all present
  - [x] Test: symbol and timeframe propagated correctly
  - [x] Test: performance — <10ms per call
  - [x] Test: concurrent detection with ThreadPoolExecutor (thread safety)

- [x] Create `tests/test_pattern_config.py` with PatternConfig tests (AC: #8-12)
  - [x] Test: PatternConfig.defaults() returns all fields with correct default values
  - [x] Test: PatternConfig is frozen (immutable)
  - [x] Test: PatternDetector() with no args uses defaults (backward compat)
  - [x] Test: PatternDetector(config=custom) uses custom config values
  - [x] Test: Custom config changes detection behavior (e.g., different confidence score)
  - [x] Test: from_database() with mocked session loads values correctly
  - [x] Test: from_database() falls back to defaults for missing params
  - [x] Test: All existing single/dual/triple/chart pattern tests still pass (regression)

- [x] Verify all existing tests pass unchanged with default config (AC: #11)
  - [x] Run full test suite — all 422 tests pass (383 existing + 39 new) without modification
  - [x] PatternDetector() with no args produces identical results to before

## Dev Notes

### Critical Architecture Requirements

**Technology Stack:**
- **Pattern Detection:** Pure-Python ratio-based detection (same approach as Stories 2.1-2.4). No TA-Lib.
- **Data Processing:** Use `Decimal` for ALL price calculations (financial precision), NOT floats
- **Configuration:** system_config table (PostgreSQL) for runtime-configurable parameters
- **Thread Safety:** PatternConfig is frozen dataclass. PatternDetector stores immutable config — thread-safe.

**IMPORTANT Design Decisions:**

1. **PatternConfig frozen dataclass (NOT a dict):**
   - Type-safe, immutable, IDE-friendly
   - Fields mirror all module-level constants (32 existing + ~3 new fake breakout)
   - `@classmethod defaults()` — returns hardcoded defaults (no DB needed)
   - `@classmethod from_database(session)` — loads from system_config, falls back to defaults
   - Frozen for thread safety: once created, cannot be modified

2. **PatternDetector backward compatibility is CRITICAL:**
   - `PatternDetector()` with no args MUST work identically to current behavior
   - All 108 existing tests (37 single + 39 dual + 32 triple + 29 chart = 137... wait 383 total) must pass WITHOUT changes
   - Module-level constants REMAIN as defaults — they're used by `PatternConfig.defaults()`
   - Only the detection methods change from reading `MODULE_CONSTANT` to `self.config.field_name`

3. **Database integration via classmethod, NOT in __init__:**
   - `PatternConfig.from_database(session)` handles DB loading
   - PatternDetector.__init__ just takes a PatternConfig object
   - Keeps PatternDetector free of DB dependencies (testable without DB)
   - The caller (scanner, trade manager) is responsible for creating the config

4. **Fake breakout needs S/R levels as INPUT:**
   - Unlike other pattern detectors which work purely on candle data
   - S/R levels come from: chart patterns (Story 2.4), support_resistance.py (future epic), or manually
   - Method signature: `detect_fake_breakouts(prev, curr, support_levels, resistance_levels)`
   - Uses `ChartPatternResult` (has support_level, resistance_level fields)

5. **Fake breakout detection logic:**
   ```python
   # Same-candle fake breakout ABOVE resistance:
   # curr_candle.high > resistance_level AND curr_candle.close < resistance_level
   # → Direction: SHORT (failed upward breakout, trapped longs)
   # support_level = curr_candle.close, resistance_level = broken level

   # Same-candle fake breakout BELOW support:
   # curr_candle.low < support_level AND curr_candle.close > support_level
   # → Direction: LONG (failed downward breakout, trapped shorts)
   # support_level = broken level, resistance_level = curr_candle.close

   # Next-candle fake breakout ABOVE resistance:
   # prev_candle.close > resistance_level AND curr_candle.close < resistance_level
   # → Direction: SHORT

   # Next-candle fake breakout BELOW support:
   # prev_candle.close < support_level AND curr_candle.close > support_level
   # → Direction: LONG
   ```

**PatternConfig field mapping (existing constants → config fields):**
```python
@dataclass(frozen=True)
class PatternConfig:
    # Single-candle thresholds
    small_body_max_ratio: Decimal = Decimal("0.30")
    long_shadow_min_ratio: Decimal = Decimal("2.0")
    short_shadow_max_ratio: Decimal = Decimal("0.10")
    doji_tolerance: Decimal = Decimal("0.001")
    marubozu_body_min_ratio: Decimal = Decimal("0.90")

    # Single-candle confidence
    hammer_confidence: int = 55
    shooting_star_confidence: int = 55
    doji_confidence: int = 40
    marubozu_confidence: int = 60

    # Dual-candle confidence
    bullish_engulfing_confidence: int = 65
    bearish_engulfing_confidence: int = 65
    piercing_pattern_confidence: int = 65
    dark_cloud_cover_confidence: int = 65

    # Dual-candle thresholds
    piercing_penetration_ratio: Decimal = Decimal("0.5")

    # Triple-candle confidence
    morning_star_confidence: int = 75
    evening_star_confidence: int = 75
    three_white_soldiers_confidence: int = 75
    three_black_crows_confidence: int = 75

    # Triple-candle thresholds
    star_first_body_min_ratio: Decimal = Decimal("0.50")
    star_small_body_ratio: Decimal = Decimal("0.30")
    star_penetration_ratio: Decimal = Decimal("0.5")
    soldiers_min_body_ratio: Decimal = Decimal("0.50")

    # Chart pattern confidence
    double_top_confidence: int = 80
    double_bottom_confidence: int = 80
    head_and_shoulders_confidence: int = 80
    triangle_breakout_confidence: int = 80

    # Chart pattern thresholds
    swing_window_size: int = 5
    price_similarity_tolerance: Decimal = Decimal("0.015")
    shoulder_height_tolerance: Decimal = Decimal("0.02")
    min_chart_pattern_candles: int = 20
    max_chart_pattern_candles: int = 50
    triangle_min_touch_points: int = 4

    # Fake breakout (NEW)
    fake_breakout_confidence: int = 85
    fake_breakout_tolerance: Decimal = Decimal("0.002")
```

**Refactoring pattern for detection methods:**
```python
# BEFORE (reading module constant):
if body_ratio > SMALL_BODY_MAX_RATIO:
    return None

# AFTER (reading from self.config):
if body_ratio > self.config.small_body_max_ratio:
    return None
```

**system_config seed data format:**
```sql
INSERT INTO system_config (parameter_name, parameter_value, data_type, category, min_value, max_value, default_value, description, is_editable)
VALUES
    ('hammer_confidence', '55', 'int', 'pattern_detection', 0, 100, '55', 'Base confidence for Hammer pattern', TRUE),
    ('small_body_max_ratio', '0.30', 'float', 'pattern_detection', 0.05, 0.50, '0.30', 'Max body/range ratio for small body patterns', TRUE),
    ...
ON CONFLICT (parameter_name) DO NOTHING;
```

### Existing Infrastructure (MUST integrate with)

1. **Pattern Detector** (`backend/core/pattern_detector.py`, 928 lines): Contains Direction enum, CandleData, PatternResult, ChartPatternResult dataclasses, PatternDetector class with 4 public detect methods, 16 private detectors, 3 static helpers, 32 module-level constants. Story 2.5 adds PatternConfig dataclass, refactors PatternDetector to use config, and adds fake breakout detection.

2. **system_config table** (`database/schemas/system_config.sql`): Has parameter_name (UNIQUE), parameter_value, data_type ('int','float','bool','string','json'), category, min_value, max_value, default_value, description, is_editable. Currently has 5 rows for risk_management and system categories.

3. **database/seeds/** directory: Exists but is currently empty. Story 2.5 creates the first seed file.

4. **config.py** (`backend/core/config.py`): Pydantic BaseSettings loading from .env file. NOT used for pattern detection config — that's separate via system_config table. Do NOT modify config.py.

5. **Existing test files** (137 pattern tests + others = 383 total): All must pass unchanged when PatternDetector() is constructed with no args.

### Patterns to Follow

1. **Same file, same class**: Add PatternConfig and fake breakout methods to existing `pattern_detector.py`
2. **Frozen dataclass**: PatternConfig must be `@dataclass(frozen=True)` for thread safety
3. **Backward compatibility**: `PatternDetector()` with no args must work identically
4. **Decimal arithmetic**: All price calculations use Decimal
5. **Debug logging**: Consistent with existing patterns
6. **Test organization**: Separate test files for fake breakout and pattern config
7. **Dispatch pattern not needed**: Fake breakout is a single detector checking multiple levels (not a tuple of detectors)
8. **Unused params prefix**: Use `_` prefix per project convention

### Patterns to AVOID

1. DO NOT create new files for detection — extend `pattern_detector.py`
2. DO NOT modify existing test files — all must pass unchanged
3. DO NOT import database/SQLAlchemy into pattern_detector.py at module level — use conditional import inside `from_database` classmethod or accept a generic dict
4. DO NOT remove module-level constants — they remain as the canonical defaults
5. DO NOT use float for price calculations — use Decimal
6. DO NOT modify config.py — pattern config is separate from env-based Settings
7. DO NOT create API endpoints — config API is Epic 14
8. DO NOT implement support_resistance.py — S/R levels are passed as parameters
9. DO NOT modify existing PatternResult or ChartPatternResult dataclasses
10. DO NOT make PatternDetector require a DB session — config loading happens OUTSIDE the detector
11. DO NOT break the existing dispatch pattern in detect methods — just change constant references to self.config
12. DO NOT implement ORB setup — that's Story 2.6
13. DO NOT integrate with confidence engine — that's Epic 3

### Scope Boundary

This story implements:
- **Fake breakout reversal detection**: Same-candle and next-candle fake breakouts against provided S/R levels
- **PatternConfig frozen dataclass**: All 32+ thresholds/confidence values configurable
- **PatternConfig.defaults()**: Returns hardcoded defaults
- **PatternConfig.from_database()**: Loads from system_config table with fallback
- **PatternDetector refactor**: Accept optional PatternConfig, read values from config
- **Seed file**: `database/seeds/system_config.sql` with all pattern detection parameters
- **Comprehensive tests**: Fake breakout tests + PatternConfig tests + full regression

**NOT in scope:** Single/dual/triple/chart patterns (done), ORB prep (2.6), support_resistance.py module, confidence engine (Epic 3), API endpoints for config editing (Epic 14), hot-reload mechanism, dashboard UI.

### Project Structure Notes

Files to modify:
```
backend/
├── core/
│   └── pattern_detector.py     (modify) - Add PatternConfig, refactor to use config, add detect_fake_breakouts()
```

Files to create:
```
database/
├── seeds/
│   └── system_config.sql       (new) - Seed data for all pattern detection parameters

tests/
├── test_fake_breakout_detector.py    (new) - Fake breakout detection tests
└── test_pattern_config.py            (new) - PatternConfig and configurable threshold tests
```

### References

- [Source: _bmad-output/planning-artifacts/epics.md - Lines 560-589: Story 2.5 acceptance criteria + additional configurable requirement]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 148-150: Zero hardcoded values, system_config for 150+ parameters]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 179-182: Configuration management, hot-reload, system_config table]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 1132-1210: ConfigManager singleton pattern]
- [Source: _bmad-output/planning-artifacts/architecture.md - Lines 4301-4306: Database access patterns]
- [Source: database/schemas/system_config.sql - Table schema with parameter_name, data_type, category, min/max, defaults]
- [Source: backend/core/pattern_detector.py - 928 lines, 32 constants, 4 public + 16 private + 3 static methods]
- [Source: backend/core/config.py - Pydantic BaseSettings, env-based, NOT for pattern config]
- [Source: _bmad-output/implementation-artifacts/2-4-chart-pattern-detection-double-top-bottom-h-s-triangles.md - Story 2.4 learnings]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No blocking issues encountered. All tests passed on first implementation attempt.

### Implementation Plan

1. **PatternConfig frozen dataclass** — 35 fields (32 existing + 2 fake breakout + 1 tolerance), `defaults()` and `from_database()` classmethods. Frozen for thread safety. DB loading via conditional import of sqlalchemy.text inside classmethod.
2. **PatternDetector refactor** — Added `__init__(config: PatternConfig | None = None)`. All 16 private detectors + 4 public detect methods now read from `self.config` instead of module-level constants.
3. **Fake breakout detection** — `detect_fake_breakouts()` checks same-candle (wick rejection) and next-candle (close reversal) against provided S/R levels. Returns ChartPatternResult with broken level + close price.
4. **Seed file** — 34 INSERT rows for all pattern_detection parameters with ON CONFLICT DO NOTHING.

### Completion Notes List

- PatternConfig.defaults() returns immutable config matching all 34 module-level constants
- PatternConfig.from_database(session) loads from system_config table, falls back to defaults for missing params
- PatternDetector() with no args is fully backward compatible — all 383 existing tests pass unchanged
- PatternDetector(config=custom) uses custom thresholds and confidence scores
- detect_fake_breakouts() handles same-candle and next-candle fake breakouts for both support and resistance
- Fake breakout confidence = 85 (highest tier)
- Performance: <10ms per call with 20 S/R levels
- Thread-safe: concurrent detection with ThreadPoolExecutor verified
- Total: 422 tests pass (383 existing + 22 PatternConfig + 17 fake breakout)

### File List

- `backend/core/pattern_detector.py` (modified) — Added PatternConfig frozen dataclass, FAKE_BREAKOUT constants, PatternDetector.__init__ with config, refactored all detection methods to use self.config, added detect_fake_breakouts()
- `database/seeds/system_config.sql` (new) — 34 pattern_detection parameter seed rows
- `tests/test_pattern_config.py` (new) — 22 tests for PatternConfig and configurable thresholds
- `tests/test_fake_breakout_detector.py` (new) — 17 tests for fake breakout detection

## Change Log

- 2026-03-08: Story created with comprehensive context. Two-part scope: (A) fake breakout reversal detection with S/R level inputs, (B) configurable PatternDetector thresholds via PatternConfig frozen dataclass + system_config DB seeds. Key decisions: PatternConfig frozen dataclass with defaults()/from_database() classmethods, PatternDetector backward compat via optional config param, fake breakout confidence at 85, ChartPatternResult reuse for S/R fields, module-level constants preserved as defaults.
- 2026-03-08: Implementation complete. PatternConfig (35 fields, frozen), PatternDetector refactored to use self.config, detect_fake_breakouts() for same-candle and next-candle reversals, seed file with 34 rows, 39 new tests (22 config + 17 fake breakout). 422 total tests pass, 0 regressions.
- 2026-03-08: Code review fixes — H1: tolerance now actually affects detection logic (was dead code), M1: updated module docstring, M2: simplified from_database() to use cls(**db_values), M3: added DB error handling with fallback to defaults, L1: removed unused pytest import. 422 tests pass, status → done.
