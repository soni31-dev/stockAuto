# Story 4.8: Emergency Kill Switch (Dashboard & Telegram)

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a trader,
I want emergency kill switches at both per-account and global levels,
So that I can halt a single account or all accounts instantly in emergencies.

## Acceptance Criteria

1. **Given** the system is running, **When** a per-account kill switch is triggered via `POST /api/v1/accounts/{id}/trading/kill`, **Then** that account is marked as stopped within 2 seconds — no new trades accepted for that account, other accounts continue normally, and open positions remain untouched (stop-losses stay active)
2. **Given** the system is running, **When** a global kill switch is triggered via `POST /api/v1/trading/killall`, **Then** ALL accounts are marked as stopped — no new trades for any account, open positions remain with active stop-losses
3. **Given** an account is stopped, **When** a resume action is triggered via `POST /api/v1/accounts/{id}/trading/resume`, **Then** the account resumes normal trading
4. **Given** all accounts are stopped, **When** a global resume is triggered via `POST /api/v1/trading/resumeall`, **Then** ALL accounts resume normal trading
5. **Given** a kill switch is triggered (per-account or global), **Then** an audit event `"KILL_SWITCH_ACTIVATED"` is logged with account_id (or "ALL" for global), and a Telegram/Discord alert is sent confirming the action
6. **Given** a resume action is triggered, **Then** an audit event `"KILL_SWITCH_RESUMED"` is logged, and a Telegram/Discord alert is sent confirming trading is resumed
7. **Given** the system has a kill switch state, **Then** the existing `GET /api/v1/system/status` endpoint includes `kill_switch_status` showing per-account stopped states and global status
8. **Given** the existing kill switch stub at `POST /api/v1/system/kill-switch`, **Then** it is replaced with the working global kill switch implementation (no longer returns 501)

## Tasks / Subtasks

- [x] Task 1: KillSwitchManager in-memory state manager (AC: #1, #2, #3, #4)
  - [x] 1.1 Create `KillSwitchManager` class in `backend/core/kill_switch.py` with thread-safe in-memory state: `_stopped_accounts: set[str]`, `_global_stop: bool`
  - [x] 1.2 `stop_account(account_id: str) -> KillSwitchResult`: add account_id to stopped set, return result with action taken
  - [x] 1.3 `stop_all() -> KillSwitchResult`: set `_global_stop = True`, return result with action taken
  - [x] 1.4 `resume_account(account_id: str) -> KillSwitchResult`: remove account_id from stopped set, return result
  - [x] 1.5 `resume_all() -> KillSwitchResult`: clear `_global_stop` and `_stopped_accounts`, return result
  - [x] 1.6 `is_account_stopped(account_id: str) -> bool`: return True if account is individually stopped OR global stop is active
  - [x] 1.7 `get_status() -> dict`: return `{"global_stop": bool, "stopped_accounts": list[str]}` for status endpoint
  - [x] 1.8 Define `KillSwitchResult` frozen dataclass: `account_id: str`, `action: str`, `scope: str` ("account" or "global"), `success: bool`, `message: str`, `stopped_accounts: list[str]`
  - [x] 1.9 Singleton accessor: `get_kill_switch_manager() -> KillSwitchManager` (module-level instance, same pattern as `get_order_ws_orchestrator()`)

- [x] Task 2: Kill switch API endpoints (AC: #1, #2, #3, #4, #7, #8)
  - [x] 2.1 Add `POST /api/v1/accounts/{account_id}/trading/kill` in `backend/api/routes/accounts.py` — calls `KillSwitchManager.stop_account()`, validates account exists in DB
  - [x] 2.2 Add `POST /api/v1/accounts/{account_id}/trading/resume` in `backend/api/routes/accounts.py` — calls `KillSwitchManager.resume_account()`
  - [x] 2.3 Add `POST /api/v1/trading/killall` in `backend/api/routes/system.py` — calls `KillSwitchManager.stop_all()`
  - [x] 2.4 Add `POST /api/v1/trading/resumeall` in `backend/api/routes/system.py` — calls `KillSwitchManager.resume_all()`
  - [x] 2.5 Replace existing kill-switch stub (`POST /api/v1/system/kill-switch`) with redirect/alias to `stop_all()` (backward compat)
  - [x] 2.6 Update `GET /api/v1/system/status` to include `kill_switch_status` from `KillSwitchManager.get_status()`
  - [x] 2.7 All endpoints require JWT auth via `Depends(get_current_user)`

- [x] Task 3: Kill switch audit logging (AC: #5, #6)
  - [x] 3.1 Add `audit_kill_switch_event()` async function in `backend/core/kill_switch.py`
  - [x] 3.2 Event types: `"KILL_SWITCH_ACTIVATED"` (account or global stop), `"KILL_SWITCH_RESUMED"` (account or global resume)
  - [x] 3.3 Include: account_id (or "ALL" for global), action, scope, stopped_accounts list
  - [x] 3.4 Wrap in try/except — never crash the system (same pattern as all audit functions)

- [x] Task 4: Kill switch notification alerts (AC: #5, #6)
  - [x] 4.1 Add `notify_kill_switch_event()` async function in `backend/core/kill_switch.py`
  - [x] 4.2 For KILL_SWITCH_ACTIVATED: send alert via `NotificationManager.send_alert()` with message like "KILL SWITCH ACTIVATED for [account_name/ALL]. Open positions remain with active stop-losses."
  - [x] 4.3 For KILL_SWITCH_RESUMED: send alert with "Trading RESUMED for [account_name/ALL]."
  - [x] 4.4 Wrap in try/except — notification failure must not prevent kill switch from working
  - [x] 4.5 Use lazy import of NotificationManager (same pattern as audit functions to avoid circular imports)

- [x] Task 5: Comprehensive tests (AC: all)
  - [x] 5.1 `TestKillSwitchResult`: frozen dataclass defaults, immutability, custom values
  - [x] 5.2 `TestKillSwitchManager`: stop_account, stop_all, resume_account, resume_all, is_account_stopped (individual + global), get_status, idempotent stop/resume
  - [x] 5.3 `TestKillSwitchManagerSingleton`: get_kill_switch_manager returns same instance
  - [x] 5.4 `TestKillSwitchEndpoints`: per-account kill, per-account resume, global killall, global resumeall, status includes kill_switch_status, old kill-switch stub replaced, auth required
  - [x] 5.5 `TestAuditKillSwitchEvent`: KILL_SWITCH_ACTIVATED logged, KILL_SWITCH_RESUMED logged, no crash on failure
  - [x] 5.6 `TestNotifyKillSwitchEvent`: alert sent on activation, alert sent on resume, no crash on notification failure
  - [x] 5.7 Update existing `test_kill_switch_stub` in test_fastapi_app.py — change expected behavior from 501 to 200 (working endpoint)
  - [x] 5.8 Verify all existing tests still pass (zero regressions)

## Dev Notes

### Technical Requirements

- **In-Memory Kill Switch State:** `KillSwitchManager` manages a simple in-memory set of stopped account IDs plus a global stop flag. This is intentionally volatile — a system restart clears the kill switch state, which is safe because: (a) no positions are closed by the kill switch itself, and (b) the system starts in an active trading state
- **Kill Switch Does NOT Close Positions:** Per the epics AC, the kill switch only BLOCKS new trades. Open positions remain with their stop-losses active. This is a critical distinction from time-based exit (Story 4.7) which triggers `exit_positions()`. The kill switch is a gate, not a liquidator
- **Thread Safety:** Use `threading.Lock` for the stopped accounts set and global flag. FastAPI uses asyncio but the state is simple enough that a lock around set operations is sufficient
- **Idempotent Operations:** Stopping an already-stopped account or resuming an already-active account should succeed silently (no error, just return current state)
- **Account Validation:** Per-account kill/resume endpoints should validate the account_id exists in the DB before applying the state change. Global kill/resume does NOT need to validate — it applies to whatever accounts exist
- **Existing Stub Replacement:** `POST /api/v1/system/kill-switch` currently returns 501. Replace it with a working implementation that calls `stop_all()`. Remove the `status_code=501` parameter. Update the test in test_fastapi_app.py
- **Status Endpoint Enhancement:** `GET /api/v1/system/status` already returns system health. Add `kill_switch_status` field with `get_status()` output
- **Notification Integration:** The `NotificationManager` and `TelegramAlerter`/`DiscordAlerter` classes exist in `backend/services/notification.py`. Use lazy import to avoid circular dependencies. The `send_alert(message)` method sends "🔴 ALERT:" prefixed messages

### Architecture Compliance

- **Module Locations:**
  - Kill switch state management: `backend/core/kill_switch.py` (new file — business logic in `core/`)
  - API endpoints: per-account routes in `backend/api/routes/accounts.py`, global routes in `backend/api/routes/system.py`
  - No changes to `services/` layer — kill switch doesn't interact with brokers
- **Frozen Dataclass Pattern:** `KillSwitchResult` follows `@dataclass(frozen=True)` with all fields defaulted
- **Dependency Flow:** `api/ → core/`. Kill switch module stays in `core/` and never imports from `api/` or `services/`
- **Audit Pattern:** `audit_kill_switch_event()` uses lazy import of `audit_trade_decision` wrapped in try/except (same as Stories 4.1-4.7)
- **Singleton Pattern:** `get_kill_switch_manager()` returns module-level instance, same as `get_order_ws_orchestrator()` in `backend/services/order_ws_orchestrator.py`
- **API Route Pattern:** Endpoints use `Depends(get_current_user)` for JWT auth, `Depends(get_db)` for DB access where needed (account validation)

### Library & Framework Requirements

- **Python 3.11+** — `x | None` not `Optional[x]`, `list[x]` not `List[x]`
- **threading** — `threading.Lock` for thread-safe state management
- **FastAPI** — Router endpoints with `APIRouter`, `Depends`, `HTTPException`
- **pytest + pytest-asyncio** — `@pytest.mark.asyncio` for async tests
- **No new dependencies** — this story uses only existing project dependencies

### File Structure Requirements

```
NEW FILES:
  backend/core/kill_switch.py           # KillSwitchManager, KillSwitchResult, audit_kill_switch_event(), notify_kill_switch_event(), get_kill_switch_manager()
  tests/test_kill_switch.py             # All kill switch tests

MODIFIED FILES:
  backend/api/routes/system.py          # Replace kill-switch stub, add /trading/killall, /trading/resumeall, update /status
  backend/api/routes/accounts.py        # Add /accounts/{id}/trading/kill, /accounts/{id}/trading/resume
  tests/test_fastapi_app.py             # Update test_kill_switch_stub expected behavior (501 → 200)

DO NOT CREATE:
  - No session_manager.py — session state machine is a future story
  - No trade_manager.py — trade orchestration is a future story
  - No changes to risk_manager.py — kill switch is separate from risk limits
  - No changes to fyers_client.py — kill switch doesn't close positions
  - No changes to position model — kill switch doesn't modify positions
  - No new database tables — kill switch state is intentionally in-memory
  - No frontend changes — Dashboard UI kill switch button is Story 14.5
  - No Telegram command handler — Telegram `/kill` command parsing is future scope (FR-0.0.9 Telegram bot command handler)
```

### Testing Requirements

- **Test file:** `tests/test_kill_switch.py` (new file)
- **Test categories:**
  1. **Unit tests** for `KillSwitchResult` — frozen dataclass, defaults, immutability
  2. **Unit tests** for `KillSwitchManager` — stop/resume per-account, stop/resume global, is_account_stopped, get_status, idempotent operations
  3. **Unit tests** for singleton accessor — returns same instance
  4. **API tests** for endpoints — mock KillSwitchManager, test all 6 endpoints (kill, resume, killall, resumeall, status, old stub), auth required
  5. **Audit tests** — mock `audit_trade_decision`, verify event types, no crash on failure
  6. **Notification tests** — mock `NotificationManager.send_alert`, verify messages, no crash on failure
  7. **Regression:** Update test_fastapi_app.py `test_kill_switch_stub`, run full `pytest tests/`
- **TDD approach:** Write tests first (RED), implement (GREEN), refactor
- **Mock targets:** `backend.utils.audit.audit_trade_decision` for audit tests; notification manager for notification tests

### Project Structure Notes

- `KillSwitchManager` lives in `backend/core/kill_switch.py` — it's pure business logic (state management), not a service
- The singleton pattern follows `order_ws_orchestrator.py`: module-level `_instance` variable with `get_kill_switch_manager()` accessor
- Per-account endpoints go in `accounts.py` (they're account-scoped actions), global endpoints go in `system.py` (they're system-wide actions)
- No variances from established patterns

### Previous Story Intelligence

**Learnings from Story 4.7 (Time-Based Exit and Auto Square-Off):**

1. **Independent building blocks:** Story 4.7 established that `evaluate_time_based_exit()` (pure calc) and `exit_positions()`/`cancel_order()` (pure broker) are independent. Kill switch follows same: `KillSwitchManager` (pure state) is independent from broker operations

2. **exit_reason = "KILL_SWITCH":** Story 4.7 added `exit_reason` column to Position model with documented values including "KILL_SWITCH". Kill switch itself does NOT set this — a future trade manager that processes the kill switch state would set it when/if positions are manually closed

3. **Audit pattern established:** All audit functions use lazy import of `audit_trade_decision`, try/except wrapper, never crash. Follow exactly

4. **Code review findings to apply:**
   - F1: Always import stdlib at module top (not inline) — `threading` import goes at top of kill_switch.py
   - F2: Test no-retry behavior with call_count assertions where relevant
   - F3: Update file header comments when modifying existing files
   - F4: Don't leave dead helper functions in test files
   - F5: Don't import unused modules in test files

5. **Config resolver pattern:** If kill switch needed per-account config params, they'd go in ConfigResolver. But kill switch is binary (stopped/active) managed via API, not config — no config changes needed

6. **Test baseline:** 1194 tests passing, 2 skipped. Zero regressions expected

### Git Intelligence

**Recent commit patterns:**
```
6bb92ed - feat: Story 3.5 - Base Confidence Score Calculation
e718f45 - feat: Story 3.4 - Timeframe-Specific EMA Configuration
```

**Conventions to follow:**
- Commit message format: `feat: Story 4.8 - Emergency Kill Switch (Dashboard & Telegram)`
- Code review fixes: `fix: Story 4.8 code review - <description>`

**Codebase state:**
- `system.py` has 2 endpoints: GET /status, POST /kill-switch (stub)
- `accounts.py` has CRUD endpoints: GET (list/detail), POST (create), PATCH (update), DELETE
- `test_fastapi_app.py` has `test_kill_switch_stub` expecting 501 — must be updated
- `notification.py` has `TelegramAlerter.send_alert()` and `NotificationManager.send_alert()`
- `order_ws_orchestrator.py` has singleton pattern: `_orchestrator_instance` + `get_order_ws_orchestrator()`
- 1194 tests total passing, 2 skipped

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story-4.8] — Kill switch AC: per-account stop, global stop, positions remain, resume actions
- [Source: _bmad-output/planning-artifacts/prd.md#FR-0.4.8] — Emergency Kill Switch: dashboard button, Telegram command, action sequence, logging, recovery
- [Source: _bmad-output/planning-artifacts/prd.md#FR-0.0.9] — Telegram kill switch command: `/killswitch` (future scope, not this story)
- [Source: _bmad-output/planning-artifacts/architecture.md#API-Structure] — `/api/v1/system/kill-switch`, `/api/v1/accounts/{id}/trading/kill`
- [Source: _bmad-output/planning-artifacts/architecture.md#Per-Account-API-Endpoints] — Account actions: kill, resume, killall, resumeall
- [Source: backend/api/routes/system.py:43-46] — Existing kill-switch stub returning 501
- [Source: backend/services/notification.py] — TelegramAlerter.send_alert(), NotificationManager
- [Source: backend/services/order_ws_orchestrator.py] — Singleton pattern reference
- [Source: backend/models/position.py:44-46] — exit_reason column including "KILL_SWITCH" value
- [Source: _bmad-output/implementation-artifacts/4-7-time-based-exit-and-auto-square-off.md] — Previous story learnings

### Latest Tech Information

- **Python threading.Lock** — Simple mutex for thread-safe set operations. `with self._lock: self._stopped_accounts.add(account_id)`. Reentrant lock not needed since operations are simple
- **FastAPI path parameters** — `@router.post("/accounts/{account_id}/trading/kill")` with `account_id: str` parameter auto-extracted
- **No new libraries needed** — all functionality uses existing project dependencies

### Anti-Pattern Prevention

- **DO NOT** close positions when kill switch is triggered — kill switch only BLOCKS new trades, positions remain with stop-losses
- **DO NOT** persist kill switch state to database — it's intentionally in-memory (volatile)
- **DO NOT** create a Telegram command handler for `/kill` or `/killswitch` — that's future scope (FR-0.0.9 bot command handler)
- **DO NOT** create frontend UI components — Dashboard kill switch button is Story 14.5
- **DO NOT** modify `risk_manager.py` — kill switch is separate from risk limit checks
- **DO NOT** modify `fyers_client.py` — kill switch doesn't call broker APIs
- **DO NOT** add kill switch config params to system_config/account_config — it's a runtime state, not configuration
- **DO NOT** create database migrations — no DB changes needed
- **DO NOT** import from `api/` in `core/kill_switch.py` — maintain dependency flow
- **DO NOT** break the 1194 existing tests — the only change to existing tests is updating test_kill_switch_stub expectations
- **DO NOT** use `Optional[X]` syntax — use `X | None` (Python 3.11+)
- **DO NOT** create a `KillSwitchService` in `services/` — this is pure state management, belongs in `core/`

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed mock targets for audit tests: lazy-imported `audit_trade_decision` must be patched at `backend.utils.audit.audit_trade_decision` not at module level
- Fixed notification test: removed redundant `NotificationManager` mock, only `_get_notification_manager` mock needed
- Added `trading_router` in system.py for `/trading/killall` and `/trading/resumeall` routes (separate prefix from `/system`)

### Completion Notes List

- Task 1: Created `KillSwitchManager` with thread-safe `threading.Lock`, `KillSwitchResult` frozen dataclass, singleton accessor. All operations idempotent.
- Task 2: 6 API endpoints implemented — per-account kill/resume in `accounts.py`, global killall/resumeall via `trading_router` in `system.py`, replaced 501 stub with working `stop_all()`, status endpoint includes `kill_switch_status`.
- Task 3: `audit_kill_switch_event()` with lazy import, try/except wrapper, KILL_SWITCH_ACTIVATED/KILL_SWITCH_RESUMED event types.
- Task 4: `notify_kill_switch_event()` with lazy `_get_notification_manager()`, try/except wrapper, descriptive alert messages.
- Task 5: 36 new tests in `test_kill_switch.py`, updated `test_fastapi_app.py` stub test. Full suite: 1230 passed, 2 skipped, 0 failed.
- Code review fixes (1 HIGH, 2 MEDIUM): F1 — wired audit/notify into all API endpoints; F2 — updated accounts.py header; F3 — changed stopped_accounts to tuple for true immutability

### Change Log

- 2026-03-11: Implemented Story 4.8 — Emergency Kill Switch with per-account and global kill/resume, audit logging, notification alerts, and comprehensive tests
- 2026-03-11: Code review fixes — wired audit_kill_switch_event/notify_kill_switch_event into all 5 API endpoints (F1 HIGH), updated accounts.py header (F2 MEDIUM), changed KillSwitchResult.stopped_accounts to tuple (F3 MEDIUM)

### File List

- `backend/core/kill_switch.py` (NEW) — KillSwitchManager, KillSwitchResult, audit_kill_switch_event(), notify_kill_switch_event(), get_kill_switch_manager()
- `backend/api/routes/system.py` (MODIFIED) — Replaced kill-switch stub, added trading_router with /killall and /resumeall, status includes kill_switch_status, audit/notify on all endpoints
- `backend/api/routes/accounts.py` (MODIFIED) — Added /{account_id}/trading/kill and /{account_id}/trading/resume endpoints with audit/notify
- `backend/main.py` (MODIFIED) — Registered trading_router
- `tests/test_kill_switch.py` (NEW) — 36 tests covering all kill switch functionality including audit/notify endpoint verification
- `tests/test_fastapi_app.py` (MODIFIED) — Updated test_kill_switch_stub to expect 200 instead of 501
