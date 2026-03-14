# Story 14.6: Event Calendar Dashboard UI Integration

Status: done

## Story

As a trader,
I want to see upcoming events in the Dashboard,
so that I'm aware of what risk adjustments are active.

## Acceptance Criteria

1. **Given** events exist in the database, **When** I view the Dashboard, **Then** a "Upcoming Events" panel displays events for the next 7 days.

2. **And** each event shows: date, time, symbol, type, impact level.

3. **And** events happening today are highlighted in yellow.

4. **And** active event-based adjustments (confidence increase, size reduction, trading block) are shown with status badges.

## Tasks / Subtasks

- [x] Task 1: Frontend — Event type definition and useEvents hook (AC #1)
  - [x] 1.1: Add `CalendarEvent` and `EventListResponse` interfaces to `frontend/src/lib/types.ts`
  - [x] 1.2: Create `frontend/src/hooks/useEvents.ts` — fetches upcoming events from `GET /api/v1/events/upcoming?days=7`
  - [x] 1.3: Auto-refresh events every 60 seconds (events change infrequently)
  - [x] 1.4: Return `{ events, isLoading, error, refetch }` following existing hook patterns

- [x] Task 2: Frontend — UpcomingEventsPanel component (AC #1, #2, #3)
  - [x] 2.1: Create `frontend/src/components/events/UpcomingEventsPanel.tsx` — card panel with "Upcoming Events" title
  - [x] 2.2: Display each event as a row: date, time (or "All Day"), symbol (or "Global"), event type, impact level badge
  - [x] 2.3: Highlight today's events with yellow/warning background (`bg-warning/20` with `border-l-2 border-warning`)
  - [x] 2.4: Show empty state when no upcoming events exist
  - [x] 2.5: Scrollable content area with max-height for the panel

- [x] Task 3: Frontend — Event adjustment status badges (AC #4)
  - [x] 3.1: Show confidence adjustment badge (e.g., "-10 pts" in red, "+5 pts" in green) when `confidence_adjustment !== 0`
  - [x] 3.2: Show position size badge (e.g., "50% size") when `position_size_multiplier < 1.0`
  - [x] 3.3: Show "TRADING BLOCKED" badge in red when `trading_enabled === false`
  - [x] 3.4: Show risk level as a colored Badge: HIGH=red, MEDIUM=yellow, LOW=green

- [x] Task 4: Frontend — Dashboard integration (AC #1)
  - [x] 4.1: Add UpcomingEventsPanel to `Dashboard.tsx` below PositionsTable
  - [x] 4.2: Pass events data from useEvents hook

- [x] Task 5: Frontend — Add/Edit event modal (AC #1, supporting CRUD)
  - [x] 5.1: Create `frontend/src/components/events/EventFormDialog.tsx` — dialog for creating and editing events
  - [x] 5.2: Form fields: event_type (select), event_date (input date), event_time (input time, optional), symbol (input, optional), risk_level (select), confidence_adjustment (number input), position_size_multiplier (number input), trading_enabled (switch), notes (textarea)
  - [x] 5.3: Validate event_type against allowed types, confidence_adjustment range [-20, 20], position_size_multiplier range [0, 1]
  - [x] 5.4: POST to `/api/v1/events` for create, PATCH to `/api/v1/events/{id}` for edit
  - [x] 5.5: Add "Add Event" button to UpcomingEventsPanel header
  - [x] 5.6: Add edit (pencil icon) and delete (trash icon) action buttons per event row
  - [x] 5.7: Delete calls `DELETE /api/v1/events/{id}` with confirmation dialog

- [x] Task 6: Frontend — Build verification and regression
  - [x] 6.1: Frontend builds clean with `vite build`
  - [x] 6.2: All existing backend tests still pass (2761 passed, 0 failed, 2 skipped)
  - [x] 6.3: Verify event panel renders with mock/real data

## Dev Notes

### Architecture Pattern

This story adds an **Upcoming Events panel** to the Dashboard. The backend is already fully implemented (Story 5.1) with comprehensive CRUD endpoints and test coverage (45+ tests). This story is **purely frontend** — adding a useEvents hook, UpcomingEventsPanel component, EventFormDialog for CRUD, and Dashboard integration.

### Existing Infrastructure (DO NOT RECREATE)

- **Event Calendar model** (`backend/models/event_calendar.py`): `EventCalendar` ORM with 15 columns including `event_type`, `event_date`, `event_time`, `symbol`, `risk_level`, `confidence_adjustment`, `position_size_multiplier`, `trading_enabled`, `notes`, `is_recurring`, `is_deleted` (soft delete).
- **Pydantic schemas** (`backend/schemas/event_calendar.py`): `EventCreate`, `EventUpdate`, `EventResponse`, `EventListResponse`.
- **CRUD endpoints** (`backend/api/routes/events.py`):
  - `POST /api/v1/events` — create event (201)
  - `GET /api/v1/events` — list with optional filters (event_type, symbol, start_date, end_date)
  - `GET /api/v1/events/upcoming?days=7` — list events within next N days (use this for the panel)
  - `GET /api/v1/events/{event_id}` — get single event
  - `PATCH /api/v1/events/{event_id}` — update event fields
  - `DELETE /api/v1/events/{event_id}` — soft-delete event
- **Event adjustment service** (`backend/services/event_adjustment_service.py`): `EventAdjustment` dataclass with `total_confidence_adjustment`, `trading_enabled`, `active_events`, `position_size_multiplier`.
- **Database seeds** (`database/seeds/event_calendar_defaults.sql`): 26 pre-populated events for 2026.

### Valid Event Types and Risk Levels

```python
VALID_EVENT_TYPES = {
    "RBI_POLICY", "FO_EXPIRY", "UNION_BUDGET", "ELECTION_RESULTS",
    "US_FED_DECISION", "EARNINGS_SEASON", "QUARTERLY_RESULTS",
    "CORPORATE_ACTION", "CUSTOM",
}
VALID_RISK_LEVELS = {"HIGH", "MEDIUM", "LOW"}
```

### API Response Shape

**GET /api/v1/events/upcoming?days=7** returns:
```json
{
  "events": [
    {
      "id": "uuid-string",
      "event_type": "FO_EXPIRY",
      "event_date": "2026-03-19",
      "event_time": null,
      "symbol": null,
      "risk_level": "MEDIUM",
      "confidence_adjustment": -5,
      "position_size_multiplier": "0.75",
      "trading_enabled": true,
      "notes": "Monthly F&O expiry",
      "is_recurring": true,
      "recurrence_pattern": "monthly_last_thursday",
      "created_at": "2026-01-01T00:00:00+05:30",
      "updated_at": "2026-01-01T00:00:00+05:30"
    }
  ],
  "count": 1
}
```

### Type Definition to Add

```typescript
// Add to frontend/src/lib/types.ts
export interface CalendarEvent {
  id: string
  event_type: string
  event_date: string
  event_time: string | null
  symbol: string | null
  risk_level: string
  confidence_adjustment: number
  position_size_multiplier: number
  trading_enabled: boolean
  notes: string | null
  is_recurring: boolean
  recurrence_pattern: string | null
  created_at: string
  updated_at: string
}

export interface CalendarEventListResponse {
  events: CalendarEvent[]
  count: number
}
```

### Component Design

**UpcomingEventsPanel:**
- Card with header "Upcoming Events" + "Add Event" button
- Scrollable list of event rows, max-height ~300px
- Today's events: `bg-warning/20 border-l-2 border-warning`
- Empty state: "No upcoming events in the next 7 days"

**Event Row:**
```
[DATE] [TIME] [SYMBOL/Global] [TYPE Badge] [RISK Badge] [Adjustment Badges] [Actions]
```

**Adjustment Badges:**
- Confidence: `Badge variant="outline"` showing "-10 pts" (red text) or "+5 pts" (green text)
- Position size: `Badge variant="outline"` showing "50% size" when < 1.0
- Trading blocked: `Badge variant="destructive"` showing "BLOCKED"

**Risk Level Colors:**
- HIGH: `bg-loss/20 text-loss`
- MEDIUM: `bg-warning/20 text-warning`
- LOW: `bg-profit/20 text-profit`

### Event Type Display Labels

Map backend types to human-readable labels:
```typescript
const EVENT_TYPE_LABELS: Record<string, string> = {
  RBI_POLICY: "RBI Policy",
  FO_EXPIRY: "F&O Expiry",
  UNION_BUDGET: "Union Budget",
  ELECTION_RESULTS: "Election",
  US_FED_DECISION: "US Fed",
  EARNINGS_SEASON: "Earnings",
  QUARTERLY_RESULTS: "Q Results",
  CORPORATE_ACTION: "Corp Action",
  CUSTOM: "Custom",
}
```

### Dashboard Layout Update

Current Dashboard is minimal (just PositionsTable). Add UpcomingEventsPanel below:
```tsx
<div className="p-6 space-y-6">
  <header>...</header>
  <PositionsTable />
  <UpcomingEventsPanel events={events} isLoading={isLoading} onRefetch={refetch} />
</div>
```

### Project Structure Notes

- New components go in `frontend/src/components/events/` (new directory)
- New hook in `frontend/src/hooks/useEvents.ts`
- Type additions in `frontend/src/lib/types.ts`
- Follow existing patterns: PascalCase components, camelCase hooks with `use` prefix
- Use existing shadcn/ui components: Card, Badge, Button, Dialog, Select, Input, Label, Switch

### shadcn/ui Components Needed

All required components already installed:
- **Card** (CardContent, CardHeader, CardTitle) — panel container
- **Badge** — event type, risk level, adjustment indicators
- **Button** — add event, edit, delete actions
- **Dialog** (DialogContent, DialogHeader, DialogTitle, DialogFooter) — add/edit form
- **Select** — event_type and risk_level dropdowns
- **Input** — date, time, symbol, numeric fields
- **Label** — form labels
- **Switch** — trading_enabled toggle

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 14.6 acceptance criteria]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md — Dashboard layout, color theme]
- [Source: _bmad-output/planning-artifacts/architecture.md — Event calendar references]
- [Source: backend/models/event_calendar.py — EventCalendar ORM model]
- [Source: backend/schemas/event_calendar.py — EventCreate, EventUpdate, EventResponse schemas]
- [Source: backend/api/routes/events.py — CRUD endpoints for events]
- [Source: backend/services/event_adjustment_service.py — EventAdjustment service]
- [Source: database/seeds/event_calendar_defaults.sql — 26 seed events]
- [Source: frontend/src/hooks/useKillSwitch.ts — Hook pattern reference]
- [Source: frontend/src/pages/Dashboard.tsx — Current dashboard structure]
- [Source: frontend/src/lib/types.ts — Existing type definitions]

## Dev Agent Record

### Agent Model Used

{{agent_model_name_version}}

### Debug Log References

### Completion Notes List

- CalendarEvent and CalendarEventListResponse types added to lib/types.ts
- useEvents hook polls GET /events/upcoming?days=7 every 60s, returns { events, isLoading, error, refetch }
- UpcomingEventsPanel renders Card with scrollable event list, "Add Event" button, edit/delete actions per row
- Today's events highlighted with bg-warning/20 and border-l-2 border-warning
- Event adjustment badges: confidence adjustment (red/green), position size %, "BLOCKED" when trading disabled
- Risk level colored badges: HIGH=red, MEDIUM=yellow, LOW=green
- EventFormDialog handles create (POST) and edit (PATCH) with full form validation
- Delete uses confirmation dialog with soft-delete via DELETE endpoint
- Dashboard.tsx integrates UpcomingEventsPanel below PositionsTable
- All backend endpoints already existed from Story 5.1 — this story was purely frontend
- Frontend builds clean, all 2761 backend tests pass

### File List

**New:**
- `frontend/src/hooks/useEvents.ts` — Event fetching hook with 60s polling
- `frontend/src/components/events/UpcomingEventsPanel.tsx` — Upcoming events card panel
- `frontend/src/components/events/EventFormDialog.tsx` — Create/edit event dialog

**Modified:**
- `frontend/src/lib/types.ts` — Added CalendarEvent and CalendarEventListResponse interfaces
- `frontend/src/pages/Dashboard.tsx` — Integrated UpcomingEventsPanel with useEvents hook
