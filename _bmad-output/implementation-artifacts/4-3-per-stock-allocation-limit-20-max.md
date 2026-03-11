# Story 4.3: Per-Stock Allocation Limit (20% Max)

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a risk manager,
I want no more than 20% of an account's capital allocated to a single stock,
So that concentration risk is limited per account.

## Acceptance Criteria

1. **Given** an account's capital is known and a new position is being sized for that account, **When** the position size is calculated, **Then** the system checks that account's total exposure to that symbol (including open positions for that account only)
2. **And** position size is capped such that total symbol exposure <= that account's `max_symbol_allocation_pct` (default 20%) of that account's capital
3. **And** if the cap is hit, the trade is either sized down to fit within the allocation limit or blocked entirely if the minimum viable position still exceeds the limit
4. **And** blocked trades log reason: `"MAX_SYMBOL_ALLOCATION_REACHED"` with account_name
5. **And** the same stock can be held by multiple accounts simultaneously (each account's allocation is independent)
6. **And** `max_symbol_allocation_pct` is configurable per account via `account_config` table (already seeded in Story 3A.5, default 20.0)
7. **And** allocation check is performed before every order placement
8. **And** allocation events are logged to audit trail with event_type `"SYMBOL_ALLOCATION_BLOCKED"` or `"SYMBOL_ALLOCATION_SIZED_DOWN"`

## Tasks / Subtasks

- [x] Task 1: Create SymbolAllocationResult frozen dataclass (AC: #1, #2, #3)
  - [x]1.1 Define `SymbolAllocationResult` in `backend/core/risk_manager.py`
  - [x]1.2 Fields: `symbol` (str), `account_id` (str), `allowed` (bool), `original_quantity` (int), `adjusted_quantity` (int), `new_position_value` (Decimal), `current_exposure` (Decimal), `total_exposure` (Decimal), `max_allowed_exposure` (Decimal), `capital` (Decimal), `allocation_pct` (float), `limit_pct` (float), `sized_down` (bool), `block_reason` (str)
  - [x]1.3 All fields have defaults following frozen dataclass pattern from Story 4.1/4.2

- [x] Task 2: Enhance `check_symbol_allocation()` method (AC: #1, #2, #3, #4, #5)
  - [x]2.1 Refactor existing `check_symbol_allocation()` from `tuple[bool, str]` return to `SymbolAllocationResult`
  - [x]2.2 Add `symbol`, `account_id`, `entry_price`, `original_quantity` parameters
  - [x]2.3 Calculate `new_position_value = entry_price * Decimal(original_quantity)`
  - [x]2.4 Calculate `max_allowed_exposure = capital * Decimal(str(config.max_symbol_allocation_pct))`
  - [x]2.5 If `current_exposure + new_position_value <= max_allowed_exposure` → allowed, return full quantity
  - [x]2.6 If `current_exposure >= max_allowed_exposure` → blocked entirely (no room for any shares)
  - [x]2.7 Size-down logic: `remaining_room = max_allowed_exposure - current_exposure`, `adjusted_quantity = int(remaining_room / entry_price)`, if `adjusted_quantity >= 1` → sized down, else → blocked
  - [x]2.8 Use `Decimal` for all monetary calculations (never float)
  - [x]2.9 Compute `allocation_pct = float(total_exposure / capital)` for reporting

- [x] Task 3: Add per-account config support to allocation check (AC: #5, #6)
  - [x]3.1 Accept optional `config: RiskConfig | None` parameter — if provided, use its `max_symbol_allocation_pct`, else use `self.config`
  - [x]3.2 This enables callers to pass account-specific RiskConfig loaded via `RiskConfig.from_database(account_id, session)`
  - [x]3.3 Each account's allocation is independently tracked (account isolation)

- [x] Task 4: Create allocation audit logging (AC: #8)
  - [x]4.1 Add `audit_symbol_allocation_event()` async function following `audit_position_sizing()` pattern
  - [x]4.2 Event types: `"SYMBOL_ALLOCATION_BLOCKED"` (blocked), `"SYMBOL_ALLOCATION_SIZED_DOWN"` (reduced)
  - [x]4.3 Include: symbol, account_id, original_quantity, adjusted_quantity, allocation_pct, limit_pct, current_exposure, capital
  - [x]4.4 Wrap in try/except — never crash the system
  - [x]4.5 Only log when allocation check actually limits the trade (not on every pass-through)

- [x] Task 5: Update existing tests + add comprehensive new tests (AC: all)
  - [x]5.1 Update 5 existing `TestCheckSymbolAllocation` tests to use new `SymbolAllocationResult` return type
  - [x]5.2 Test size-down: position reduced to fit within allocation limit
  - [x]5.3 Test size-down to exactly 1 share: minimum viable position
  - [x]5.4 Test block when even 1 share exceeds remaining allocation
  - [x]5.5 Test block when current exposure already at limit
  - [x]5.6 Test per-account config: different accounts with different allocation limits
  - [x]5.7 Test account isolation: account A at limit, account B has room
  - [x]5.8 Test zero capital → blocked
  - [x]5.9 Test allocation_pct calculation accuracy
  - [x]5.10 Test with high-price stocks (e.g., MRF at Rs 100,000+)
  - [x]5.11 Test audit logging for blocked trades (mock audit_trade_decision)
  - [x]5.12 Test audit logging for sized-down trades
  - [x]5.13 Test audit logging failure doesn't crash
  - [x]5.14 Test no audit event when trade passes allocation check without reduction
  - [x]5.15 Verify all existing 98 risk_manager tests still pass (zero regressions)

## Dev Notes

### Technical Requirements

- **Allocation Formula:** `(current_exposure + new_position_value) <= (capital * max_symbol_allocation_pct)` where `max_symbol_allocation_pct` defaults to 0.20 (20%)
- **Position Value Calculation:** `new_position_value = entry_price * Decimal(quantity)` — use entry_price since live market price may not be available at sizing time
- **Size-Down Logic:** When full quantity exceeds allocation, calculate max affordable quantity: `adjusted_quantity = int((max_allowed_exposure - current_exposure) / entry_price)`. If `adjusted_quantity >= 1`, use it. If `adjusted_quantity < 1`, block the trade entirely
- **Current Exposure:** Provided by the caller as a `Decimal` — this is the sum of `(quantity * current_price)` for all open positions of the same symbol for that account. No positions/trades table exists yet (coming in Story 4.5+), so the caller must provide this value
- **In-Memory Pattern:** Like Story 4.2's `DailyPnLTracker`, this story does NOT create or query a positions table. The caller passes `current_exposure` for the symbol
- **Decimal Precision:** All monetary calculations use `decimal.Decimal`. Use `Decimal(str(float_value))` to convert config floats to Decimal (same pattern as Story 4.2's threshold comparison)
- **Allocation Check Ordering:** The trade flow calls these checks in sequence: `check_daily_loss_limit()` → `check_symbol_allocation()` → `check_open_positions()` → `calculate_position_size()`. This story only enhances step 2

### Architecture Compliance

- **Module Location:** Extend `backend/core/risk_manager.py` — allocation check is part of risk management
- **Frozen Dataclass Pattern:** `SymbolAllocationResult` follows `@dataclass(frozen=True)` with all fields defaulted, same as `PositionSizeResult` and `DailyLossResult`
- **Block Reason Constant:** Keep existing `BLOCK_MAX_ALLOCATION = "MAX_SYMBOL_ALLOCATION_REACHED"` — this matches the epic's specified log message. Note: Architecture doc defines `STOCK_ALLOCATION_EXCEEDED` but our codebase established `MAX_SYMBOL_ALLOCATION_REACHED` in Story 4.1. Keep the existing constant for consistency
- **Config Already Present:** `max_symbol_allocation_pct` already exists in `RiskConfig` (default 0.20), `_DB_PARAM_MAP` (is_percentage=True), `risk_config.sql` (20.0, min=5.0, max=50.0), `account_config_defaults.sql` (20.0), and `ConfigResolver.PER_ACCOUNT_PARAMETERS`. No config changes needed
- **Audit Pattern:** `audit_symbol_allocation_event()` uses lazy import of `audit_trade_decision` wrapped in try/except (same pattern as `audit_position_sizing()` and `audit_daily_loss_event()`)
- **Dependency Flow:** `api/ → core/ → services/ → models/`. Allocation check stays in `core/` and never imports from `api/` or `services/`

### Library & Framework Requirements

- **Python 3.11+** — `x | None` not `Optional[x]`, `list[x]` not `List[x]`
- **Decimal** — `from decimal import Decimal` for all monetary calculations
- **pytest + pytest-asyncio** — `@pytest.mark.asyncio` for audit test functions
- **No new dependencies** — this story uses only stdlib + existing project dependencies

### File Structure Requirements

```
MODIFIED FILES:
  backend/core/risk_manager.py          # Add SymbolAllocationResult, enhance check_symbol_allocation(), add audit_symbol_allocation_event()
  tests/test_risk_manager.py            # Update 5 existing tests, add ~15 new allocation tests

NEW FILES:
  (none)

DO NOT CREATE:
  - No new API routes (allocation check is called internally by future trade_manager)
  - No new ORM models (positions/trades tables come in Stories 4.5+)
  - No frontend changes (allocation dashboard display is UI story)
  - No changes to risk_config.sql (max_symbol_allocation_pct already seeded)
  - No changes to account_config_defaults.sql (already seeded)
  - No changes to config_resolver.py (already registered)
  - No separate allocation_checker.py — everything goes in risk_manager.py per architecture
```

### Testing Requirements

- **Test file:** `tests/test_risk_manager.py` (extend existing)
- **Update existing tests:** The 5 tests in `TestCheckSymbolAllocation` must be updated for new `SymbolAllocationResult` return type (previously returned `tuple[bool, str]`)
- **Test categories:**
  1. **Unit tests** for `SymbolAllocationResult` — frozen dataclass, defaults
  2. **Unit tests** for enhanced `check_symbol_allocation()` — pass-through, size-down, block
  3. **Size-down tests** — reduced quantity calculation, minimum 1 share, block when 0 shares
  4. **Boundary tests** — exactly at limit (allowed), just over limit (sized down or blocked)
  5. **Per-account tests** — different configs for different accounts
  6. **Isolation tests** — one account at limit, another with room
  7. **Edge cases** — zero capital, very high stock price, very small allocation limit
  8. **Audit tests** — mock `audit_trade_decision`, verify event types and data for blocked/sized-down
  9. **Audit edge cases** — no audit on pass-through, audit failure doesn't crash
- **Regression:** Run full `pytest tests/` to verify zero breakage of existing tests
- **TDD approach:** Write tests first (RED), implement (GREEN), refactor

### Project Structure Notes

- Alignment with unified project structure: `core/` for business logic
- `check_symbol_allocation()` method stays on `RiskManager` class — it needs access to `self.config`
- `SymbolAllocationResult` is defined in `risk_manager.py` alongside other result dataclasses
- No variances from established patterns

### Previous Story Intelligence

**Learnings from Story 4.2 (Daily Loss Limit):**

1. **Halted account bypass bug (HIGH):** Story 4.2 code review found that `_evaluate()` checked `daily_pnl >= 0` BEFORE `_halted_accounts`, allowing halted accounts to un-halt. For allocation: ensure the block/size-down logic has no similar ordering bugs where a passing condition short-circuits before a blocking condition

2. **Architecture vs codebase naming conflict:** Story 4.2 had `BLOCK_DAILY_LOSS_LIMIT` initially set to `"DAILY_LOSS_LIMIT_REACHED"` but architecture defines `"DAILY_LOSS_LIMIT_EXCEEDED"`. Fixed in code review. For Story 4.3: Keep existing `BLOCK_MAX_ALLOCATION = "MAX_SYMBOL_ALLOCATION_REACHED"` which was established in Story 4.1 and matches the epic's wording

3. **Decimal comparison for thresholds:** Story 4.2 refactored from float-on-float to `Decimal(str(...))` comparison. Apply same precision to allocation comparison: `total_exposure > Decimal(str(config.max_symbol_allocation_pct)) * capital`

4. **Dashboard status fields:** Story 4.2 code review required adding `loss_pct` and `warning_sent` to `get_all_account_status()`. For allocation result: include all computed fields (`allocation_pct`, `limit_pct`, `sized_down`) so callers have full data

5. **Audit try/except is mandatory:** Every audit function must wrap in try/except and swallow exceptions. Logger warning on failure

6. **Test mock target:** Tests must patch `backend.utils.audit.audit_trade_decision` (the actual module), not the lazy import path

7. **All frozen dataclass fields need defaults:** For backward compatibility and test convenience

**Learnings from Story 4.1 (Position Sizing):**

8. **Existing placeholder works correctly:** The current `check_symbol_allocation()` method (lines 479-494 of risk_manager.py) already has the basic logic. Enhance it — do NOT rewrite from scratch

9. **`Decimal(str(...))` pattern for config floats:** Use `Decimal(str(self.config.max_symbol_allocation_pct))` not `Decimal(self.config.max_symbol_allocation_pct)` to avoid float representation errors

10. **5 existing tests MUST be preserved:** `TestCheckSymbolAllocation` class has: `test_within_limit`, `test_exactly_at_limit`, `test_exceeds_limit`, `test_cumulative_exceeds_limit`, `test_custom_allocation_limit`. Update return type assertions but keep test intent identical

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
- Commit message format: `feat: Story 4.3 - Per-Stock Allocation Limit (20% Max)`
- Code review fixes use: `fix: Story 4.3 code review - <description>`

**Codebase state:**
- `risk_manager.py` currently ~659 lines with: `RiskConfig` (9 fields), `PositionSizeResult`, `DailyLossResult`, `DailyPnLTracker`, `RiskManager`, `audit_position_sizing()`, `audit_daily_loss_event()`
- `test_risk_manager.py` has 98 tests across multiple test classes (64 Story 4.1 + 34 Story 4.2)
- Existing `check_symbol_allocation()` returns `tuple[bool, str]` — must be refactored to return `SymbolAllocationResult`
- Existing `TestCheckSymbolAllocation` has 5 tests asserting `tuple[bool, str]` — must be updated

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-4-Story-4.3] — Per-stock allocation acceptance criteria, account isolation, size-down or block
- [Source: _bmad-output/planning-artifacts/prd.md#FR-0.4.3] — Allocation formula, position value calculation, allocation limit range 0.10-0.40
- [Source: _bmad-output/planning-artifacts/prd.md#Configuration-Parameters] — PER_STOCK_ALLOCATION_LIMIT_PCT=0.20, range [0.10-0.40]
- [Source: _bmad-output/planning-artifacts/architecture.md#Error-Codes] — STOCK_ALLOCATION_EXCEEDED (architecture), but codebase uses MAX_SYMBOL_ALLOCATION_REACHED
- [Source: _bmad-output/planning-artifacts/architecture.md#SystemConfig] — PER_STOCK_ALLOCATION_LIMIT_PCT validator range 0.10-0.40
- [Source: backend/core/risk_manager.py#L36] — Existing `BLOCK_MAX_ALLOCATION = "MAX_SYMBOL_ALLOCATION_REACHED"`
- [Source: backend/core/risk_manager.py#L479-494] — Existing `check_symbol_allocation()` placeholder
- [Source: tests/test_risk_manager.py#L480-533] — Existing `TestCheckSymbolAllocation` 5 tests
- [Source: database/seeds/risk_config.sql#L16] — `max_symbol_allocation_pct` 20.0, min=5.0, max=50.0
- [Source: database/seeds/account_config_defaults.sql] — `max_symbol_allocation_pct` = '20.0' per-account
- [Source: backend/services/config_resolver.py] — PER_ACCOUNT_PARAMETERS includes max_symbol_allocation_pct
- [Source: backend/utils/audit.py] — audit_trade_decision async function pattern
- [Source: _bmad-output/implementation-artifacts/4-2-daily-loss-limit-enforcement-3-max.md] — Previous story dev notes, code review findings

### Latest Tech Information

- **Decimal best practice (Python 3.11+):** Use `Decimal(str(value))` not `Decimal(float_value)` to avoid floating-point representation errors
- **Integer division with Decimal:** `int(Decimal("95000") / Decimal("500"))` yields `190` — Python truncates toward zero, which is correct for "round down to nearest integer" (no fractional shares)
- **pytest-asyncio (0.23+):** Use `@pytest.mark.asyncio` decorator for async test functions

### Anti-Pattern Prevention

- **DO NOT** change `BLOCK_MAX_ALLOCATION` value — keep `"MAX_SYMBOL_ALLOCATION_REACHED"` consistent with Story 4.1 and epic wording
- **DO NOT** use `float` for monetary/allocation calculations — always `Decimal`
- **DO NOT** create a positions table or ORM model — allocation uses caller-provided `current_exposure`
- **DO NOT** create API endpoints — allocation check is internal, called by future trade_manager
- **DO NOT** modify `risk_config.sql` or `account_config_defaults.sql` — config is already seeded
- **DO NOT** modify `config_resolver.py` — `max_symbol_allocation_pct` already registered
- **DO NOT** import from `api/` or `services/` — allocation check is pure `core/` business logic
- **DO NOT** use `Optional[X]` — use `X | None` (Python 3.11+ style)
- **DO NOT** hardcode allocation percentage — always read from `config.max_symbol_allocation_pct`
- **DO NOT** break the 5 existing allocation tests — update their assertions for new return type but keep test intent identical
- **DO NOT** create a separate SymbolAllocationChecker class — enhance the existing `RiskManager.check_symbol_allocation()` method
- **DO NOT** add emergency square-off logic — PRD mentions it but it's a future trade_manager concern, not a risk_manager concern

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None

### Completion Notes List

- TDD approach: 24 new tests written first (RED), then implementation (GREEN)
- All 126 risk_manager tests pass (98 existing + 28 Story 4.3)
- Full regression: 1058 passed, 2 skipped, 0 failed
- Refactored `check_symbol_allocation()` from `tuple[bool, str]` return to `SymbolAllocationResult` with full size-down logic
- Updated 5 existing Story 4.1 tests for new return type (test intent preserved, assertions updated)
- Added `SymbolAllocationResult` frozen dataclass with 14 fields (all defaulted)
- Added `audit_symbol_allocation_event()` with BLOCKED/SIZED_DOWN event types (no event on pass-through)
- Per-account config support via optional `config` parameter on `check_symbol_allocation()`
- No new files created, no config changes needed (all already seeded from Stories 3A.5 and 4.1)

### Change Log

- `backend/core/risk_manager.py`: Added `SymbolAllocationResult` frozen dataclass; refactored `check_symbol_allocation()` from `tuple[bool, str]` to `SymbolAllocationResult` with size-down logic, per-account config support, zero capital/quantity guards; added `audit_symbol_allocation_event()` async function
- `tests/test_risk_manager.py`: Updated 5 existing `TestCheckSymbolAllocation` tests for new return type; added 3 `TestSymbolAllocationResult` tests, 15 `TestEnhancedCheckSymbolAllocation` tests, 3 `TestAllocationPerAccountConfig` tests, 4 `TestAuditSymbolAllocationEvent` tests

**Code Review Fixes (2026-03-11):**
- Finding 1 (MEDIUM): Added defensive clamp for negative `current_exposure` to `Decimal("0")` in `check_symbol_allocation()` — prevents bypass of allocation limit via negative exposure values
- Finding 2 (MEDIUM): Added test `test_negative_current_exposure_clamped_to_zero` to verify the guard
- Finding 3 (LOW): Added test `test_blocked_result_shows_requested_position_value` documenting that `new_position_value` intentionally shows the requested trade value (for audit), not the adjusted zero
- Finding 4 (LOW): Added clarifying comment that `allocation_pct` is float for display/reporting only; actual limit comparison uses Decimal
- Finding 5 (LOW): Added `entry_price <= 0` guard — blocks trade with `BLOCK_MAX_ALLOCATION`; added tests `test_zero_entry_price_blocked` and `test_negative_entry_price_blocked`
- Tests: 126 passed (98 Story 4.1/4.2 + 28 Story 4.3), full regression 1058 passed

### File List

- `backend/core/risk_manager.py` (modified)
- `tests/test_risk_manager.py` (modified)
