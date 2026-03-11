# Story 4.7: Time-Based Exit and Auto Square-Off

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trader,
I want all positions closed at 3:20 PM IST and new trades blocked from 3:00 PM,
So that I don't hold overnight risk or face market close penalties.

## Acceptance Criteria

1. **Given** the current IST time is evaluated, **When** time >= 15:00, **Then** new trade signals are blocked with reason `"NEW_TRADE_CUTOFF"` and the cutoff time is returned in the result
2. **Given** the current IST time is evaluated, **When** time >= 15:10 (auto_squareoff_time - warning_minutes), **Then** result indicates `should_warn=True` for upstream to send alerts
3. **Given** the current IST time is evaluated, **When** time >= 15:20, **Then** result indicates `should_squareoff=True` for upstream to trigger position closure
4. **Given** a square-off is triggered, **When** FYERS `exit_positions()` API is called, **Then** all open positions for that account are closed at market price and an `OrderResponse` is returned
5. **Given** an open position has a stop-loss order, **When** square-off is triggered, **Then** the SL order is canceled via FYERS `cancel_order()` before/during position exit
6. **Given** time-based exits occur, **When** audit logging runs, **Then** events are logged as `"TIME_BASED_EXIT"` for successful exits, `"TIME_BASED_EXIT_FAILED"` for failures, and `"NEW_TRADE_BLOCKED_EOD"` for blocked trades — each including account_id
7. **Given** market session config exists, **Then** `new_trade_cutoff_time`, `auto_squareoff_time`, and `auto_squareoff_warning_minutes` are configurable via system_config with PRD-specified defaults
8. **Given** the Position model, **When** a position is closed, **Then** `exit_price` and `exit_reason` columns are available to record how and why the position was closed

## Tasks / Subtasks

- [x] Task 1: TimeBasedExitResult frozen dataclass + market session config params (AC: #1, #2, #3, #7)
  - [x] 1.1 Define `TimeBasedExitResult` frozen dataclass in `backend/core/risk_manager.py` with fields: current_time_ist, cutoff_time, squareoff_time, warning_minutes, should_block_new_trades, should_warn, should_squareoff, block_reason, minutes_to_squareoff
  - [x] 1.2 Add market session defaults: `DEFAULT_NEW_TRADE_CUTOFF_TIME = "15:00"`, `DEFAULT_AUTO_SQUAREOFF_TIME = "15:20"`, `DEFAULT_AUTO_SQUAREOFF_WARNING_MINUTES = 10`
  - [x] 1.3 Add market session fields to `RiskConfig`: `new_trade_cutoff_time` (str, "15:00"), `auto_squareoff_time` (str, "15:20"), `auto_squareoff_warning_minutes` (int, 10)
  - [x] 1.4 Add `_DB_PARAM_MAP` entries for market session fields — `is_percentage=False`, time fields use string type, warning_minutes uses int. CRITICAL: `from_dict()` currently does `float(raw)` for non-percentage fields, which will fail on "15:00" strings. Add string-type field names to a check in `from_dict()` (similar to how `max_open_positions` is special-cased for int): `if field_name in ("new_trade_cutoff_time", "auto_squareoff_time"): kwargs[field_name] = raw` (store as-is, no conversion). For `auto_squareoff_warning_minutes`: add to the int check alongside `max_open_positions` and `max_quantity_sanity`
  - [x] 1.5 Add SQL seeds for market session params to `risk_config.sql` and `account_config_defaults.sql` with PRD ranges: `new_trade_cutoff_time` [HH:MM], `auto_squareoff_time` [HH:MM], `auto_squareoff_warning_minutes` [5-30]
  - [x] 1.6 Register market session params in `ConfigResolver.PER_ACCOUNT_PARAMETERS`

- [x] Task 2: evaluate_time_based_exit() method on RiskManager (AC: #1, #2, #3)
  - [x] 2.1 Method signature: `evaluate_time_based_exit(self, current_time_ist: datetime, config: RiskConfig | None = None) -> TimeBasedExitResult`
  - [x] 2.2 Parse cutoff_time and squareoff_time strings to `datetime.time` objects for comparison
  - [x] 2.3 Extract `current_time_ist.time()` for comparisons (only time component matters)
  - [x] 2.4 Square-off check: if current_time >= squareoff_time → `should_squareoff=True`, `should_block_new_trades=True`, `should_warn=True`
  - [x] 2.5 Warning check: if current_time >= (squareoff_time - warning_minutes) → `should_warn=True`
  - [x] 2.6 Cutoff check: if current_time >= cutoff_time → `should_block_new_trades=True`, `block_reason="NEW_TRADE_CUTOFF"`
  - [x] 2.7 Calculate `minutes_to_squareoff`: difference between squareoff_time and current_time (0 if past)
  - [x] 2.8 Guard: invalid time strings → return safe result with `should_block_new_trades=True` (fail-safe: block trades on config error)
  - [x] 2.9 Per-account config via optional `config` parameter (same pattern as Stories 4.3-4.6)

- [x] Task 3: FYERS exit_positions() method (AC: #4)
  - [x] 3.1 Add `exit_positions()` method to `FyersAuthManager`: `async def exit_positions(self) -> OrderResponse`
  - [x] 3.2 Calls `self._fyers_model.exit_positions()` (FYERS SDK method — exits ALL open positions at market)
  - [x] 3.3 Parse response: `{"s": "ok"}` → success, `{"s": "error", "message": "..."}` → failure
  - [x] 3.4 Guard: raise `AuthenticationError` if `_fyers_model is None`
  - [x] 3.5 Retry logic: retry up to 4 times on exception (5 total attempts per PRD, with logging each attempt)
  - [x] 3.6 Log all exit attempts for debugging

- [x] Task 4: FYERS cancel_order() method (AC: #5)
  - [x] 4.1 Add `cancel_order()` method to `FyersAuthManager`: `async def cancel_order(self, order_id: str) -> OrderResponse`
  - [x] 4.2 Calls `self._fyers_model.cancel_order(data={"id": order_id})` (FYERS SDK method)
  - [x] 4.3 Parse response: `{"s": "ok"}` → success, `{"s": "error", "message": "..."}` → failure
  - [x] 4.4 Guard: raise `AuthenticationError` if `_fyers_model is None`
  - [x] 4.5 No retry for cancel — single attempt (cancels are idempotent; if order already filled/cancelled, it's fine)

- [x] Task 5: Position model exit fields (AC: #8)
  - [x] 5.1 Add columns to `Position` model: `exit_price` (Numeric(12,4), nullable), `exit_reason` (String(50), nullable — e.g., "TIME_BASED_EXIT", "STOP_LOSS", "TRAILING_SL", "MANUAL", "KILL_SWITCH")
  - [x] 5.2 Add corresponding columns to `positions.sql` schema
  - [x] 5.3 Create migration SQL: `database/schemas/migrations/004_add_exit_columns.sql`

- [x] Task 6: Time-based exit audit logging (AC: #6)
  - [x] 6.1 Add `audit_time_based_exit_event()` async function in `risk_manager.py`
  - [x] 6.2 Accepts `TimeBasedExitResult` + `OrderResponse | None` + symbol + account_id — logs based on outcome
  - [x] 6.3 Event types: `"TIME_BASED_EXIT"` (positions closed successfully), `"TIME_BASED_EXIT_FAILED"` (exit_positions failed), `"NEW_TRADE_BLOCKED_EOD"` (trade blocked due to cutoff)
  - [x] 6.4 Include: symbol (or "ALL" for exit_positions), account_id, current_time, squareoff_time
  - [x] 6.5 No event when no action taken (before cutoff time, no warning)
  - [x] 6.6 Wrap in try/except — never crash the system

- [x] Task 7: Comprehensive tests (AC: all)
  - [x] 7.1 `TestTimeBasedExitResult`: frozen dataclass defaults, immutability, custom values
  - [x] 7.2 `TestRiskConfigMarketSession`: default fields, custom values, from_dict loading (string time fields, int warning_minutes)
  - [x] 7.3 `TestEvaluateTimeBasedExit`: before cutoff (all false), at cutoff (block only), at warning time (block + warn), at squareoff time (block + warn + squareoff), after squareoff, minutes_to_squareoff calculation, invalid time strings (fail-safe)
  - [x] 7.4 `TestEvaluateTimeBasedExitPerAccount`: config override with different times, None fallback
  - [x] 7.5 `TestFyersExitPositions`: mock `_fyers_model.exit_positions()`, success response, failure response, not-authenticated guard, retry on exception (5 attempts)
  - [x] 7.6 `TestFyersCancelOrder`: mock `_fyers_model.cancel_order()`, success, failure, not-authenticated guard
  - [x] 7.7 `TestPositionModelExitFields`: new columns exist with correct nullable defaults
  - [x] 7.8 `TestAuditTimeBasedExitEvent`: TIME_BASED_EXIT logged, TIME_BASED_EXIT_FAILED logged, NEW_TRADE_BLOCKED_EOD logged, no crash on failure, no event when no action
  - [x] 7.9 Verify all existing tests still pass (zero regressions)

## Dev Notes

### Technical Requirements

- **Time-Based Exit Evaluation:** Pure calculation function — given current IST datetime, compare against configurable cutoff/squareoff times and return what actions should be taken. The caller (future SessionManager/TradeManager) decides what to do with the result
- **IST Time Handling:** The method receives a `datetime` object that the caller is responsible for providing in IST. The method extracts `.time()` for comparisons. No timezone conversion inside the method — keep it pure
- **Time String Parsing:** Config stores times as "HH:MM" strings (e.g., "15:00", "15:20"). Parse to `datetime.time` objects using `datetime.strptime(time_str, "%H:%M").time()`. Invalid strings → fail-safe (block trades)
- **Warning Time Calculation:** `warning_time = squareoff_time - timedelta(minutes=warning_minutes)`. E.g., squareoff at 15:20 with 10 min warning → warn at 15:10
- **FYERS exit_positions():** The SDK method `exit_positions()` takes no data parameter — it closes ALL open positions for the authenticated session. Response: `{"s": "ok"/"error", "message": "..."}`
- **FYERS cancel_order():** The SDK method `cancel_order(data={"id": order_id})` cancels a specific order. Response: `{"s": "ok"/"error", "message": "..."}`
- **Exit Retry:** PRD specifies 5 attempts with 10-second intervals for exit_positions. Since we're building the building block (not the orchestrator), implement 5 total attempts in the method. The retry delay is NOT implemented inside the method (the caller/orchestrator handles timing) — just retry immediately on exception like modify_order()
- **In-Memory Pattern:** Like Stories 4.1-4.6, the caller provides all state. This story does NOT create a SessionManager, scheduler, or tick-processing loop — it builds the evaluation function and broker methods
- **Position Exit Tracking:** `exit_price` and `exit_reason` columns on Position model allow tracking how each position was closed (TIME_BASED_EXIT, STOP_LOSS, TRAILING_SL, MANUAL, KILL_SWITCH). These are nullable because open positions don't have exit data yet

### Architecture Compliance

- **Module Locations:**
  - Time-based exit evaluation: `backend/core/risk_manager.py` (pure business logic, no service imports)
  - Broker exit/cancel methods: `backend/services/fyers_client.py` (broker service layer)
  - Position model updates: `backend/models/position.py`
  - Position schema migration: `database/schemas/migrations/`
- **Frozen Dataclass Pattern:** `TimeBasedExitResult` follows `@dataclass(frozen=True)` with all fields defaulted, same as `StopLossResult`, `TrailingStopResult`, etc.
- **Dependency Flow:** `api/ → core/ → services/ → models/`. Time-based exit evaluation stays in `core/` and never imports from `api/` or `services/`
- **Per-Account Config:** `evaluate_time_based_exit()` accepts optional `config: RiskConfig | None` parameter (same pattern as Stories 4.3-4.6). Different accounts could have different cutoff times (though typically all use market default)
- **Audit Pattern:** `audit_time_based_exit_event()` uses lazy import of `audit_trade_decision` wrapped in try/except (same as all previous audit functions)
- **Independent Building Blocks:** `evaluate_time_based_exit()` is pure calculation (returns `TimeBasedExitResult`). `exit_positions()` and `cancel_order()` are pure broker interactions (return `OrderResponse`). Future SessionManager/TradeManager orchestrates: check time → if should_squareoff → call exit_positions() per account → cancel SL orders → log audit

### Library & Framework Requirements

- **Python 3.11+** — `x | None` not `Optional[x]`, `list[x]` not `List[x]`
- **datetime stdlib** — `datetime.time`, `datetime.strptime`, `timedelta` for time comparisons. No external timezone library needed (caller provides IST datetime)
- **pytest + pytest-asyncio** — `@pytest.mark.asyncio` for async tests
- **fyers_apiv3** — `FyersModel.exit_positions()` for closing all positions, `FyersModel.cancel_order(data=dict)` for canceling orders
- **SQLAlchemy 2.0+** — For Position model column additions, use `Mapped` and `mapped_column()`
- **No new dependencies** — this story uses only existing project dependencies

### File Structure Requirements

```
MODIFIED FILES:
  backend/core/risk_manager.py          # Add TimeBasedExitResult, evaluate_time_based_exit(), market session config, audit_time_based_exit_event()
  backend/services/fyers_client.py      # Add exit_positions() and cancel_order() methods
  backend/models/position.py            # Add exit_price, exit_reason columns
  database/schemas/positions.sql        # Add exit columns to schema
  database/seeds/risk_config.sql        # Add market session config seed entries
  database/seeds/account_config_defaults.sql  # Add per-account market session defaults
  backend/services/config_resolver.py   # Register market session params in PER_ACCOUNT_PARAMETERS
  tests/test_account_config.py          # Update expected PER_ACCOUNT_PARAMETERS count

NEW FILES:
  database/schemas/migrations/004_add_exit_columns.sql  # Migration for existing positions tables
  tests/test_time_based_exit.py         # Time-based exit tests (separate file, same pattern as test_trailing_sl.py)

DO NOT CREATE:
  - No session_manager.py / market_session.py — session state machine is a future story
  - No trade_manager.py — trade orchestration is a future story
  - No scheduler integration — APScheduler setup is a future story
  - No tick-processing loop — the caller (future SessionManager) calls evaluate_time_based_exit() at intervals
  - No Telegram integration — the caller sends alerts based on should_warn/should_squareoff flags
  - No dashboard endpoints for market session state
  - No kill switch logic (Story 4.8)
  - No daily P&L summary generation (that's report/dashboard scope)
```

### Testing Requirements

- **Test file:** `tests/test_time_based_exit.py` (new file — time-based exit is its own concern, same pattern as `test_trailing_sl.py`)
- **Test categories:**
  1. **Unit tests** for `TimeBasedExitResult` — frozen dataclass, defaults, immutability
  2. **Unit tests** for `evaluate_time_based_exit()` — time progression checks (before cutoff, at cutoff, at warning, at squareoff, after squareoff), minutes_to_squareoff, invalid config, per-account config
  3. **Unit tests** for `exit_positions()` — mock `_fyers_model.exit_positions()`, success/failure, auth guard, retry (5 attempts)
  4. **Unit tests** for `cancel_order()` — mock `_fyers_model.cancel_order()`, success/failure, auth guard
  5. **Position model tests** — new columns exist with correct nullable defaults
  6. **Audit tests** — mock `audit_trade_decision`, verify event types, no crash on failure
  7. **Regression:** Run full `pytest tests/` to verify zero breakage
- **TDD approach:** Write tests first (RED), implement (GREEN), refactor
- **Mock targets:** `backend.utils.audit.audit_trade_decision` for audit tests; `_fyers_model.exit_positions` and `_fyers_model.cancel_order` for broker tests
- **Time testing:** Use explicit `datetime` objects for deterministic time comparisons (no `datetime.now()` in tests)

### Project Structure Notes

- Alignment with unified project structure: `core/` for business logic, `services/` for broker, `models/` for ORM
- `evaluate_time_based_exit()` stays on `RiskManager` class — it needs access to `self.config` for time parameters
- `TimeBasedExitResult` is defined in `risk_manager.py` alongside other result dataclasses
- `exit_positions()` and `cancel_order()` are added to `FyersAuthManager` in `fyers_client.py` alongside existing `place_order()` and `modify_order()`
- `_DB_PARAM_MAP` for time string fields: these are NOT percentages and NOT numeric — they are strings. Use a new handling path in `from_dict()` for string-type params
- No variances from established patterns

### Previous Story Intelligence

**Learnings from Story 4.6 (Trailing Stop-Loss at 80% of Peak Profit):**

1. **Direction validation (HIGH code review finding):** Story 4.6 code review added direction validation to evaluate_trailing_sl(). For time-based exit, validate time string format ("HH:MM") and fail-safe on invalid config

2. **Safety log with account_id (MEDIUM code review finding):** Story 4.6 review added account_id to safety warning logs. Include account_id in all time-based exit logging

3. **Test default assertions (MEDIUM code review finding):** Story 4.6 review strengthened Position column default assertions to check actual values, not just `is not None`. Apply same for exit_price/exit_reason column tests

4. **Independent building blocks pattern:** Stories 4.5-4.6 established that calculation functions and broker methods are independent. Apply same: `evaluate_time_based_exit()` (pure calc) and `exit_positions()`/`cancel_order()` (pure broker) are independent

5. **Test file structure:** Story 4.6 used `tests/test_trailing_sl.py`. Follow same: `tests/test_time_based_exit.py`

6. **OrderResponse reuse:** Stories 4.5-4.6 reuse `OrderResponse` from `broker_api.py`. Reuse it for `exit_positions()` and `cancel_order()` return types

7. **ConfigResolver update + test fix:** Stories 4.5-4.6 added params to `PER_ACCOUNT_PARAMETERS` and updated test. Must update this test again for market session params

8. **Audit function pattern:** All audit functions follow: lazy import of `audit_trade_decision`, try/except, early return when no event needed

9. **Retry pattern:** Story 4.6 `modify_order()` retries on exception only (not on API error response). Apply same for `exit_positions()` — retry on exception, not on `{"s": "error"}` API response

10. **39 tests in test_trailing_sl.py, 1152 total passing:** Full regression baseline before Story 4.7

### Git Intelligence

**Recent commit patterns:**
```
6bb92ed - feat: Story 3.5 - Base Confidence Score Calculation
e718f45 - feat: Story 3.4 - Timeframe-Specific EMA Configuration
2d815f2 - feat: Story 3.3 - Timeframe-Specific Exit Windows
```

**Conventions to follow:**
- Commit message format: `feat: Story 4.7 - Time-Based Exit and Auto Square-Off`
- Code review fixes use: `fix: Story 4.7 code review - <description>`

**Codebase state:**
- `risk_manager.py` currently ~1400 lines with: `RiskConfig` (15 fields), `PositionSizeResult`, `DailyLossResult`, `OpenPositionsResult`, `StopLossResult`, `TrailingStopResult`, `SymbolAllocationResult`, `DailyPnLTracker`, `RiskManager` (8 methods), 6 audit functions
- `test_trailing_sl.py` has 39 tests, `test_stop_loss.py` has 41 tests, `test_risk_manager.py` has 140 tests
- `broker_api.py` has `OrderResponse`, `AuthResult`, `BrokerAPI` abstract class, `AuthenticationError`, `BrowserAuthRequired`
- `fyers_client.py` has `FyersAuthManager` with `authenticate()`, `place_order()`, `modify_order()`, `validate_token()`, etc.
- `Position` model has: id, account_id (FK), symbol, timeframe, direction, entry_price (Numeric), quantity, sl_price (Numeric), sl_order_id, status, opened_at, closed_at, trailing_sl_active, peak_profit, initial_sl_distance
- `positions.sql` has CHECK constraints: entry_price > 0, quantity > 0, sl_price > 0, direction IN ('LONG','SHORT')
- `ConfigResolver.PER_ACCOUNT_PARAMETERS` has 11 params (including 3 trailing SL from Story 4.6)
- `ExitWindowChecker` in `backend/core/execution/exit_window.py` handles timeframe-specific max hold durations (Story 3.3) — separate concern from EOD auto square-off
- 1152 tests total passing, 2 skipped

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story-4.7] — Time-based exit AC: 3:20 PM close, SL cancel, per-account P&L, Telegram summary
- [Source: _bmad-output/planning-artifacts/prd.md#FR-0.4.7] — Time-Based Exit & Auto Square-Off: cutoff at 15:00, squareoff at 15:20, warning 10 min before, exit_positions() API, retry 5x, config params
- [Source: _bmad-output/planning-artifacts/prd.md#Configuration-Parameters] — NEW_TRADE_CUTOFF_TIME ["15:00"], AUTO_SQUAREOFF_TIME ["15:20"], AUTO_SQUAREOFF_WARNING_MINUTES [5-30]
- [Source: _bmad-output/planning-artifacts/architecture.md#SessionManager] — MarketSession enum, APScheduler transitions, transition_to_postmarket()
- [Source: _bmad-output/planning-artifacts/architecture.md#PositionManager] — close_position() with exit reason
- [Source: backend/core/risk_manager.py] — Existing result dataclasses, RiskConfig, _DB_PARAM_MAP, audit functions
- [Source: backend/core/execution/exit_window.py] — ExitWindowChecker (Story 3.3) — timeframe-specific hold durations, separate from EOD square-off
- [Source: backend/services/fyers_client.py] — Existing place_order(), modify_order() methods, _fyers_model usage
- [Source: backend/services/broker_api.py] — OrderResponse frozen dataclass (reuse for exit/cancel)
- [Source: backend/models/position.py] — Position model with Numeric columns, ForeignKey pattern, trailing SL fields
- [Source: database/schemas/positions.sql] — Existing positions table with CHECK constraints
- [Source: backend/services/config_resolver.py#PER_ACCOUNT_PARAMETERS] — 11 existing params
- [Source: _bmad-output/implementation-artifacts/4-6-trailing-stop-loss-at-80-of-peak-profit.md] — Previous story learnings, code review findings

### Latest Tech Information

- **fyers_apiv3 SDK** — `FyersModel.exit_positions()` closes all open positions at market price. Takes no data parameter. Response: `{"s": "ok"/"error", "message": "..."}`
- **fyers_apiv3 SDK** — `FyersModel.cancel_order(data={"id": order_id_string})` cancels a specific order. Response: `{"s": "ok"/"error", "message": "..."}`
- **FYERS Exit Positions API:** `POST https://api.fyers.in/api/v2/exit_positions` — exits all open positions at market price. No body parameters needed
- **Python 3.11+ datetime** — `datetime.strptime("15:00", "%H:%M").time()` returns `time(15, 0)`. `datetime.combine(date.today(), time_obj)` for timedelta arithmetic
- **No new libraries needed** — all time handling uses Python stdlib

### Anti-Pattern Prevention

- **DO NOT** create `session_manager.py` / `market_session.py` — session state machine is NOT in this story
- **DO NOT** create `trade_manager.py` — trade orchestration is NOT in this story
- **DO NOT** implement APScheduler cron jobs — scheduler setup is NOT in this story
- **DO NOT** implement Telegram daily summary — the caller sends alerts based on result flags
- **DO NOT** create a `SquareOffManager` class — add `evaluate_time_based_exit()` to existing `RiskManager` class
- **DO NOT** create new response types for exit/cancel — reuse existing `OrderResponse` from `broker_api.py`
- **DO NOT** import from `api/` or `services/` in `risk_manager.py` — time evaluation is pure `core/` business logic
- **DO NOT** use `Optional[X]` syntax — use `X | None` (Python 3.11+)
- **DO NOT** hardcode time values — always read from `config.new_trade_cutoff_time`, etc.
- **DO NOT** use `datetime.now()` inside `evaluate_time_based_exit()` — receive time as parameter for testability
- **DO NOT** implement position iteration/closure loop — that's future SessionManager scope
- **DO NOT** call `exit_positions()` from `evaluate_time_based_exit()` — they are independent building blocks
- **DO NOT** modify existing `calculate_stop_loss()`, `place_order()`, `modify_order()`, or `evaluate_trailing_sl()` — they are complete from previous stories
- **DO NOT** break the 1152 existing tests — additions are new methods, no refactoring of existing
- **DO NOT** use Float for new Position columns — use `Numeric(12,4)` per Story 4.5 code review findings
- **DO NOT** confuse this with ExitWindowChecker (Story 3.3) — that checks timeframe-specific hold durations, this checks EOD market close time

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — all 42 tests passed on first GREEN run.

### Completion Notes List

- All 7 tasks completed with TDD (RED → GREEN)
- 42 new tests in test_time_based_exit.py
- Full regression: 1194 passed, 2 skipped, 0 failed (was 1152 + 42 new)
- from_dict() updated with string-type handling for time fields and int handling for warning_minutes
- exit_positions() retries 5 times on exception (not on API error), matching PRD spec
- cancel_order() single attempt only (idempotent)
- Updated test_account_config.py expected params from 11 to 14

### Change Log

- Task 1: Added TimeBasedExitResult frozen dataclass, 3 market session defaults, 3 RiskConfig fields, 3 _DB_PARAM_MAP entries, from_dict() string/int handling, SQL seeds, ConfigResolver registration
- Task 2: Added evaluate_time_based_exit() method (~70 lines) with time parsing, cutoff/warning/squareoff checks, minutes_to_squareoff calculation, invalid config fail-safe
- Task 3: Added exit_positions() to FyersAuthManager with 5-attempt retry on exception
- Task 4: Added cancel_order() to FyersAuthManager with single attempt
- Task 5: Added exit_price (Numeric(12,4)) and exit_reason (String(50)) nullable columns to Position model, positions.sql, and migration 004
- Task 6: Added audit_time_based_exit_event() with TIME_BASED_EXIT, TIME_BASED_EXIT_FAILED, NEW_TRADE_BLOCKED_EOD events
- Task 7: 42 tests across 8 test classes, full regression pass
- Code Review F1 [HIGH]: Moved datetime imports to module top, removed inline imports, fixed type hint from string to proper type
- Code Review F2 [MEDIUM]: Added call_count == 1 assertion to test_exit_positions_failure to verify no-retry on API error
- Code Review F3 [MEDIUM]: Added Story 4.7 to positions.sql header comment
- Code Review F4 [LOW]: Removed dead _make_risk_config helper from test file
- Code Review F5 [LOW]: Removed unused time/timedelta imports from test file

### File List

Modified:
- backend/core/risk_manager.py — TimeBasedExitResult, market session config, evaluate_time_based_exit(), audit_time_based_exit_event()
- backend/services/fyers_client.py — exit_positions(), cancel_order()
- backend/models/position.py — exit_price, exit_reason columns
- database/schemas/positions.sql — exit columns added
- database/seeds/risk_config.sql — 3 market session config seeds
- database/seeds/account_config_defaults.sql — 3 per-account market session seeds
- backend/services/config_resolver.py — 3 new PER_ACCOUNT_PARAMETERS
- tests/test_account_config.py — expected params updated 11 → 14

New:
- tests/test_time_based_exit.py — 42 tests
- database/schemas/migrations/004_add_exit_columns.sql — migration for exit columns
