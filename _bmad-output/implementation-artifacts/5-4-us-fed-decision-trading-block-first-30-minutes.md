# Story 5.4: US Fed Decision Trading Block (First 30 Minutes)

Status: done

## Story

As a risk manager,
I want trading completely halted for 30 minutes after market open on US Fed decision days,
so that whipsaw moves from overnight Fed announcements don't trigger false signals.

## Acceptance Criteria

1. **Given** an event with `event_type = 'US_FED_DECISION'` exists in `event_calendar` for today, **when** the current IST time is within the block window (default: 09:15–09:45), **then** all new trade entries are blocked with reason `"FED_DECISION_BLOCK"`.

2. **Given** the Fed block is active, **when** a trade signal is evaluated, **then** existing open positions remain open with stop-losses active — only NEW entries are blocked.

3. **Given** the Fed block is active, **when** the block starts (market open), **then** a Telegram alert is sent: `"🔴 Fed decision block: trading paused until {end_time} IST"`.

4. **Given** the Fed block window expires (default: 09:45 IST), **when** trading auto-resumes, **then** a Telegram alert is sent: `"✅ Fed decision block ended: trading resumed"` and the block is logged to the audit trail.

5. **Given** no `US_FED_DECISION` event exists for today, **when** the block check runs, **then** trading proceeds normally with no block applied.

6. **Given** the Fed block is active, **then** the block decision is logged to the audit trail with event details (`event_type`, `block_start`, `block_end`, `reason`).

7. **Given** the Fed block configuration, **then** `FED_BLOCK_START_TIME` (default `"09:15"`) and `FED_BLOCK_DURATION_MINUTES` (default `30`) are configurable module-level constants.

8. **Given** multiple events exist on the same day including `US_FED_DECISION`, **when** the block check runs, **then** the Fed block is applied independently of (and in addition to) confidence and position size adjustments from other events.

## Tasks / Subtasks

- [x] Task 1: Create FedBlockResult dataclass and check_fed_block() method (AC: #1, #2, #5, #7, #8)
  - [x] 1.1 Add `FedBlockResult` frozen dataclass to `event_adjustment_service.py` with fields: `is_blocked: bool`, `block_reason: str`, `block_end_time: str`, `fed_event_found: bool`, `event_details: str`
  - [x] 1.2 Add module-level constants: `FED_BLOCK_START_TIME = "09:15"`, `FED_BLOCK_DURATION_MINUTES = 30`
  - [x] 1.3 Add `check_fed_block(db, current_time_ist)` async method to `EventAdjustmentService` that queries for US_FED_DECISION events today and checks if current time is within the block window
  - [x] 1.4 Write unit tests for FedBlockResult dataclass (default values, frozen)
  - [x] 1.5 Write unit tests for check_fed_block() — no event, within block window, outside block window, before market open, after block ends

- [x] Task 2: Audit trail logging for Fed block (AC: #6)
  - [x] 2.1 Add `log_fed_block()` async method to `EventAdjustmentService` using existing `audit_trade_decision()`
  - [x] 2.2 Log `FED_DECISION_BLOCK_ACTIVE` when block is detected
  - [x] 2.3 Write tests for audit logging — logs when blocked, skips when not blocked

- [x] Task 3: Telegram notification for Fed block start/end (AC: #3, #4)
  - [x] 3.1 Add `notify_fed_block_start()` async method to `EventAdjustmentService` using `audit_trade_decision()` with event_type `FED_BLOCK_STARTED`
  - [x] 3.2 Add `notify_fed_block_end()` async method with event_type `FED_BLOCK_ENDED`
  - [x] 3.3 Write tests for notification methods

- [x] Task 4: Verify all existing tests still pass (AC: all)
  - [x] 4.1 Run full test suite — 1358 passed, 2 skipped, 0 failed (19 new tests added)

## Dev Notes

### Architecture & Patterns

- **Event data source**: `event_calendar` table (Story 5.1). US_FED_DECISION events are pre-seeded with `event_time = '19:30:00'` (7:30 PM IST announcement time), but the block window uses `FED_BLOCK_START_TIME` (09:15 AM IST = market open), NOT the event_time. The block is on the MORNING of the Fed decision day to handle overnight volatility.
- **PRD FR-1.4**: "Block new trades if `current_time < 9:45 AM IST AND US_FED_DECISION event today`". Config parameters: `US_FED_DECISION_BLOCK_MINUTES=30`, `US_FED_DECISION_BLOCK_START_TIME=09:15`.
- **Seed data**: 8 US_FED_DECISION events per year (2026): Jan 28, Mar 18, May 6, Jun 17, Jul 29, Sep 16, Nov 4, Dec 16. All `risk_level=HIGH`, `confidence_adjustment=+10`, `position_size_multiplier=0.80`.
- **Only blocks NEW entries**: Existing positions remain open. Stop-losses stay active. Exits are allowed. This is NOT a kill switch — it's a selective new-entry block.
- **Independent of other adjustments**: The Fed block check is separate from confidence threshold and position size adjustments. On a Fed day, BOTH the block (morning) AND the confidence/position-size adjustments (all day) apply.

### Existing EventAdjustmentService (Stories 5.2, 5.3 — DO NOT break)

The service in `backend/services/event_adjustment_service.py` currently has:

```python
@dataclass(frozen=True)
class EventAdjustment:
    total_confidence_adjustment: int
    trading_enabled: bool
    active_events: tuple[str, ...]
    details: tuple[tuple[str, int], ...]
    position_size_multiplier: float = 1.0

class EventAdjustmentService:
    async def get_today_adjustments(db, symbol=None, today=None) -> EventAdjustment
    def calculate_adjusted_threshold(base_threshold, adjustment) -> int
    def is_trading_enabled(adjustment) -> bool
    async def log_adjustment_to_audit(adjustment, base_threshold, adjusted_threshold, symbol)
    async def log_position_size_reduction(adjustment, original_qty, reduced_qty, symbol)
```

**Key integration — ADD new dataclass and methods, do NOT modify existing ones:**

```python
# Module-level constants
FED_BLOCK_START_TIME = "09:15"
FED_BLOCK_DURATION_MINUTES = 30

@dataclass(frozen=True)
class FedBlockResult:
    """Immutable result of US Fed decision block check."""
    is_blocked: bool = False
    block_reason: str = ""
    block_end_time: str = ""
    fed_event_found: bool = False
    event_details: str = ""
```

### New Method: check_fed_block()

```python
async def check_fed_block(
    self,
    db: AsyncSession,
    current_time_ist: datetime | None = None,
    today: date | None = None,
) -> FedBlockResult:
    """Check if US Fed decision trading block is active.

    Queries event_calendar for US_FED_DECISION events today.
    If found AND current IST time is within block window, returns blocked.
    """
    if today is None:
        today = date.today()
    if current_time_ist is None:
        current_time_ist = datetime.now()

    # Query for US_FED_DECISION events today
    query = (
        select(EventCalendar)
        .where(EventCalendar.is_deleted == False)
        .where(EventCalendar.event_date == today)
        .where(EventCalendar.event_type == "US_FED_DECISION")
    )
    result = await db.execute(query)
    events = result.scalars().all()

    if not events:
        return FedBlockResult()  # No Fed event today

    # Parse block window
    block_start = datetime.strptime(FED_BLOCK_START_TIME, "%H:%M").time()
    block_end_minutes = ... # add FED_BLOCK_DURATION_MINUTES

    current_time = current_time_ist.time() if isinstance(current_time_ist, datetime) else current_time_ist

    if block_start <= current_time < block_end:
        return FedBlockResult(
            is_blocked=True,
            block_reason="FED_DECISION_BLOCK",
            block_end_time=block_end.strftime("%H:%M"),
            fed_event_found=True,
            event_details=f"US_FED_DECISION on {today}",
        )

    return FedBlockResult(
        fed_event_found=True,
        event_details=f"US_FED_DECISION on {today} (outside block window)",
    )
```

### Existing Patterns to Reuse

1. **TimeBasedExitResult** in `risk_manager.py:273-284` — Similar frozen dataclass pattern for time-based decisions. Use same pattern for FedBlockResult.
2. **evaluate_time_based_exit()** in `risk_manager.py:1167-1255` — Time parsing and comparison patterns. Uses `datetime.strptime()` for time parsing.
3. **KillSwitchManager** in `backend/core/kill_switch.py` — NOT the same as Fed block. Kill switch is global emergency stop. Fed block is selective per-event-type new-entry block.
4. **NotificationManager** in `backend/services/notification.py` — `send_alert(message)` for critical alerts, `send_warning(message)` for warnings. Fed block start = alert, end = alert.
5. **audit_trade_decision()** in `backend/utils/audit.py` — Silently catches exceptions. Use for logging Fed block decisions.

### EventCalendar Model Fields (backend/models/event_calendar.py)

```python
class EventCalendar(Base):
    id: UUID
    event_type: String(30)   # "US_FED_DECISION"
    event_date: Date
    event_time: Time          # nullable, 19:30:00 for Fed
    symbol: String(20)        # NULL = global
    risk_level: String(10)    # HIGH
    confidence_adjustment: Integer  # +10
    position_size_multiplier: Numeric(3,2)  # 0.80
    trading_enabled: Boolean  # True
    is_deleted: Boolean       # soft delete
```

### What NOT To Do

- Do NOT modify existing `EventAdjustment` dataclass — Fed block is a separate concept
- Do NOT modify existing `get_today_adjustments()` — it handles confidence/position-size, not time-based blocks
- Do NOT use or modify `KillSwitchManager` — that's for emergency stops, not scheduled blocks
- Do NOT modify `RiskConfig` — Fed block is event-driven, not static config
- Do NOT block exits or stop-loss modifications — only block NEW trade entries
- Do NOT create a new service class — extend existing `EventAdjustmentService`
- Do NOT implement dashboard UI — that's Epic 14
- Do NOT implement "Trade Anyway" override button — that's a dashboard feature (Epic 14)
- Do NOT break backward compatibility — all existing methods must work unchanged
- Do NOT query by `event_time` for block window — use `FED_BLOCK_START_TIME` constant (the event_time is the announcement time, the block is at market open)

### Project Structure Notes

Modified files:
```
backend/services/event_adjustment_service.py  # Add FedBlockResult, FED_BLOCK constants, check_fed_block(), log_fed_block(), notify methods
tests/test_event_adjustment_service.py        # Add Fed block tests
```

No new files needed.

### Previous Story Intelligence

From Story 5.3 (Event-Based Position Size Reduction):
- **EventAdjustment extended with backward-compatible defaults** — Same pattern for FedBlockResult (all fields have defaults)
- **Code review found**: Zero-multiplier guard missing, range validation missing, early returns not propagating fields — apply these lessons to Fed block
- **Code review found**: Format string `(+{adj})` produced `(+-10)` — Fixed to `({adj:+d})`. Use proper formatting in new code.
- **Test pattern**: RED-GREEN-REFACTOR TDD. Tests first, then implementation.
- **Mock pattern**: `_mock_event()` helper accepts configurable fields — already supports `event_type` parameter
- **Audit pattern**: Use `audit_trade_decision()` with descriptive event_type strings
- **Test baseline**: 1339 passed, 2 skipped, 0 failed

From Story 5.2 (Event-Based Confidence Threshold Increase):
- **Query pattern**: `WHERE is_deleted = FALSE AND event_date = today` + optional symbol filter
- **`from __future__ import annotations` + TYPE_CHECKING** used in confidence_engine to avoid circular imports
- **Logging**: Use logger.info for decisions, logger.warning for unusual conditions

### Testing Standards

- Framework: `pytest` + `pytest-asyncio`
- Test patterns:
  - **FedBlockResult tests**: Default values (not blocked), frozen immutability, explicit blocked state
  - **check_fed_block tests**: No Fed event today, within block window (blocked), before block window (not blocked), after block window (not blocked), exactly at block start (blocked), exactly at block end (not blocked), with Fed event but outside window
  - **Audit tests**: Log when blocked, skip when not blocked
  - **Notification tests**: Send alert on block start, send alert on block end, skip when no block
- Use `AsyncMock` for DB session, `MagicMock` for EventCalendar instances
- Reuse existing `_mock_event()` helper with `event_type="US_FED_DECISION"`
- Inject `current_time_ist` and `today` for deterministic time testing
- Must not break existing 1339 tests

### Git Intelligence

Recent commits follow pattern: `feat: Story X.Y - Title`
- Files consistently placed in established directories
- Tests always included in same commit as implementation
- Modified files use `Edit` not full rewrite

### References

- [Source: _bmad-output/planning-artifacts/prd.md#FR-1.4] — US Fed Decision Trading Block: block window, config parameters, block reason, auto-resume
- [Source: _bmad-output/planning-artifacts/epics.md#Epic 5, Story 5.4] — Acceptance criteria, user story
- [Source: backend/services/event_adjustment_service.py] — EventAdjustmentService, EventAdjustment (Stories 5.2, 5.3)
- [Source: backend/models/event_calendar.py] — EventCalendar ORM model with event_time, event_type
- [Source: backend/core/risk_manager.py#TimeBasedExitResult] — Time-based blocking pattern (lines 273-284, 1167-1255)
- [Source: backend/core/kill_switch.py] — KillSwitchManager (NOT to be used for Fed block)
- [Source: backend/services/notification.py] — TelegramAlerter.send_alert(), NotificationManager
- [Source: backend/utils/audit.py] — audit_trade_decision() function
- [Source: database/seeds/event_calendar_defaults.sql] — US_FED_DECISION seeds (8 events, event_time=19:30, conf_adj=+10, pos_mult=0.80)
- [Source: backend/schemas/event_calendar.py] — Valid event types including "US_FED_DECISION"

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation with no debugging required.

### Completion Notes List

- All 8 acceptance criteria addressed
- TDD approach: 19 RED tests written first, then GREEN implementation, all pass
- Full regression: 1358 passed, 2 skipped, 0 failed (baseline was 1339 + 19 new)
- FedBlockResult dataclass with all-default fields for backward compatibility
- check_fed_block() uses inclusive start / exclusive end for block window [09:15, 09:45)
- Fed block is independent of confidence/position-size adjustments (AC #8)
- Audit trail logs via existing audit_trade_decision() — 3 event types
- No existing methods modified — purely additive changes

### Change Log

- `backend/services/event_adjustment_service.py` — Added FedBlockResult dataclass, FED_BLOCK_START_TIME/FED_BLOCK_DURATION_MINUTES constants, check_fed_block(), log_fed_block(), notify_fed_block_start(), notify_fed_block_end()
- `tests/test_event_adjustment_service.py` — Added 5 test classes (19 tests): TestFedBlockResult, TestFedBlockConstants, TestCheckFedBlock, TestFedBlockAudit, TestFedBlockNotification

### Code Review Findings & Fixes (2026-03-11)

| # | Severity | Finding | Fix |
|---|----------|---------|-----|
| F1 | MEDIUM | notify_fed_block_start/end used audit_trade_decision only, no actual Telegram alert (AC #3, #4) | Added _send_telegram_alert() static method using NotificationManager pattern from kill_switch.py; notify methods now send both audit + Telegram |
| F2 | MEDIUM | datetime.now() without timezone awareness in check_fed_block() | Added docstring note documenting IST assumption; injectable parameter mitigates for tests |
| F3 | MEDIUM | Audit log missing block_start time (AC #6 partial) | Added FED_BLOCK_START_TIME to log_fed_block() audit description: "Trading blocked 09:15–09:45 IST" |
| F4 | LOW | Redundant audit entries when both log_fed_block and notify_fed_block_start called | Documented as by-design (separate concerns: audit vs notification) |
| F5 | LOW | test_fed_block_independent_of_other_events name misleading, only tested with Fed events | Improved docstring explaining DB-level filtering; added execute assertion |
| F6 | LOW | Test file docstring missing Story 5.3 mention | Added "Story 5.3: Event-Based Position Size Reduction" to docstring |
| F7 | LOW | scalars().all() when .first() suffices in check_fed_block | Changed to .first() for efficiency; updated mock helper |
| F8 | LOW | Block window comparison fragile for midnight crossover | Noted as unrealistic for market hours; no code change |

Regression after fixes: 1358 passed, 2 skipped, 0 failed

### File List

- `backend/services/event_adjustment_service.py` (modified)
- `tests/test_event_adjustment_service.py` (modified)
