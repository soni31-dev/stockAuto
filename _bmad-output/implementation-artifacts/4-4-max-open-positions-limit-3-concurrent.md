# Story 4.4: Max Open Positions Limit (3 Concurrent)

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a risk manager,
I want no more than 3 positions open simultaneously per account,
So that each account remains manageable and focused.

## Acceptance Criteria

1. **Given** an account has open positions, **When** a new trade signal is distributed to that account, **Then** the system counts that account's current open positions
2. **And** if count >= that account's `max_open_positions` (default 3), the new trade is blocked for that account
3. **And** blocked trade logs reason: `"MAX_OPEN_POSITIONS_REACHED"` with account_name
4. **And** other accounts with available capacity can still take the same trade signal (account isolation)
5. **And** `max_open_positions` is configurable per account via `account_config` table (already seeded in Story 3A.5, default 3)
6. **And** position count check is performed before every new trade (before `check_symbol_allocation()` and `calculate_position_size()`)
7. **And** all position limit events are logged to audit trail with event_type `"POSITION_LIMIT_BLOCKED"`

## Tasks / Subtasks

- [x] Task 1: Create OpenPositionsResult frozen dataclass (AC: #1, #2, #3)
  - [x]1.1 Define `OpenPositionsResult` in `backend/core/risk_manager.py`
  - [x]1.2 Fields: `account_id` (str), `allowed` (bool), `current_open_count` (int), `max_allowed` (int), `block_reason` (str)
  - [x]1.3 All fields have defaults following frozen dataclass pattern from Stories 4.1-4.3

- [x] Task 2: Enhance `check_open_positions()` method (AC: #1, #2, #3, #4, #5, #6)
  - [x]2.1 Refactor existing `check_open_positions()` from `tuple[bool, str]` return to `OpenPositionsResult`
  - [x]2.2 Add `account_id` parameter for result tracking
  - [x]2.3 Accept optional `config: RiskConfig | None` parameter for per-account config override (same pattern as `check_symbol_allocation()`)
  - [x]2.4 If `config` is None, use `self.config`
  - [x]2.5 Return `OpenPositionsResult` with `current_open_count`, `max_allowed`, `allowed`, `block_reason`
  - [x]2.6 Block when `current_open_count >= config.max_open_positions`

- [x] Task 3: Create position limit audit logging (AC: #7)
  - [x]3.1 Add `audit_position_limit_event()` async function following `audit_symbol_allocation_event()` pattern
  - [x]3.2 Event type: `"POSITION_LIMIT_BLOCKED"` (only log when blocked, not on every pass-through)
  - [x]3.3 Include: account_id, current_open_count, max_allowed
  - [x]3.4 Wrap in try/except — never crash the system
  - [x]3.5 No audit event when trade passes position check

- [x] Task 4: Update existing tests + add comprehensive new tests (AC: all)
  - [x]4.1 Update 5 existing `TestCheckOpenPositions` tests to use new `OpenPositionsResult` return type
  - [x]4.2 Test `OpenPositionsResult` frozen dataclass: defaults, immutability, custom values
  - [x]4.3 Test per-account config: different max_open_positions for different accounts
  - [x]4.4 Test account isolation: account A at limit, account B has room
  - [x]4.5 Test zero current_open_count → always allowed
  - [x]4.6 Test negative current_open_count → treated as 0 (defensive)
  - [x]4.7 Test result fields populated: account_id, current_open_count, max_allowed
  - [x]4.8 Test audit logging for blocked trades (mock audit_trade_decision)
  - [x]4.9 Test no audit event when trade passes
  - [x]4.10 Test audit logging failure doesn't crash
  - [x]4.11 Verify all existing 126 risk_manager tests still pass (zero regressions)

## Dev Notes

### Technical Requirements

- **Position Count Check:** `current_open_count >= max_open_positions` → block. The count is provided by the caller as an integer — no positions/trades table exists yet (coming in Story 4.5+)
- **In-Memory Pattern:** Like Stories 4.2 and 4.3, the caller provides the current state (`current_open_count`). This story does NOT create or query a positions table
- **Trade Flow Ordering:** The trade flow calls checks in sequence: `check_daily_loss_limit()` → `check_open_positions()` → `check_symbol_allocation()` → `calculate_position_size()`. This story enhances step 2
- **Count Includes All Symbols/Timeframes:** Per PRD FR-0.4.4: "Position counting includes all symbols, all timeframes (1H SBIN + 15M RELIANCE + 5M INFY = 3 positions)"
- **No Position Queue:** PRD mentions optional position queue feature — NOT in MVP, do not implement
- **Negative Count Defense:** Clamp negative `current_open_count` to 0 (defensive, same pattern as Story 4.3's negative `current_exposure` clamp)

### Architecture Compliance

- **Module Location:** Extend `backend/core/risk_manager.py` — position limit check is part of risk management
- **Frozen Dataclass Pattern:** `OpenPositionsResult` follows `@dataclass(frozen=True)` with all fields defaulted, same as `PositionSizeResult`, `DailyLossResult`, `SymbolAllocationResult`
- **Block Reason Constant:** Keep existing `BLOCK_MAX_POSITIONS = "MAX_OPEN_POSITIONS_REACHED"` — established in Story 4.1. Note: Architecture doc defines `MAX_POSITIONS_REACHED` but codebase uses `MAX_OPEN_POSITIONS_REACHED`. Keep the existing constant for consistency
- **Config Already Present:** `max_open_positions` already exists in `RiskConfig` (default 3), `_DB_PARAM_MAP` (is_percentage=False, converted as `int`), `risk_config.sql` (3, min=1, max=10, is_editable=TRUE), `account_config_defaults.sql` (3), and `ConfigResolver.PER_ACCOUNT_PARAMETERS`. No config changes needed
- **Audit Pattern:** `audit_position_limit_event()` uses lazy import of `audit_trade_decision` wrapped in try/except (same as all previous audit functions)
- **Dependency Flow:** `api/ → core/ → services/ → models/`. Position check stays in `core/` and never imports from `api/` or `services/`

### Library & Framework Requirements

- **Python 3.11+** — `x | None` not `Optional[x]`, `list[x]` not `List[x]`
- **pytest + pytest-asyncio** — `@pytest.mark.asyncio` for audit test functions
- **No new dependencies** — this story uses only stdlib + existing project dependencies

### File Structure Requirements

```
MODIFIED FILES:
  backend/core/risk_manager.py          # Add OpenPositionsResult, enhance check_open_positions(), add audit_position_limit_event()
  tests/test_risk_manager.py            # Update 5 existing tests, add ~10 new position limit tests

NEW FILES:
  (none)

DO NOT CREATE:
  - No new API routes (position check is called internally by future trade_manager)
  - No new ORM models (positions/trades tables come in Stories 4.5+)
  - No frontend changes (dashboard position count is UI story)
  - No changes to risk_config.sql (max_open_positions already seeded)
  - No changes to account_config_defaults.sql (already seeded)
  - No changes to config_resolver.py (already registered)
  - No position queue feature (explicitly excluded per PRD: "NOT in MVP")
  - No separate position_limiter.py — everything goes in risk_manager.py per architecture
```

### Testing Requirements

- **Test file:** `tests/test_risk_manager.py` (extend existing)
- **Update existing tests:** The 5 tests in `TestCheckOpenPositions` must be updated for new `OpenPositionsResult` return type (previously returned `tuple[bool, str]`)
- **Test categories:**
  1. **Unit tests** for `OpenPositionsResult` — frozen dataclass, defaults, immutability
  2. **Unit tests** for enhanced `check_open_positions()` — allowed, blocked, custom limits
  3. **Per-account tests** — different accounts with different max_open_positions configs
  4. **Isolation tests** — one account at limit, another with room
  5. **Edge cases** — zero count, negative count (clamped)
  6. **Audit tests** — mock `audit_trade_decision`, verify event type for blocked; no event on pass-through
  7. **Audit error** — failure doesn't crash
- **Regression:** Run full `pytest tests/` to verify zero breakage of existing 126+ tests
- **TDD approach:** Write tests first (RED), implement (GREEN), refactor

### Project Structure Notes

- Alignment with unified project structure: `core/` for business logic
- `check_open_positions()` method stays on `RiskManager` class — it needs access to `self.config`
- `OpenPositionsResult` is defined in `risk_manager.py` alongside other result dataclasses
- No variances from established patterns

### Previous Story Intelligence

**Learnings from Story 4.3 (Per-Stock Allocation Limit):**

1. **Negative input defense (MEDIUM code review finding):** Story 4.3 added a defensive clamp for negative `current_exposure` to prevent allocation limit bypass. Apply same pattern: clamp negative `current_open_count` to 0

2. **Entry price guard (LOW code review finding):** Story 4.3 added guard for `entry_price <= 0`. For position count, there's no price — but validate that `current_open_count` is sane

3. **Refactored return type pattern:** Story 4.3 refactored `check_symbol_allocation()` from `tuple[bool, str]` to `SymbolAllocationResult`. Apply identical pattern: refactor `check_open_positions()` from `tuple[bool, str]` to `OpenPositionsResult`

4. **Per-account config via optional parameter:** Story 4.3 added optional `config: RiskConfig | None` parameter. Apply same pattern to `check_open_positions()`

5. **Updated 5 existing tests:** Story 4.3 updated 5 existing `TestCheckSymbolAllocation` tests for new return type while preserving test intent. Apply same approach to 5 existing `TestCheckOpenPositions` tests

6. **Audit only on limit hit:** Story 4.3's `audit_symbol_allocation_event()` returns early (no event) when trade passes without adjustment. Apply same: no audit on pass-through, only on block

7. **Architecture vs codebase naming:** Story 4.3 kept `BLOCK_MAX_ALLOCATION = "MAX_SYMBOL_ALLOCATION_REACHED"` despite architecture defining `STOCK_ALLOCATION_EXCEEDED`. For this story: keep `BLOCK_MAX_POSITIONS = "MAX_OPEN_POSITIONS_REACHED"` despite architecture defining `MAX_POSITIONS_REACHED`

**Learnings from Story 4.2 (Daily Loss Limit):**

8. **Ordering bug prevention:** Ensure no ordering in the check logic where a passing condition short-circuits before a blocking condition

9. **All frozen dataclass fields need defaults:** For backward compatibility and test convenience

10. **Test mock target:** Tests must patch `backend.utils.audit.audit_trade_decision` (the actual module)

### Git Intelligence

**Recent commit patterns:**
```
6bb92ed - feat: Story 3.5 - Base Confidence Score Calculation
e718f45 - feat: Story 3.4 - Timeframe-Specific EMA Configuration
2d815f2 - feat: Story 3.3 - Timeframe-Specific Exit Windows
6f5db88 - fix: Story 3.2 code review - remove unused imports, add per-symbol error handling
802b2b0 - feat: Story 3.2 - Timeframe Priority Hierarchy Enforcement
```

**Conventions to follow:**
- Commit message format: `feat: Story 4.4 - Max Open Positions Limit (3 Concurrent)`
- Code review fixes use: `fix: Story 4.4 code review - <description>`

**Codebase state:**
- `risk_manager.py` currently ~835 lines with: `RiskConfig`, `PositionSizeResult`, `DailyLossResult`, `SymbolAllocationResult`, `DailyPnLTracker`, `RiskManager`, `audit_position_sizing()`, `audit_daily_loss_event()`, `audit_symbol_allocation_event()`
- `test_risk_manager.py` has 126 tests across multiple test classes (98 from Stories 4.1/4.2 + 28 from Story 4.3)
- Existing `check_open_positions()` returns `tuple[bool, str]` — must be refactored to return `OpenPositionsResult`
- Existing `TestCheckOpenPositions` has 5 tests asserting `tuple[bool, str]` — must be updated

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-4-Story-4.4] — Max open positions acceptance criteria, account isolation
- [Source: _bmad-output/planning-artifacts/prd.md#FR-0.4.4] — Position count check, MAX_OPEN_POSITIONS range [1-5], position queue excluded
- [Source: _bmad-output/planning-artifacts/prd.md#Configuration-Parameters] — MAX_OPEN_POSITIONS=3, range [1-5]
- [Source: _bmad-output/planning-artifacts/architecture.md#Error-Codes] — MAX_POSITIONS_REACHED (architecture), codebase uses MAX_OPEN_POSITIONS_REACHED
- [Source: backend/core/risk_manager.py#L37] — Existing `BLOCK_MAX_POSITIONS = "MAX_OPEN_POSITIONS_REACHED"`
- [Source: backend/core/risk_manager.py#L634-644] — Existing `check_open_positions()` placeholder
- [Source: tests/test_risk_manager.py#L548-578] — Existing `TestCheckOpenPositions` 5 tests
- [Source: database/seeds/risk_config.sql#L17] — `max_open_positions` 3, min=1, max=10
- [Source: database/seeds/account_config_defaults.sql#L19] — `max_open_positions` = '3' per-account
- [Source: backend/services/config_resolver.py#L23] — PER_ACCOUNT_PARAMETERS includes max_open_positions
- [Source: backend/utils/audit.py] — audit_trade_decision async function pattern
- [Source: _bmad-output/implementation-artifacts/4-3-per-stock-allocation-limit-20-max.md] — Previous story dev notes, code review findings

### Latest Tech Information

- No new libraries or APIs needed for this story
- Python 3.11+ stdlib only
- pytest-asyncio (0.23+) for async audit tests

### Anti-Pattern Prevention

- **DO NOT** change `BLOCK_MAX_POSITIONS` value — keep `"MAX_OPEN_POSITIONS_REACHED"` consistent with Story 4.1
- **DO NOT** create a positions table or ORM model — position count uses caller-provided `current_open_count`
- **DO NOT** create API endpoints — position check is internal, called by future trade_manager
- **DO NOT** modify `risk_config.sql` or `account_config_defaults.sql` — config is already seeded
- **DO NOT** modify `config_resolver.py` — `max_open_positions` already registered
- **DO NOT** import from `api/` or `services/` — position check is pure `core/` business logic
- **DO NOT** use `Optional[X]` — use `X | None` (Python 3.11+ style)
- **DO NOT** hardcode position limit — always read from `config.max_open_positions`
- **DO NOT** break the 5 existing position limit tests — update their assertions for new return type but keep test intent identical
- **DO NOT** implement position queue feature — PRD says "NOT in MVP"
- **DO NOT** create a separate PositionLimiter class — enhance the existing `RiskManager.check_open_positions()` method
- **DO NOT** add force-close logic for limit exceeded despite check — that's a trade_manager concern per PRD error handling

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None

### Completion Notes List

- TDD approach: 13 new tests written first (RED), then implementation (GREEN)
- All 140 risk_manager tests pass (126 existing + 14 Story 4.4)
- Full regression: 1072 passed, 2 skipped, 0 failed
- Refactored `check_open_positions()` from `tuple[bool, str]` return to `OpenPositionsResult`
- Updated 5 existing Story 4.1 tests for new return type (test intent preserved)
- Added `OpenPositionsResult` frozen dataclass with 5 fields (all defaulted)
- Added `audit_position_limit_event()` with POSITION_LIMIT_BLOCKED event type (no event on pass-through)
- Per-account config support via optional `config` parameter
- Defensive clamp for negative `current_open_count` to 0
- No new files created, no config changes needed
- Code review: 0 HIGH, 0 MEDIUM, 2 LOW findings — both fixed:
  - F1 (LOW): Added `all_dimension_scores` assertion to audit test
  - F2 (LOW): Added `max_open_positions=1` boundary test

### Change Log

- `backend/core/risk_manager.py`: Added `OpenPositionsResult` frozen dataclass; refactored `check_open_positions()` from `tuple[bool, str]` to `OpenPositionsResult` with per-account config support, negative count clamp; added `audit_position_limit_event()` async function
- `tests/test_risk_manager.py`: Updated 5 existing `TestCheckOpenPositions` tests for new return type; added 3 `TestOpenPositionsResult` tests, 8 `TestEnhancedCheckOpenPositions` tests, 3 `TestAuditPositionLimitEvent` tests (code review: +1 boundary test, +1 audit assertion)

### File List

- `backend/core/risk_manager.py` (modified)
- `tests/test_risk_manager.py` (modified)
