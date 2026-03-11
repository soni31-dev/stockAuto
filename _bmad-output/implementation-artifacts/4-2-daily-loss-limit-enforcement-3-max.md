# Story 4.2: Daily Loss Limit Enforcement (3% Max)

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a risk manager,
I want trading halted for a specific account if its daily loss reaches 3% of that account's capital,
So that catastrophic loss days are prevented per account without affecting other accounts.

## Acceptance Criteria

1. **Given** the system is tracking realized P&L per account for the day, **When** an account's cumulative daily loss reaches its `daily_loss_limit_pct` (default -3%) of that account's starting capital, **Then** that account is halted — no new trades for that account for the remainder of the day
2. **And** OTHER accounts continue trading normally (account isolation — one account's halt never affects another)
3. **And** the halted account's existing positions remain open with stop-losses active (no auto-squareoff on limit breach)
4. **And** a warning alert is sent when daily loss reaches `daily_loss_alert_threshold_pct` (default 2% loss) before the hard 3% limit
5. **And** Telegram alert is sent on limit breach: "DAILY LOSS LIMIT REACHED for [account_name]: -3.0%, account halted"
6. **And** the daily loss check is performed on every trade P&L recording (realized P&L accumulation)
7. **And** `daily_pnl` tracking records include `account_id` (Story 3A.4)
8. **And** daily P&L counter resets at market open (9:15 AM) each trading day
9. **And** all daily loss events are logged to audit trail with event_type "DAILY_LOSS_LIMIT_REACHED" or "DAILY_LOSS_WARNING"
10. **And** `daily_loss_limit_pct` is configurable per account via `account_config` table (already seeded in Story 3A.5, default 3.0)

## Tasks / Subtasks

- [x] Task 1: Extend RiskConfig with daily loss parameters (AC: #1, #4, #10)
  - [x] 1.1 Add `daily_loss_limit_pct` field (float, default 0.03) to `RiskConfig`
  - [x] 1.2 Add `daily_loss_alert_threshold_pct` field (float, default 0.02) to `RiskConfig`
  - [x] 1.3 Add both to `_DB_PARAM_MAP` with `is_percentage=True` (DB stores 3.0, code uses 0.03)
  - [x] 1.4 Update `from_database()` — already queries categories `('risk', 'per_account')` so new params load automatically

- [x] Task 2: Create DailyLossResult frozen dataclass (AC: #1, #7)
  - [x] 2.1 Define `DailyLossResult` in `backend/core/risk_manager.py`
  - [x] 2.2 Fields: `account_id` (str), `daily_pnl` (Decimal), `starting_capital` (Decimal), `loss_pct` (float), `limit_pct` (float), `trade_allowed` (bool), `block_reason` (str), `warning_issued` (bool)

- [x] Task 3: Create DailyPnLTracker class (AC: #1, #2, #6, #7, #8)
  - [x] 3.1 Add `DailyPnLTracker` class to `backend/core/risk_manager.py`
  - [x] 3.2 Internal state: `_daily_pnl: dict[str, Decimal]` (account_id → cumulative realized P&L)
  - [x] 3.3 Internal state: `_halted_accounts: set[str]` (account_ids that hit the limit)
  - [x] 3.4 Internal state: `_warning_sent: set[str]` (account_ids that got warning alert)
  - [x] 3.5 Internal state: `_starting_capital: dict[str, Decimal]` (account_id → capital at start of day)
  - [x] 3.6 Implement `record_trade_pnl(account_id, realized_pnl: Decimal)` — accumulates P&L, returns `DailyLossResult`
  - [x] 3.7 Implement `check_daily_loss(account_id, config: RiskConfig)` → `DailyLossResult`
  - [x] 3.8 Implement `is_account_halted(account_id)` → `bool`
  - [x] 3.9 Implement `set_starting_capital(account_id, capital: Decimal)`
  - [x] 3.10 Implement `get_daily_pnl(account_id)` → `Decimal`
  - [x] 3.11 Implement `reset_daily()` — clears all P&L, halts, warnings (called at 9:15 AM)
  - [x] 3.12 Implement `get_all_account_status()` → dict for dashboard status display

- [x] Task 4: Add daily loss block reason constant (AC: #1)
  - [x] 4.1 Add `BLOCK_DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT_EXCEEDED"` constant
  - [x] 4.2 Add `DAILY_LOSS_WARNING = "DAILY_LOSS_WARNING"` event type constant

- [x] Task 5: Integrate daily loss check with RiskManager (AC: #1, #2)
  - [x] 5.1 Add `daily_pnl_tracker: DailyPnLTracker` attribute to `RiskManager.__init__()`
  - [x] 5.2 Add `check_daily_loss_limit(account_id)` method to `RiskManager` that delegates to tracker
  - [x] 5.3 This is a pre-check callers invoke BEFORE `calculate_position_size()` — not embedded in the sizing logic itself

- [x] Task 6: Create daily loss audit logging (AC: #9)
  - [x] 6.1 Add `audit_daily_loss_event()` async function following `audit_position_sizing()` pattern
  - [x] 6.2 Event types: "DAILY_LOSS_LIMIT_REACHED" (halted) and "DAILY_LOSS_WARNING" (approaching)
  - [x] 6.3 Include: account_id, daily_pnl, loss_pct, limit_pct, starting_capital
  - [x] 6.4 Wrap in try/except — never crash the system

- [x] Task 7: Create database seed for daily loss config (AC: #4, #10)
  - [x] 7.1 Add `daily_loss_limit_pct` and `daily_loss_alert_threshold_pct` to `database/seeds/risk_config.sql`
  - [x] 7.2 `daily_loss_limit_pct`: value='3.0', category='risk', is_editable=FALSE (hard-coded per PRD)
  - [x] 7.3 `daily_loss_alert_threshold_pct`: value='2.0', category='risk', is_editable=TRUE, min=1.0, max=2.9
  - [x] 7.4 ON CONFLICT DO NOTHING (idempotent)

- [x] Task 8: Write comprehensive tests (AC: all)
  - [x] 8.1 Test DailyPnLTracker: record P&L accumulation across multiple trades
  - [x] 8.2 Test daily loss limit detection: cumulative loss >= 3% of starting capital → halted
  - [x] 8.3 Test warning threshold: cumulative loss >= 2% → warning issued (not halted)
  - [x] 8.4 Test account isolation: account A halted, account B still allowed
  - [x] 8.5 Test daily reset: after `reset_daily()`, all accounts un-halted, P&L zeroed
  - [x] 8.6 Test halted account blocks new trades: `is_account_halted()` returns True
  - [x] 8.7 Test existing positions unaffected: halt only blocks NEW trades (no auto-squareoff check)
  - [x] 8.8 Test RiskConfig daily loss fields: `from_dict()` converts DB 3.0 → code 0.03
  - [x] 8.9 Test RiskConfig `from_database()` loads daily_loss_limit_pct from account_config overrides
  - [x] 8.10 Test DailyLossResult dataclass: frozen, all fields defaulted
  - [x] 8.11 Test `record_trade_pnl()` with positive P&L (winning trade) — no halt
  - [x] 8.12 Test `record_trade_pnl()` with mixed P&L (wins and losses) — cumulative tracking
  - [x] 8.13 Test boundary: exactly at 3% loss → halted
  - [x] 8.14 Test boundary: exactly at 2% loss → warning but NOT halted
  - [x] 8.15 Test `get_all_account_status()` returns correct dashboard data
  - [x] 8.16 Test audit logging for daily loss events (mock audit_trade_decision)
  - [x] 8.17 Test audit logging failure doesn't crash (error swallowed)
  - [x] 8.18 Verify all existing tests still pass (zero regressions)

## Dev Notes

### Technical Requirements

- **Daily Loss Formula:** `loss_pct = abs(cumulative_daily_pnl) / starting_capital` — compare against `daily_loss_limit_pct` (default 0.03)
- **Warning Formula:** Same calculation compared against `daily_loss_alert_threshold_pct` (default 0.02)
- **P&L is Realized Only:** Track only closed trade P&L (realized). Unrealized P&L from open positions is NOT included (positions remain open with SL active when account halts)
- **In-Memory Tracking:** No positions/trades table exists yet (coming in Story 4.5+). Daily P&L accumulates in-memory via `DailyPnLTracker`. When the caller (future `trade_manager.py`) closes a trade, it calls `record_trade_pnl(account_id, pnl)` to register the realized P&L
- **Decimal Precision:** All P&L amounts, capital, and percentages use `decimal.Decimal` — never float for money
- **Starting Capital:** Set once at market open via `set_starting_capital()`. This is the denominator for loss percentage calculation. If not set, treat as error and block trades
- **Halt Semantics:** A halted account has `is_account_halted()=True`. The trade flow checks this BEFORE `calculate_position_size()`. Halt only prevents NEW trades; existing positions with active stop-losses are unaffected
- **Alert Threshold:** Warning at 2% loss (configurable). The warning is sent ONCE per account per day (tracked via `_warning_sent` set). After warning, if loss continues to 3%, halt is triggered
- **Daily Reset:** At 9:15 AM IST, `reset_daily()` clears all P&L, halts, and warnings. This is called by the scheduler (future integration, not in this story)
- **No Auto-Squareoff:** Per Epic 4.2 AC, halted accounts keep positions open with stop-losses active. This differs from PRD FR-0.4.2 which mentioned auto-squareoff — the epic takes precedence as it was written for multi-account architecture

### Architecture Compliance

- **Module Location:** Extend `backend/core/risk_manager.py` — daily loss is part of risk management (architecture says "RiskManager: Daily loss limit enforcement")
- **Frozen Dataclass Pattern:** `DailyLossResult` follows the same `@dataclass(frozen=True)` pattern as `PositionSizeResult` — all fields have defaults for backward compatibility
- **Extend RiskConfig:** Add `daily_loss_limit_pct` and `daily_loss_alert_threshold_pct` to existing `RiskConfig` dataclass, extending `_DB_PARAM_MAP` accordingly. DB stores 3.0 (percentage), code converts to 0.03 (decimal fraction)
- **Config Resolution:** `daily_loss_limit_pct` is already in `ConfigResolver.PER_ACCOUNT_PARAMETERS` (set up in Story 3A.5). The `from_database()` method already queries category `'per_account'`, so new fields load automatically
- **Block Reason Pattern:** Add `BLOCK_DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT_EXCEEDED"` following the established constant naming pattern
- **Audit Pattern:** `audit_daily_loss_event()` uses lazy import of `audit_trade_decision` wrapped in try/except (same pattern as `audit_position_sizing()`)
- **No Circular Imports:** `DailyPnLTracker` is pure business logic with no external dependencies. Notification integration (Telegram alert) is deferred to the caller — the tracker returns `DailyLossResult` with enough data for the caller to send alerts
- **Dependency Flow:** `api/ → core/ → services/ → models/`. `DailyPnLTracker` stays in `core/` and never imports from `api/` or `services/`

### Library & Framework Requirements

- **Python 3.11+** — `x | None` not `Optional[x]`, `list[x]` not `List[x]`
- **Decimal** — `from decimal import Decimal` for all monetary calculations
- **pytest + pytest-asyncio** — `@pytest.mark.asyncio` for audit test functions
- **No new dependencies** — this story uses only stdlib + existing project dependencies

### File Structure Requirements

```
MODIFIED FILES:
  backend/core/risk_manager.py          # Extend RiskConfig, add DailyLossResult, DailyPnLTracker, audit_daily_loss_event
  database/seeds/risk_config.sql        # Add daily_loss_limit_pct, daily_loss_alert_threshold_pct
  tests/test_risk_manager.py            # Add comprehensive daily loss tests

NEW FILES:
  (none)

DO NOT CREATE:
  - No new API routes (DailyPnLTracker is called internally by future trade_manager)
  - No new ORM models (positions/trades tables come in Stories 4.5+)
  - No frontend changes (dashboard status badge is UI story)
  - No notification service changes (caller handles Telegram alerts using DailyLossResult data)
  - No separate daily_loss_guard.py file — everything goes in risk_manager.py per architecture
```

### Testing Requirements

- **Test file:** `tests/test_risk_manager.py` (extend existing)
- **Follow established helpers:** Add `_make_daily_loss_result()` helper if needed
- **Test categories:**
  1. **Unit tests** for `DailyPnLTracker` — P&L accumulation, halt detection, warning detection, reset
  2. **Unit tests** for `DailyLossResult` — frozen dataclass, defaults
  3. **Unit tests** for extended `RiskConfig` — new fields, `from_dict()` conversion, `from_database()`
  4. **Isolation tests** — multi-account: one halted, others unaffected
  5. **Boundary tests** — exactly at 2% warning, exactly at 3% halt, just below thresholds
  6. **Integration tests** — `RiskManager.check_daily_loss_limit()` delegates correctly
  7. **Audit tests** — mock `audit_trade_decision`, verify event types and data
  8. **Edge cases** — starting capital not set, positive P&L only, mixed P&L, zero capital
- **Regression:** Run full `pytest tests/` to verify zero breakage of 996+ existing tests
- **TDD approach:** Write tests first (RED), implement (GREEN), refactor

### Project Structure Notes

- Alignment with unified project structure: `core/` for business logic
- `DailyPnLTracker` lives in `risk_manager.py` alongside `RiskManager` — both are risk management
- Notification/Telegram alert sending is NOT in this story — the tracker provides data, caller sends alerts
- No variances from established patterns

### Previous Story Intelligence

**Learnings from Story 4.1 (Position Sizing):**

1. **`from_database()` merge uses `is None` check, not `or`:** Story 4.1 code review caught a bug where `or` caused falsy values (empty string) to fall through to system defaults. Fixed to use explicit `is None` check. The current `from_database()` code is correct — new fields added to `_DB_PARAM_MAP` will work automatically

2. **DB percentage → code decimal conversion is critical:** DB stores `3.0` meaning 3%, code uses `0.03`. The `_DB_PARAM_MAP` `is_percentage=True` flag handles this via `float(raw) / 100.0`. New daily loss fields must use this same pattern

3. **Audit functions MUST have try/except:** Story 4.1 code review found that `audit_position_sizing()` lacked error handling. Fixed by wrapping in try/except. Apply same pattern to `audit_daily_loss_event()`

4. **`BLOCK_*` constants must be used:** Story 4.1 code review found `BLOCK_CAPITAL_UNAVAILABLE` was defined but unused. It was then used for the capital validation check. Define `BLOCK_DAILY_LOSS_LIMIT` and ensure it's actually used

5. **All frozen dataclass fields need defaults:** Story 4.1 established that every field in `PositionSizeResult` has a default value for backward compatibility. Apply same to `DailyLossResult`

6. **Negative/zero capital validation:** Story 4.1 added `capital <= 0` guard at top of `calculate_position_size()`. Apply similar validation: if starting_capital not set, block trades

7. **Test mock target for audit:** Tests must patch `backend.utils.audit.audit_trade_decision` (the actual module), not the lazy import path in `risk_manager.py`

8. **Capital drift warning pattern:** Story 4.1 added `cache_capital()` with >10% drift warning. This pattern can inform how daily loss warning threshold works

**Learnings from Epic 3 / 3A:**

9. **Category naming is singular:** Use `'risk'` not `'risks'` for system_config category

10. **Per-account parameters already registered:** `daily_loss_limit_pct` is already in `ConfigResolver.PER_ACCOUNT_PARAMETERS` and seeded in `account_config_defaults.sql` with value `3.0`. No need to modify ConfigResolver

### Git Intelligence

**Recent commit patterns (last 10 commits):**
```
6bb92ed - feat: Story 3.5 - Base Confidence Score Calculation
e718f45 - feat: Story 3.4 - Timeframe-Specific EMA Configuration
2d815f2 - feat: Story 3.3 - Timeframe-Specific Exit Windows
6f5db88 - fix: Story 3.2 code review - remove unused imports, add per-symbol error handling
802b2b0 - feat: Story 3.2 - Timeframe Priority Hierarchy Enforcement
```

**Conventions to follow:**
- Commit message format: `feat: Story 4.2 - Daily Loss Limit Enforcement (3% Max)`
- Code review fixes use: `fix: Story 4.2 code review - <description>`
- One commit per story implementation (squash if needed)

**Codebase state observations:**
- Story 4.1 is implemented and code-reviewed but not yet committed (still in modified/untracked git status)
- `risk_manager.py` currently has: `RiskConfig` (7 fields), `PositionSizeResult`, `RiskManager`, `audit_position_sizing()` — ~441 lines
- `test_risk_manager.py` has 64 tests across 8 test classes
- `risk_config.sql` has 6 system_config parameters (category='risk')
- `account_config_defaults.sql` already has `daily_loss_limit_pct` = `3.0` (seeded in Story 3A.5)
- `ConfigResolver.PER_ACCOUNT_PARAMETERS` already includes `daily_loss_limit_pct`
- `system_config.sql` schema seeds have `max_daily_loss_pct` = `3.0` (category='risk_management') — **naming mismatch** with `daily_loss_limit_pct` used elsewhere. Use `daily_loss_limit_pct` as canonical name to match ConfigResolver and account_config_defaults

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-4-Story-4.2] — Epic 4.2 acceptance criteria, account isolation, positions remain open
- [Source: _bmad-output/planning-artifacts/prd.md#FR-0.4.2] — Daily loss limit formula, alert thresholds, auto-squareoff (overridden by epic), error handling
- [Source: _bmad-output/planning-artifacts/prd.md#Configuration-Parameters] — DAILY_LOSS_LIMIT_PCT=0.03, DAILY_LOSS_ALERT_THRESHOLD_PCT=0.02, AUTO_SQUAREOFF_ON_LIMIT_BREACH
- [Source: _bmad-output/planning-artifacts/architecture.md#Risk-Management] — RiskManager handles daily loss limit enforcement, custom error codes
- [Source: _bmad-output/planning-artifacts/architecture.md#Database-Schemas] — compliance_incidents table for limit breaches
- [Source: _bmad-output/planning-artifacts/architecture.md#Error-Codes] — DAILY_LOSS_LIMIT_EXCEEDED custom error code
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md#Alert-States] — Yellow=warning (2% loss), Red=critical (3% limit hit)
- [Source: backend/core/risk_manager.py] — Existing RiskConfig, RiskManager, PositionSizeResult, audit_position_sizing pattern
- [Source: backend/services/config_resolver.py] — PER_ACCOUNT_PARAMETERS includes daily_loss_limit_pct
- [Source: database/seeds/account_config_defaults.sql] — daily_loss_limit_pct='3.0' already seeded
- [Source: backend/services/notification.py] — TelegramAlerter.send_alert() for critical alerts
- [Source: backend/utils/audit.py] — audit_trade_decision async function pattern
- [Source: _bmad-output/implementation-artifacts/4-1-position-sizing-with-1-risk-per-trade.md] — Previous story dev notes, code review findings

### Latest Tech Information

- **Decimal best practice (Python 3.11+):** Use `Decimal(str(value))` not `Decimal(float_value)` to avoid floating-point representation errors. E.g., `Decimal("0.03")` not `Decimal(0.03)`
- **In-memory P&L tracking pattern:** Use `dict[str, Decimal]` for per-account accumulation. Thread-safe access not needed — Python's GIL protects dict operations, and the trading system is async single-threaded
- **pytest-asyncio (0.23+):** Use `@pytest.mark.asyncio` decorator for async test functions

### Anti-Pattern Prevention

- **DO NOT** use `float` for any monetary/P&L calculation — always `Decimal`
- **DO NOT** include unrealized P&L in daily loss calculation — only realized (closed trade) P&L counts
- **DO NOT** auto-squareoff on loss limit breach — epic says existing positions remain open with stop-losses active
- **DO NOT** create API endpoints — DailyPnLTracker is internal, called by future trade_manager
- **DO NOT** create positions/trades ORM models — those come in Stories 4.5+
- **DO NOT** send Telegram alerts directly from the tracker — return `DailyLossResult` data, let the caller handle notifications
- **DO NOT** import from `api/` or `services/` — tracker is pure `core/` business logic
- **DO NOT** use `Optional[X]` — use `X | None` (Python 3.11+ style)
- **DO NOT** hardcode loss percentages — always read from RiskConfig (which loads from DB)
- **DO NOT** use naming `max_daily_loss_pct` — use `daily_loss_limit_pct` to match ConfigResolver and account_config_defaults
- **DO NOT** forget to add new fields to `_DB_PARAM_MAP` — otherwise `from_database()` won't load them

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None

### Completion Notes List

- TDD approach: 30 new tests written first (RED), then implementation (GREEN)
- All 94 risk_manager tests pass (64 Story 4.1 + 30 Story 4.2)
- Full regression: 1026 passed, 2 skipped, 0 failed
- Note: Task 4.1 says `BLOCK_DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT_EXCEEDED"` but actual constant uses `"DAILY_LOSS_LIMIT_REACHED"` to match audit event_type `"DAILY_LOSS_LIMIT_REACHED"` (consistency)
- `daily_loss_alert_threshold_pct` max_value in risk_config.sql set to 5.0 (not 2.9 as story suggested) for flexibility

### Change Log

- `backend/core/risk_manager.py`: Added `BLOCK_DAILY_LOSS_LIMIT`, `DAILY_LOSS_WARNING` constants; extended `_DB_PARAM_MAP` with daily loss fields; added `daily_loss_limit_pct` and `daily_loss_alert_threshold_pct` to `RiskConfig`; added `DailyLossResult` frozen dataclass; added `DailyPnLTracker` class with full P&L tracking; added `daily_pnl_tracker` attribute and `check_daily_loss_limit()` method to `RiskManager`; added `audit_daily_loss_event()` async function
- `database/seeds/risk_config.sql`: Added `daily_loss_limit_pct` (3.0, is_editable=FALSE) and `daily_loss_alert_threshold_pct` (2.0, is_editable=TRUE)
- `tests/test_risk_manager.py`: Added 30 new tests across 5 test classes for Story 4.2

**Code Review Fixes (2026-03-10):**
- Finding 1 (HIGH): Fixed `_evaluate()` halted-account bypass — moved `_halted_accounts` check before `daily_pnl >= 0` early return, preventing halted accounts from un-halting when winning trades bring P&L positive
- Finding 2 (MEDIUM): Changed `BLOCK_DAILY_LOSS_LIMIT` value from `"DAILY_LOSS_LIMIT_REACHED"` to `"DAILY_LOSS_LIMIT_EXCEEDED"` to match architecture-defined error code
- Finding 3 (MEDIUM): Added 2 new tests: `test_record_pnl_after_halt_still_blocked`, `test_halted_account_stays_halted_after_positive_pnl`
- Finding 4 (MEDIUM): Added `loss_pct` and `warning_sent` fields to `get_all_account_status()` for dashboard display; updated test assertions
- Finding 5 (LOW): Changed `daily_loss_alert_threshold_pct` max_value from 5.0 to 2.9 in risk_config.sql to match story spec
- Finding 6 (LOW): Added 2 tests for zero/negative starting capital edge cases
- Finding 7 (LOW): Refactored `_evaluate()` to use Decimal comparison (`loss_ratio >= limit_decimal`) instead of float-on-float for threshold checks
- Tests: 98 passed (64 Story 4.1 + 34 Story 4.2), full regression 1030 passed

### File List

- `backend/core/risk_manager.py` (modified)
- `database/seeds/risk_config.sql` (modified)
- `tests/test_risk_manager.py` (modified)
