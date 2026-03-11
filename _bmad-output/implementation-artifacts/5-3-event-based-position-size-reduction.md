# Story 5.3: Event-Based Position Size Reduction

Status: done

## Story

As a risk manager,
I want position sizes reduced during high-impact events using the event's position_size_multiplier,
so that risk exposure is lower during uncertain market conditions.

## Acceptance Criteria

1. **Given** an event with `position_size_multiplier < 1.0` exists for today in `event_calendar`, **when** the position sizing module calculates quantity, **then** the calculated quantity is multiplied by the event's `position_size_multiplier` before order placement (e.g., RBI_POLICY with 0.50 multiplier halves the quantity).

2. **Given** multiple events exist on the same day with different multipliers, **when** the position size is calculated, **then** the MINIMUM multiplier is used (strictest rule: RBI_POLICY 0.50 + FO_EXPIRY 0.70 = use 0.50).

3. **Given** an event has `position_size_multiplier = 0.0`, **when** the position sizing module evaluates, **then** the trade is blocked with reason `"EVENT_POSITION_SIZE_ZERO"` (equivalent to trading disabled).

4. **Given** a position size reduction is applied, **when** the resulting quantity drops below 1 share (broker minimum), **then** the trade is blocked with reason `"EVENT_SIZE_BELOW_MINIMUM"` and logged.

5. **Given** a position size reduction is applied, **then** the reduction is logged to the audit trail with event details (`event_type`, `original_quantity`, `reduced_quantity`, `multiplier`).

6. **Given** no events exist for today (or all events have `position_size_multiplier = 1.0`), **when** the position sizing module calculates, **then** the default quantity is used unchanged.

7. **Given** the event multiplier is applied, **then** it compounds with the confidence `position_size_modifier` (formula: `quantity = int(base_qty * confidence_modifier * event_multiplier)`).

8. **Given** symbol-specific events exist (e.g., QUARTERLY_RESULTS for RELIANCE), **when** calculating position size for that symbol, **then** both global events (symbol IS NULL) and symbol-specific events are considered, using the minimum multiplier across all.

## Tasks / Subtasks

- [x] Task 1: Extend EventAdjustment with position_size_multiplier (AC: #1, #2, #6, #8)
  - [x] 1.1 Add `position_size_multiplier: float = 1.0` field to `EventAdjustment` frozen dataclass
  - [x] 1.2 Update `get_today_adjustments()` to extract `min(e.position_size_multiplier)` from all today's events (minimum = strictest)
  - [x] 1.3 Write unit tests for position_size_multiplier in EventAdjustment
  - [x] 1.4 Write unit tests for get_today_adjustments() returning correct multiplier

- [x] Task 2: Integrate with RiskManager.calculate_position_size() (AC: #1, #3, #4, #7)
  - [x] 2.1 Add `event_position_size_multiplier: float | None = None` optional parameter to `calculate_position_size()`
  - [x] 2.2 Apply event multiplier after confidence modifier: `quantity = int(base_qty * confidence_mod * event_mult)`
  - [x] 2.3 Add `BLOCK_EVENT_POSITION_SIZE_ZERO` block reason for multiplier = 0.0
  - [x] 2.4 Add `BLOCK_EVENT_SIZE_BELOW_MINIMUM` block reason for quantity < 1 after event reduction
  - [x] 2.5 Add `event_position_size_multiplier: float | None = None` field to `PositionSizeResult`
  - [x] 2.6 Write unit tests for event position size reduction

- [x] Task 3: Audit trail logging (AC: #5)
  - [x] 3.1 Add `log_position_size_reduction()` method to `EventAdjustmentService`
  - [x] 3.2 Log EVENT_SIZE_REDUCTION via existing `audit_trade_decision()`
  - [x] 3.3 Write tests for audit logging

- [x] Task 4: Verify all existing tests still pass (AC: all)
  - [x] 4.1 Run full test suite — 1335 passed, 2 skipped, 0 failed (baseline 1313 + 22 new)

## Dev Notes

### Architecture & Patterns

- **Event data source**: `event_calendar` table (Story 5.1). The `position_size_multiplier` column is `NUMERIC(3,2)`, range 0.0-1.0, default 1.0. Already populated in seeds.
- **Seed data values**: RBI_POLICY=0.50, FO_EXPIRY=0.70, US_FED_DECISION=0.80 (see `database/seeds/event_calendar_defaults.sql`).
- **Multiple events → minimum multiplier**: PRD FR-1.3 AC#6: "if RBI (0.5) + F&O expiry (0.7), use minimum multiplier (0.5)". This differs from confidence adjustments (which are cumulative/summed). Position size uses MIN, not product.
- **Multiplier of 0.0 blocks trading**: PRD FR-1.3 error handling: "Zero position size (multiplier = 0.0): Block trading entirely."
- **Compound with confidence modifier**: The event multiplier is ADDITIONAL to the confidence `position_size_modifier`. Order: `quantity = int(base_qty * confidence_modifier * event_multiplier)`. Both are in range [0.0, 1.2] and [0.0, 1.0] respectively.
- **Symbol-scoped events**: Same logic as Story 5.2 — global (symbol IS NULL) + symbol-specific events, use min multiplier across all.

### Existing EventAdjustment (Story 5.2 — DO NOT break)

The `EventAdjustment` frozen dataclass in `backend/services/event_adjustment_service.py`:

```python
@dataclass(frozen=True)
class EventAdjustment:
    total_confidence_adjustment: int
    trading_enabled: bool
    active_events: tuple[str, ...]
    details: tuple[tuple[str, int], ...]
    # Story 5.3: ADD position_size_multiplier: float = 1.0
```

**Key integration — add field to existing dataclass, NOT create new one:**

```python
@dataclass(frozen=True)
class EventAdjustment:
    total_confidence_adjustment: int
    trading_enabled: bool
    active_events: tuple[str, ...]
    details: tuple[tuple[str, int], ...]
    position_size_multiplier: float = 1.0  # NEW: min across all events, default 1.0 = no reduction
```

Because this field has a default value of 1.0, all existing code creating `EventAdjustment` without specifying it will work unchanged — full backward compatibility.

### Existing RiskManager.calculate_position_size() (Story 4.1 — DO NOT break)

The method in `backend/core/risk_manager.py` currently:

```python
def calculate_position_size(
    self,
    account_id: str,
    symbol: str,
    entry_price: Decimal,
    sl_price: Decimal,
    capital: Decimal,
    confidence_result: ConfidenceResult,
) -> PositionSizeResult:
    # ... validates capital, confidence, SL distance ...
    risk_amount = capital * Decimal(str(self.config.risk_per_trade_pct))
    base_quantity = int(risk_amount / sl_distance)
    modifier = confidence_result.position_size_modifier  # 0.0, 1.0, or 1.2
    quantity = int(base_quantity * modifier)
    # ... sanity checks, returns PositionSizeResult ...
```

**Key integration — add optional parameter after confidence_result:**

```python
def calculate_position_size(
    self,
    account_id: str,
    symbol: str,
    entry_price: Decimal,
    sl_price: Decimal,
    capital: Decimal,
    confidence_result: ConfidenceResult,
    event_position_size_multiplier: float | None = None,  # NEW
) -> PositionSizeResult:
    # ... existing validation unchanged ...
    risk_amount = capital * Decimal(str(self.config.risk_per_trade_pct))
    base_quantity = int(risk_amount / sl_distance)
    modifier = confidence_result.position_size_modifier
    quantity = int(base_quantity * modifier)

    # Apply event multiplier AFTER confidence modifier
    if event_position_size_multiplier is not None:
        if event_position_size_multiplier == 0.0:
            return PositionSizeResult(... block_reason=BLOCK_EVENT_POSITION_SIZE_ZERO ...)
        quantity = int(quantity * event_position_size_multiplier)
        if quantity < 1:
            return PositionSizeResult(... block_reason=BLOCK_EVENT_SIZE_BELOW_MINIMUM ...)
```

Note: Pass the scalar multiplier (float), NOT the full EventAdjustment. This keeps risk_manager decoupled from the event module. The caller extracts the multiplier from EventAdjustment and passes it in.

### PositionSizeResult Extension

Add optional field to `PositionSizeResult`:

```python
@dataclass(frozen=True)
class PositionSizeResult:
    # ... existing fields ...
    event_position_size_multiplier: float | None = None  # NEW: None = no event, 0.0-1.0 = reduced
```

### Audit Trail Pattern

Follow Story 5.2's audit pattern in `EventAdjustmentService`:

```python
async def log_position_size_reduction(
    self,
    adjustment: EventAdjustment,
    original_quantity: int,
    reduced_quantity: int,
    symbol: str | None = None,
) -> None:
    """Log event-based position size reduction to audit trail (AC #5)."""
    if adjustment.position_size_multiplier >= 1.0:
        return  # No reduction applied

    event_list = ", ".join(adjustment.active_events)
    await audit_trade_decision(
        event_type="EVENT_SIZE_REDUCTION",
        event_description=(
            f"Position size reduced from {original_quantity} to {reduced_quantity} "
            f"(multiplier={adjustment.position_size_multiplier}) due to {event_list}"
        ),
        decision_reasoning=f"Active events: {event_list}",
        symbol=symbol,
    )
```

### What NOT To Do

- Do NOT implement US Fed 30-minute trading block — that's Story 5.4
- Do NOT add dashboard UI for position size display — that's Epic 14
- Do NOT create a new service class — extend existing `EventAdjustmentService` and `RiskManager`
- Do NOT create a new dataclass for event position sizing — extend `EventAdjustment`
- Do NOT modify `RiskConfig` — event multipliers are dynamic per-call, not static config
- Do NOT multiply multipliers (product) for multiple events — use MIN (strictest rule per PRD)
- Do NOT break backward compatibility — all existing methods must work exactly as before when event params are not provided
- Do NOT use Decimal for event_position_size_multiplier in RiskManager — it comes from DB as Decimal but convert to float at the service layer to match the existing `position_size_modifier: float` pattern

### Project Structure Notes

Modified files:
```
backend/services/event_adjustment_service.py  # Add position_size_multiplier to EventAdjustment + get_today_adjustments() + log_position_size_reduction()
backend/core/risk_manager.py                  # Add event_position_size_multiplier to calculate_position_size() + PositionSizeResult
tests/test_event_adjustment_service.py        # Add position_size_multiplier tests
tests/test_risk_manager.py                    # Add event position size reduction tests
```

No new files needed.

### Previous Story Intelligence

From Story 5.2 (Event-Based Confidence Threshold Increase):
- **EventAdjustment is frozen dataclass** — fields with defaults are optional and backward compatible
- **get_today_adjustments() queries**: `WHERE is_deleted = FALSE AND event_date = today`, includes global (symbol IS NULL) + symbol-specific events via `OR` clause
- **`from __future__ import annotations` + TYPE_CHECKING** used in confidence_engine to avoid circular imports — risk_manager may need similar if importing EventAdjustment type
- **Code review found**: `> 0` vs `!= 0` inconsistency — fixed. Ensure consistent handling in new code.
- **Audit pattern**: Use `audit_trade_decision()` which silently catches exceptions (never crashes trading)
- **Mock event helper** `_mock_event()` in test file includes `position_size_multiplier = Decimal("0.70")` — already set up for tests
- **Test baseline**: 1313 passed, 2 skipped, 0 failed

From Story 4.1 (Position Sizing with 1% Risk Per Trade):
- **RiskManager** uses `RiskConfig` (frozen dataclass) for per-account config
- **`calculate_position_size()`** takes `ConfidenceResult` and returns `PositionSizeResult`
- **Confidence modifier application**: `quantity = int(base_quantity * modifier)` — event multiplier goes AFTER this
- **Block reasons are module-level constants** — add new ones following the same pattern
- **PositionSizeResult has `position_size_modifier: float`** — add `event_position_size_multiplier: float | None` similarly
- **Sanity checks**: quantity < 1 and quantity > max_quantity_sanity already handled — event reduction check goes between confidence modifier and sanity checks
- **DB field is `Decimal("0.70")`** but `position_size_modifier` in PositionSizeResult is `float` — convert Decimal to float at service layer

### Testing Standards

- Framework: `pytest` + `pytest-asyncio`
- Test patterns:
  - **EventAdjustment tests**: Verify position_size_multiplier field, default value 1.0, frozen immutability
  - **get_today_adjustments tests**: Single event multiplier, multiple events MIN multiplier, zero multiplier, default when no events, symbol-specific events
  - **RiskManager tests**: Event reduction applied after confidence modifier, zero multiplier blocks, below minimum blocks, no multiplier = unchanged, compound with confidence HIGH bonus
  - **Audit tests**: Log reduction with details, skip when multiplier = 1.0, include symbol
- Use `AsyncMock` for DB session, `MagicMock` for EventCalendar instances
- Existing `_mock_event()` helper already has `position_size_multiplier` attribute — reuse it
- Must not break existing 1313 tests

### Git Intelligence

Recent commits follow pattern: `feat: Story X.Y - Title`
- Files consistently placed in established directories
- Tests always included in same commit as implementation
- Modified files use `Edit` not full rewrite

### References

- [Source: _bmad-output/planning-artifacts/prd.md#FR-1.3] — Event-Based Position Sizing Reduction: multiplier application, minimum for multiple events, zero blocks, below minimum blocks
- [Source: _bmad-output/planning-artifacts/prd.md#FR-1.2] — Event-specific rules: RBI_POLICY 50% size, FO_EXPIRY 70% size, US_FED 80% size
- [Source: _bmad-output/planning-artifacts/prd.md#FR-1.1] — Event calendar schema: position_size_multiplier field, range [0.0, 1.0]
- [Source: _bmad-output/planning-artifacts/epics.md#Epic 5, Story 5.3] — Acceptance criteria, user story
- [Source: backend/services/event_adjustment_service.py] — EventAdjustment dataclass, EventAdjustmentService (Story 5.2)
- [Source: backend/core/risk_manager.py] — RiskManager.calculate_position_size(), PositionSizeResult (Story 4.1)
- [Source: backend/models/event_calendar.py] — EventCalendar ORM model with position_size_multiplier
- [Source: backend/utils/audit.py] — audit_trade_decision() function
- [Source: database/seeds/event_calendar_defaults.sql] — Pre-populated multipliers (RBI=0.50, FO=0.70, Fed=0.80)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

N/A — no debug issues encountered.

### Completion Notes List

- All 8 ACs covered by 22 new tests (13 event adjustment + 9 risk manager)
- Full backward compatibility maintained — all new fields have defaults, all new parameters optional
- MIN multiplier rule for multiple events (not product)
- Compound formula: `quantity = int(base_qty * confidence_modifier * event_multiplier)`
- Two new block reasons: EVENT_POSITION_SIZE_ZERO, EVENT_SIZE_BELOW_MINIMUM
- Audit logging via existing audit_trade_decision pattern
- Regression: 1339 passed, 2 skipped, 0 failed (post code review)

### Code Review Findings & Fixes

| # | Severity | Finding | Fix |
|---|----------|---------|-----|
| F1 | MEDIUM | `log_position_size_reduction` logged for zero-multiplier blocked trades | Added `or == 0.0` guard |
| F2 | MEDIUM | No input validation for `event_position_size_multiplier` range [0.0, 1.0] | Added range clamping with warning log |
| F3 | MEDIUM | New block constants imported inline in test methods | Moved to top-level imports |
| F4 | MEDIUM | No test for zero-multiplier audit behavior | Added `test_audit_skips_when_zero_multiplier` |
| F5 | LOW | Early returns didn't propagate `event_position_size_multiplier` | Added field to BLOCK_CAPITAL/CONFIDENCE returns |
| F6 | LOW | Test docstring didn't reference Story 5.3 | Updated docstring |
| F7 | LOW | Pre-existing `(+{adj})` format produced `(+-10)` for negatives | Changed to `({adj:+d})` |

### Change Log

| File | Change |
|------|--------|
| backend/services/event_adjustment_service.py | Added `position_size_multiplier` to EventAdjustment, updated `get_today_adjustments()` to extract min multiplier, added `log_position_size_reduction()`. Review: fixed zero-multiplier guard (F1), fixed format string (F7) |
| backend/core/risk_manager.py | Added `BLOCK_EVENT_POSITION_SIZE_ZERO` and `BLOCK_EVENT_SIZE_BELOW_MINIMUM` constants, added `event_position_size_multiplier` to PositionSizeResult and `calculate_position_size()`. Review: added range validation (F2), propagated field in early returns (F5) |
| tests/test_event_adjustment_service.py | Added 14 tests: TestEventAdjustmentPositionSizeMultiplier (4), TestGetTodayAdjustmentsPositionSize (6), TestPositionSizeReductionAudit (4). Review: added zero-multiplier audit test (F4) |
| tests/test_risk_manager.py | Added 12 tests: TestEventPositionSizeReduction. Review: moved imports to top-level (F3), updated docstring (F6), added range/propagation tests |

### File List

- backend/services/event_adjustment_service.py
- backend/core/risk_manager.py
- tests/test_event_adjustment_service.py
- tests/test_risk_manager.py
