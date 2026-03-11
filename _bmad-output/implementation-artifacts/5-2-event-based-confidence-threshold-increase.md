# Story 5.2: Event-Based Confidence Threshold Increase

Status: done

## Story

As a risk manager,
I want confidence threshold raised during high-impact events,
so that only the strongest signals are traded in volatile periods.

## Acceptance Criteria

1. **Given** an event with `risk_level=HIGH` is scheduled for today in `event_calendar`, **when** the confidence scorer evaluates a trade signal, **then** the minimum confidence threshold increases by the event's `confidence_adjustment` value (e.g., 50 + 15 = 65 for RBI_POLICY).

2. **Given** multiple events exist on the same day, **when** the confidence threshold is calculated, **then** the adjustments are cumulative (e.g., RBI_POLICY +15 AND FO_EXPIRY +10 = total +25, threshold becomes 75).

3. **Given** cumulative adjustments would push the threshold above 100, **when** the threshold is calculated, **then** it is clamped to max 100 and a warning is logged.

4. **Given** an event has `trading_enabled=FALSE`, **when** the confidence scorer evaluates, **then** all trades are blocked with reason `"EVENT_TRADING_DISABLED"` regardless of confidence score.

5. **Given** signals with confidence between the base threshold and the event-adjusted threshold (e.g., 50-64 when adjusted threshold is 65), **when** the confidence scorer evaluates, **then** they are blocked with reason `"EVENT_CONFIDENCE_TOO_LOW"`.

6. **Given** a confidence threshold adjustment is applied, **then** the adjustment is logged to the audit trail with event details (`event_type`, `confidence_adjustment`, `adjusted_threshold`).

7. **Given** no events exist for today, **when** the confidence scorer evaluates, **then** the default threshold is used unchanged and `"No events today"` is logged (debug level).

8. **Given** symbol-specific events exist (e.g., QUARTERLY_RESULTS for RELIANCE), **when** calculating threshold for that symbol, **then** both global events (symbol IS NULL) and symbol-specific events are considered.

## Tasks / Subtasks

- [x] Task 1: Create EventAdjustmentService (AC: #1, #2, #3, #4, #7, #8)
  - [x] 1.1 Create `backend/services/event_adjustment_service.py` with `EventAdjustmentService` class
  - [x] 1.2 Implement `get_today_adjustments(symbol: str | None = None)` → queries event_calendar for today's active events
  - [x] 1.3 Implement `calculate_adjusted_threshold(base_threshold: int, symbol: str | None = None)` → returns adjusted threshold (cumulative, clamped to 100)
  - [x] 1.4 Implement `is_trading_enabled(symbol: str | None = None)` → returns False if any event has trading_enabled=FALSE
  - [x] 1.5 Write unit tests for EventAdjustmentService (TDD)

- [x] Task 2: Integrate with BaseConfidenceScorer (AC: #1, #4, #5)
  - [x] 2.1 Add `event_adjustment` parameter to `BaseConfidenceScorer.calculate()` method
  - [x] 2.2 Update `classify_confidence_level()` to accept adjusted threshold
  - [x] 2.3 Add `"EVENT_CONFIDENCE_TOO_LOW"` and `"EVENT_TRADING_DISABLED"` block reasons
  - [x] 2.4 Update `ConfidenceResult` to include event adjustment metadata
  - [x] 2.5 Write/update unit tests for confidence engine event integration

- [x] Task 3: Audit trail logging (AC: #6)
  - [x] 3.1 Log event adjustment via existing `audit_trade_decision()` utility
  - [x] 3.2 Write tests for audit logging on event-adjusted trades

- [x] Task 4: Verify all existing tests still pass (AC: all)
  - [x] 4.1 Run full test suite — 1309 passed, 2 skipped, 0 failed (baseline was 1270)

## Dev Notes

### Architecture & Patterns

- **Event data source**: `event_calendar` table created in Story 5.1. ORM model: `backend/models/event_calendar.py`. Query active events: `WHERE is_deleted = FALSE AND event_date = today`.
- **Confidence adjustment is per-event**: Each event_calendar row has `confidence_adjustment` (integer, -20 to +20) and `position_size_multiplier` (0.0 to 1.0). Story 5.2 only uses `confidence_adjustment` and `trading_enabled`. Position size multiplier is Story 5.3's scope.
- **Multiple events → cumulative adjustment**: Sum all `confidence_adjustment` values for today's events. Example: RBI_POLICY (+15) + FO_EXPIRY (+10) = +25 total.
- **Clamp threshold**: `min(base_threshold + cumulative_adjustment, 100)`. If clamped, log warning.
- **trading_enabled=FALSE overrides everything**: If ANY event today has `trading_enabled=FALSE`, block ALL trades regardless of confidence.
- **Symbol-scoped events**: Events with `symbol IS NULL` apply to ALL symbols. Events with a specific `symbol` apply only to that symbol. Both global and symbol-specific events must be considered together.
- **Seed data already exists**: RBI_POLICY (adj=15, mult=0.50), FO_EXPIRY (adj=10, mult=0.70), US_FED_DECISION (adj=10, mult=0.80) — see `database/seeds/event_calendar_defaults.sql`.

### Existing Confidence Engine (DO NOT break)

The existing `BaseConfidenceScorer` in `backend/core/confidence_engine.py` works as follows:

```python
# Current flow (Story 3.5-3.7):
# 1. BaseConfidenceScorer.calculate(pattern, ema, candles, rsi, macd) → ConfidenceResult
# 2. classify_confidence_level(total_score) compares against self.config.min_confidence (default 50)
# 3. Returns BLOCKED/NORMAL/HIGH with block_reason and position_size_modifier
```

**Key integration approach — add event_adjustment as an optional parameter, NOT restructure:**

```python
# Updated calculate() signature:
def calculate(self, pattern, ema_result, candles, rsi_result=None, macd_result=None,
              event_adjustment: EventAdjustment | None = None) -> ConfidenceResult:
    # ... existing scoring logic unchanged ...
    # Apply event adjustment to threshold check
    effective_threshold = self.config.min_confidence
    if event_adjustment:
        if not event_adjustment.trading_enabled:
            # Block everything
            return ConfidenceResult(..., trade_allowed=False, block_reason="EVENT_TRADING_DISABLED")
        effective_threshold = min(self.config.min_confidence + event_adjustment.total_confidence_adjustment, 100)
    confidence_level = self._classify_with_threshold(total, effective_threshold)
```

- `ConfidenceConfig` remains frozen — do NOT modify it. Event adjustments are dynamic per-call, not static config.
- `calculate_batch()` also needs event_adjustment support.

### EventAdjustmentService Design

```python
# backend/services/event_adjustment_service.py

@dataclass(frozen=True)
class EventAdjustment:
    """Result of querying today's event adjustments."""
    total_confidence_adjustment: int  # Cumulative, clamped to effective max
    trading_enabled: bool  # False if ANY event disables trading
    active_events: tuple[str, ...]  # Event types active today
    details: tuple[tuple[str, int], ...]  # (event_type, adjustment) pairs

class EventAdjustmentService:
    """Queries event_calendar and calculates today's adjustments."""

    async def get_today_adjustments(
        self, db: AsyncSession, symbol: str | None = None, today: date | None = None
    ) -> EventAdjustment:
        """Query today's active events and calculate cumulative adjustments.

        Includes global events (symbol IS NULL) + symbol-specific events.
        """
        ...

    def calculate_adjusted_threshold(
        self, base_threshold: int, adjustment: EventAdjustment
    ) -> int:
        """Apply event adjustment to base threshold. Clamps to 100."""
        if not adjustment.trading_enabled:
            return 100  # Effectively blocks everything
        return min(base_threshold + adjustment.total_confidence_adjustment, 100)
```

### Audit Trail Pattern

Use existing `audit_trade_decision()` from `backend/utils/audit.py`:

```python
await audit_trade_decision(
    event_type="EVENT_THRESHOLD_ADJUSTMENT",
    event_description=f"Confidence threshold raised from {base} to {adjusted} due to {events}",
    decision_reasoning=f"Active events: {event_list}",
    confidence_score=total_score,
    symbol=symbol,
)
```

The audit function silently catches exceptions (logs WARNING, never crashes trading). Follow this established pattern.

### What NOT To Do

- Do NOT implement position size reduction logic — that's Story 5.3
- Do NOT implement US Fed 30-minute trading block — that's Story 5.4
- Do NOT modify `ConfidenceConfig` to hold event data — events are dynamic, config is static
- Do NOT add dashboard UI for event adjustments — that's Epic 14 (Story 14.6)
- Do NOT implement event override toggle — PRD mentions it but scope is for 5.2 backend only
- Do NOT implement event notification at 8:00 AM — out of scope for this story
- Do NOT use the `position_size_multiplier` field from events — Story 5.3 handles this
- Do NOT break backward compatibility — `calculate()` without `event_adjustment` must work exactly as before
- Do NOT add `event_adjustment` to ConfidenceResult constructor as a required field — it must be optional

### Project Structure Notes

New files:
```
backend/services/event_adjustment_service.py  # Event adjustment query + calculation
tests/test_event_adjustment_service.py        # EventAdjustmentService tests
```

Modified files:
```
backend/core/confidence_engine.py             # Add event_adjustment parameter to calculate()
tests/test_confidence_engine.py               # Add event adjustment integration tests
```

### Previous Story Intelligence

From Story 5.1 (Event Calendar Database and Management API):
- **event_calendar table is ready**: 15 columns, UUID PK, soft-delete, all CRUD endpoints exist
- **ORM model**: `backend/models/event_calendar.py` — `EventCalendar` class with `__init__` defaults via `setdefault()`
- **Seed data in place**: 26 recurring events for 2026 with confidence_adjustment and position_size_multiplier already set
- **Partial unique index**: `idx_event_calendar_unique_global(event_type, event_date) WHERE symbol IS NULL AND is_deleted = FALSE`
- **Endpoint tests use `app.dependency_overrides` pattern** (NOT `patch()`) — FastAPI dependency injection requires the override approach
- **Auth tests return 403** (HTTPBearer returns 403 when no Authorization header, not 401)
- **Pydantic v2 validators DON'T run on defaults** (validate_default=False by default) — important for Optional fields
- **Code review found**: seed idempotency issue (needed unique index), null validation gaps, negative days param — all fixed

From Story 3.5-3.7 (Confidence Engine):
- **ConfidenceConfig is frozen dataclass** — cannot be modified after creation
- **BaseConfidenceScorer.calculate()** returns `ConfidenceResult` (also frozen dataclass)
- **Block reasons**: Currently only `"CONFIDENCE_TOO_LOW"` — add `"EVENT_CONFIDENCE_TOO_LOW"` and `"EVENT_TRADING_DISABLED"`
- **classify_confidence_level()** and **get_block_reason()** use the min_confidence threshold
- **calculate_batch()** accepts 3-tuples (backward compat) or 5-tuples — will need to support event_adjustment too

### Testing Standards

- Framework: `pytest` + `pytest-asyncio`
- Test patterns:
  - Unit tests for `EventAdjustmentService` — mock the DB session, test cumulative adjustment, clamping, trading_enabled=False, symbol filtering, no events case
  - Integration tests in `test_confidence_engine.py` — verify event adjustment changes threshold behavior, verify backward compat (no event_adjustment = same behavior)
  - Use `AsyncMock` for DB session mocking
  - Use `MagicMock` for EventCalendar instances
- Existing test baseline: 1270 passed, 2 skipped — must not regress

### Git Intelligence

Recent commits follow pattern: `feat: Story X.Y - Title`
- 5 most recent: Stories 3.2 through 3.5
- Files consistently placed in established directories
- Tests always included in same commit as implementation

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic 5, Story 5.2] — Acceptance criteria, user story
- [Source: _bmad-output/planning-artifacts/prd.md#FR-1.2] — Event-based confidence threshold adjustments: event-specific rules, cumulative adjustment, clamping, error handling
- [Source: _bmad-output/planning-artifacts/prd.md#FR-1.1] — Event calendar schema, event types, conflicting events rules
- [Source: backend/core/confidence_engine.py] — Existing BaseConfidenceScorer, ConfidenceConfig, ConfidenceResult
- [Source: backend/models/event_calendar.py] — EventCalendar ORM model (Story 5.1)
- [Source: backend/utils/audit.py] — audit_trade_decision() function
- [Source: database/seeds/event_calendar_defaults.sql] — Pre-populated event adjustments (RBI=15, FO=10, Fed=10)
- [Source: database/seeds/confidence_config.sql] — confidence_min_threshold=50 default

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- Created `EventAdjustment` frozen dataclass with `total_confidence_adjustment`, `trading_enabled`, `active_events`, `details`
- Created `EventAdjustmentService` with `get_today_adjustments()` (async DB query), `calculate_adjusted_threshold()` (clamped to 100), `is_trading_enabled()`, `log_adjustment_to_audit()`
- Queries event_calendar for today's active events: global (symbol IS NULL) + symbol-specific
- Multiple events produce cumulative confidence_adjustment; trading_enabled=FALSE from any event blocks all trading
- Integrated with `BaseConfidenceScorer.calculate()` via optional `event_adjustment` parameter — full backward compatibility
- Added `classify_confidence_level(threshold_override=)` for dynamic threshold
- Added block reasons: `EVENT_CONFIDENCE_TOO_LOW` (score < adjusted threshold), `EVENT_TRADING_DISABLED` (trading disabled by event)
- Added `event_adjusted_threshold` and `event_active_events` optional fields to `ConfidenceResult`
- Updated `calculate_batch()` to accept `event_adjustment` applied uniformly to all entries
- Audit trail logging via `audit_trade_decision()` — logs EVENT_THRESHOLD_ADJUSTMENT or EVENT_TRADING_DISABLED
- Used `TYPE_CHECKING` import to avoid circular dependency between confidence_engine and event_adjustment_service
- 34 new tests: 4 dataclass, 14 service, 4 audit, 12 confidence engine integration
- Full regression: 1313 passed, 2 skipped, 0 failed (post-review)

### Code Review Findings & Fixes

| # | Severity | Fix |
|---|----------|-----|
| F1 | MEDIUM | Changed `> 0` to `!= 0` in both `calculate()` and `log_adjustment_to_audit()` for consistent negative adjustment handling; added `max(0, ...)` floor clamping |
| F2 | MEDIUM | Added `test_event_adjustment_clamped_logs_warning` to both test files verifying AC #3 warning log |
| F3 | LOW | Fixed `_make_event_adjustment` helper to distribute total evenly across events instead of duplicating full total per event |
| F4 | LOW | Added `max(0, adjusted)` floor clamping in `calculate_adjusted_threshold()` + test `test_calculate_threshold_floor_clamped_to_0` |
| F5 | LOW | Changed audit condition from `> 0` to `!= 0` to log both positive and negative adjustments |

### Change Log

- 2026-03-11: Story 5.2 implemented — EventAdjustmentService, confidence engine integration, audit logging, 34 tests
- 2026-03-11: Code review fixes — F1: consistent negative adjustment handling (!=0), F2: AC#3 warning log tests, F3: test helper details consistency, F4: floor clamp to 0, F5: audit logs non-zero adjustments. +4 tests (1313 total)

### File List

- backend/services/event_adjustment_service.py (new)
- backend/core/confidence_engine.py (modified — event_adjustment integration)
- tests/test_event_adjustment_service.py (new)
- tests/test_confidence_engine.py (modified — 12 integration tests added)

