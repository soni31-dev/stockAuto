# Story 14.4: Trade History with Pagination and Filters & System Status Monitoring

Status: done

## Story

As a trader and system operator,
I want to view historical trades and real-time system health,
so that I can analyze performance and detect issues immediately.

## Acceptance Criteria

1. **Given** I navigate to `/trades` route, **When** the Trade History page loads, **Then** it displays closed positions in a paginated table (50 per page).

2. **Given** I view the trade history table, **When** I look at each row, **Then** columns show: Date, Symbol, Pattern, Timeframe, Entry, Exit, P&L, P&L%, Confidence, Duration, Exit Reason.

3. **Given** the trade history is loaded, **When** I apply filters, **Then** I can filter by: Date range, Symbol, Pattern type, Win/Loss, Timeframe.

4. **Given** I have filtered results, **When** I click "Export CSV", **Then** all filtered trades are downloaded as a CSV file.

5. **Given** I click on a trade row, **When** the row expands, **Then** it shows full details: confidence breakdown, entry reasoning from the audit log.

6. **Given** I navigate to `/status` route, **When** the System Status page loads, **Then** it displays health cards for: WebSocket status, Broker API status, Database connection status, Daily P&L summary, Open positions count.

7. **Given** health metrics are displayed, **When** I view each metric, **Then** each has green (healthy), yellow (warning), or red (critical) status badges.

8. **Given** I am on the System Status page, **When** the page auto-refreshes, **Then** status updates every 5 seconds via polling.

9. **Given** I view the System Status page, **When** I scroll down, **Then** I see recent alert history (last 50 audit log entries).

## Tasks / Subtasks

- [x] Task 1: Backend — Trade History endpoint (AC #1, #2, #3)
  - [x] 1.1: Replace stub in `backend/api/routes/trades.py` with full trade history endpoint
  - [x] 1.2: `GET /api/v1/trades` — query closed positions with: page (default 1), page_size (default 50), date_from, date_to, symbol, pattern, outcome (win/loss), timeframe
  - [x] 1.3: Response includes: trades list with computed fields (pnl_pct, duration), total_count, page, page_size, total_pages
  - [x] 1.4: Compute P&L = (exit_price - entry_price) * quantity * direction_multiplier
  - [x] 1.5: Compute duration = closed_at - opened_at
  - [x] 1.6: Compute pnl_pct from entry_price and exit_price
  - [x] 1.7: Join with audit_log to get pattern_detected, confidence_score, decision_reasoning for each trade
  - [x] 1.8: Pydantic schemas: TradeResponse, TradeListResponse, TradeFilters (as query params)
  - [x] 1.9: Protected with `Depends(get_current_user)` JWT auth

- [x] Task 2: Backend — Trade detail endpoint with confidence breakdown (AC #5)
  - [x] 2.1: `GET /api/v1/trades/{position_id}` — return full trade detail
  - [x] 2.2: Include: position data, confidence breakdown (from audit_log.all_dimension_scores), entry reasoning (from audit_log.decision_reasoning)
  - [x] 2.3: Look up audit_log where event_type='TRADE_DECISION' AND symbol matches AND trade_executed=true AND logged_at close to opened_at
  - [x] 2.4: Pydantic schema: TradeDetailResponse

- [x] Task 3: Backend — CSV export endpoint (AC #4)
  - [x] 3.1: `GET /api/v1/trades/export` — returns StreamingResponse with CSV content
  - [x] 3.2: Same filters as trades list (date_from, date_to, symbol, pattern, outcome, timeframe)
  - [x] 3.3: CSV columns: Date, Symbol, Pattern, Timeframe, Direction, Entry Price, Exit Price, Quantity, P&L, P&L%, Confidence, Duration, Exit Reason
  - [x] 3.4: Set Content-Disposition header with filename `trades-{date_from}-to-{date_to}.csv`

- [x] Task 4: Backend — Enhanced system status endpoint (AC #6, #7)
  - [x] 4.1: Extend existing `GET /api/v1/system/status` to include additional metrics
  - [x] 4.2: Add daily_pnl: sum of realized P&L from today's closed positions
  - [x] 4.3: Add open_positions_count: count of positions with status IN ('ACTIVE', 'OPEN', 'PARTIAL_EXIT')
  - [x] 4.4: Add market_data_ws: health status placeholder (connected/disconnected)
  - [x] 4.5: Add broker_api: health status from order WS orchestrator
  - [x] 4.6: Each metric returns status: "healthy"/"warning"/"critical"

- [x] Task 5: Backend — Audit log recent entries endpoint (AC #9)
  - [x] 5.1: `GET /api/v1/system/alerts` — return last 50 audit log entries
  - [x] 5.2: Return: event_type, event_description, symbol, timeframe, logged_at
  - [x] 5.3: Order by logged_at DESC, limit 50

- [x] Task 6: Backend — Tests for all new endpoints
  - [x] 6.1: Test: GET /trades returns paginated trades
  - [x] 6.2: Test: GET /trades with filters
  - [x] 6.3: Test: GET /trades/export returns CSV
  - [x] 6.4: Test: GET /trades/{id} returns trade detail with confidence
  - [x] 6.5: Test: GET /system/status returns enhanced metrics
  - [x] 6.6: Test: GET /system/alerts returns recent audit entries
  - [x] 6.7: Test: All endpoints require auth (401 without token)

- [x] Task 7: Frontend — Trade types and useTrades hook (AC #1, #2, #3)
  - [x] 7.1: Add Trade, TradeListResponse, TradeDetail, TradeFilters types to `frontend/src/lib/types.ts`
  - [x] 7.2: Create `frontend/src/hooks/useTrades.ts` — fetch trades with pagination and filters
  - [x] 7.3: Track filters state, page state, loading state
  - [x] 7.4: `exportCsv()` method triggers download

- [x] Task 8: Frontend — TradeHistory page and components (AC #1, #2, #3, #4, #5)
  - [x] 8.1: Create `frontend/src/pages/TradeHistory.tsx` — page wrapper
  - [x] 8.2: Create `frontend/src/components/trades/TradeFilters.tsx` — filter bar with date range, symbol, pattern, outcome, timeframe selects
  - [x] 8.3: Create `frontend/src/components/trades/TradeTable.tsx` — paginated table with expandable rows
  - [x] 8.4: Create `frontend/src/components/trades/TradeStats.tsx` — summary stats bar (trade count, win rate, total P&L)
  - [x] 8.5: Expandable row shows confidence breakdown (reuse ConfidenceChart) + entry reasoning
  - [x] 8.6: Pagination controls at bottom (Previous/Next + page indicator)
  - [x] 8.7: Export CSV button in stats bar

- [x] Task 9: Frontend — SystemStatus page and components (AC #6, #7, #8, #9)
  - [x] 9.1: Create `frontend/src/pages/SystemStatus.tsx` — page wrapper
  - [x] 9.2: Create `frontend/src/hooks/useSystemStatus.ts` — fetch status every 5 seconds
  - [x] 9.3: Create `frontend/src/components/system/HealthCard.tsx` — reusable card with status badge and metrics
  - [x] 9.4: Create `frontend/src/components/system/AlertHistory.tsx` — table of last 50 audit entries
  - [x] 9.5: Health cards: WebSocket, Broker API, Database, Daily P&L, Open Positions
  - [x] 9.6: Status badges: green/yellow/red based on metric thresholds
  - [x] 9.7: Auto-refresh via polling interval (5 seconds)

- [x] Task 10: Frontend — Route integration and nav
  - [x] 10.1: Add `/trades` and `/status` routes to `frontend/src/App.tsx` as protected routes
  - [x] 10.2: Add "Trade History" and "System Status" nav links to Header
  - [x] 10.3: Verify navigation works between all pages

- [x] Task 11: Integration and regression tests
  - [x] 11.1: Frontend builds clean with `vite build`
  - [x] 11.2: Full regression pass — all existing tests still pass (2761 passed, 0 failed, 2 skipped)
  - [x] 11.3: Update stub test in test_fastapi_app.py if needed (updated assertions for trades and config endpoints)

## Dev Notes

### Architecture Pattern

This story implements two new Dashboard screens:
1. **Trade History** (`/trades`) — paginated table of closed positions with filters, expandable rows, CSV export
2. **System Status** (`/status`) — health monitoring cards with auto-refresh, alert history

The backend serves trade history from the **existing `positions` table** (closed positions) enriched with audit_log data for confidence breakdown. There is NO separate `trades` table — closed positions ARE the trade history.

### Existing Infrastructure (DO NOT RECREATE)

- **`positions` table / Position model** (`backend/models/position.py`): Has all trade data — entry_price, exit_price, exit_reason, quantity, status, direction, opened_at, closed_at, sl_price, partial_exit_qty/price/time, trailing_sl_active, peak_profit, initial_sl_distance
- **`audit_log` table / AuditLog model** (`backend/models/audit_log.py`): Has confidence_score, all_dimension_scores (JSONB), pattern_detected, decision_reasoning, trade_executed, symbol, timeframe
- **Trades route stub** (`backend/api/routes/trades.py`): Currently returns `{"trades": [], "count": 0}`. REPLACE with full implementation.
- **System status endpoint** (`backend/api/routes/system.py`): Already returns status, version, uptime, database, order_websockets, kill_switch_status. EXTEND with more metrics (do NOT rewrite).
- **Route already mounted**: `main.py` — trades and system routers are already registered under `/api/v1`
- **Positions API**: `backend/api/routes/positions.py` — has ConfidenceBreakdownResponse schema. Reuse the pattern for trade detail.
- **Frontend ConfidenceChart**: `frontend/src/components/positions/ConfidenceChart.tsx` — REUSE for trade expanded row
- **Frontend dimensions**: `frontend/src/lib/dimensions.ts` — dimension metadata constants
- **JWT auth**: `backend/api/dependencies.py` — `get_current_user()` and `get_db()`
- **Axios client**: `frontend/src/lib/api.ts` with JWT interceptor
- **shadcn/ui components**: Button, Card, Input, Label, Badge, Switch, Alert, Separator, Dialog, DropdownMenu, Tabs, Select, Sonner already installed

### NO Separate Trades Table

The Position model IS the trade record. A "trade" is a Position with `status = 'CLOSED'`. The query for trade history is:
```python
select(Position).where(Position.status == 'CLOSED').order_by(Position.closed_at.desc())
```

To get confidence breakdown, join or lookup audit_log:
```python
# Find the trade decision audit entry for this position
select(AuditLog).where(
    AuditLog.event_type == 'TRADE_DECISION',
    AuditLog.symbol == position.symbol,
    AuditLog.trade_executed == True,
    AuditLog.logged_at >= position.opened_at - timedelta(minutes=5),
    AuditLog.logged_at <= position.opened_at + timedelta(minutes=5),
).order_by(AuditLog.logged_at.desc()).limit(1)
```

### Backend Implementation Notes

**Trade History Endpoint:**
```python
# backend/api/routes/trades.py
@router.get("/trades")
async def get_trades(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    date_from: date | None = None,
    date_to: date | None = None,
    symbol: str | None = None,
    pattern: str | None = None,
    outcome: str | None = None,  # "win" or "loss"
    timeframe: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    query = select(Position).where(Position.status == 'CLOSED')
    # Apply filters...
    # Count total
    # Apply pagination: .offset((page-1)*page_size).limit(page_size)
    # For each position, compute P&L, duration, pnl_pct
    # Return { trades: [...], total_count, page, page_size, total_pages }
```

**P&L Computation:**
```python
direction_mult = 1 if position.direction == 'LONG' else -1
pnl = float(position.exit_price - position.entry_price) * position.quantity * direction_mult
pnl_pct = (float(position.exit_price) - float(position.entry_price)) / float(position.entry_price) * 100 * direction_mult
duration_seconds = (position.closed_at - position.opened_at).total_seconds()
```

**CSV Export:**
```python
from fastapi.responses import StreamingResponse
import csv
import io

@router.get("/trades/export")
async def export_trades(
    # same filters as get_trades but no pagination
    ...
):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Symbol", "Pattern", ...])
    for trade in trades:
        writer.writerow([...])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=trades-{date_from}-to-{date_to}.csv"}
    )
```

**Enhanced System Status:**
```python
# EXTEND existing get_system_status in backend/api/routes/system.py
# Add these to the existing return dict:
daily_pnl = await _compute_daily_pnl(db)  # Sum closed position P&L for today
open_count = await _count_open_positions(db)  # Count active/partial positions
# Add status levels based on thresholds
```

**Alerts Endpoint:**
```python
@router.get("/alerts")
async def get_alerts(
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    result = await db.execute(
        select(AuditLog)
        .order_by(AuditLog.logged_at.desc())
        .limit(50)
    )
    return {"alerts": [...], "count": ...}
```

### Frontend Implementation Notes

**Trade Types:**
```typescript
// Add to frontend/src/lib/types.ts
export interface Trade {
  id: number
  symbol: string
  timeframe: string
  direction: 'LONG' | 'SHORT'
  pattern_detected: string | null
  confidence_score: number | null
  entry_price: number
  exit_price: number
  quantity: number
  pnl: number
  pnl_pct: number
  duration_seconds: number
  exit_reason: string | null
  opened_at: string
  closed_at: string
  account_id: string
}

export interface TradeListResponse {
  trades: Trade[]
  total_count: number
  page: number
  page_size: number
  total_pages: number
}

export interface TradeDetail extends Trade {
  dimension_breakdown: DimensionScores | null
  dimension_weights: DimensionScores | null
  raw_scores: DimensionScores | null
  entry_reasoning: string | null
}

export interface SystemStatusResponse {
  status: string
  version: string
  uptime_seconds: number
  database: string
  order_websockets: Record<string, unknown>
  kill_switch_status: Record<string, unknown>
  daily_pnl: number
  open_positions_count: number
  market_data_ws: string
  broker_api: string
  timestamp: string
}

export interface AlertEntry {
  id: number
  event_type: string
  event_description: string
  symbol: string | null
  timeframe: string | null
  logged_at: string
}
```

**useTrades Hook Pattern:**
```typescript
// frontend/src/hooks/useTrades.ts
export function useTrades() {
  const [trades, setTrades] = useState<Trade[]>([])
  const [totalCount, setTotalCount] = useState(0)
  const [page, setPage] = useState(1)
  const [filters, setFilters] = useState<TradeFilters>({})
  const [isLoading, setIsLoading] = useState(true)

  const fetchTrades = useCallback(async () => {
    const params = new URLSearchParams()
    params.set('page', String(page))
    params.set('page_size', '50')
    // Add filters to params...
    const response = await api.get(`${API_BASE_URL}/trades?${params}`)
    // Update state
  }, [page, filters])

  const exportCsv = useCallback(async () => {
    const params = new URLSearchParams()
    // Add filters to params...
    const response = await api.get(`${API_BASE_URL}/trades/export?${params}`, {
      responseType: 'blob'
    })
    // Create download link
    const url = window.URL.createObjectURL(new Blob([response.data]))
    const link = document.createElement('a')
    link.href = url
    link.download = `trades.csv`
    link.click()
  }, [filters])
}
```

**Component Structure:**
```
frontend/src/
├── pages/
│   ├── TradeHistory.tsx        # NEW — /trades page
│   └── SystemStatus.tsx        # NEW — /status page
├── components/
│   ├── trades/                 # NEW directory
│   │   ├── TradeTable.tsx      # Paginated trades table with expandable rows
│   │   ├── TradeFilters.tsx    # Filter bar
│   │   └── TradeStats.tsx      # Summary stats
│   └── system/                 # NEW directory
│       ├── HealthCard.tsx      # Reusable health metric card
│       └── AlertHistory.tsx    # Recent audit log entries table
├── hooks/
│   ├── useTrades.ts            # NEW — trade history hook
│   └── useSystemStatus.ts     # NEW — system status polling hook
```

**Reuse ConfidenceChart** from `frontend/src/components/positions/ConfidenceChart.tsx` in trade expanded rows. It takes `dimensionBreakdown` and `finalScore` props.

**Navigation additions** to Header.tsx:
```tsx
<Link to="/trades" className="text-sm text-muted-foreground hover:text-foreground">
  Trade History
</Link>
<Link to="/status" className="text-sm text-muted-foreground hover:text-foreground">
  System Status
</Link>
```

### shadcn/ui Components Needed

All required components are already installed:
- **Card** — for health metric cards
- **Badge** — for status badges (green/yellow/red)
- **Select** — for filter dropdowns
- **Button** — for pagination, export
- **Input** — for date range filter
- **Tabs** — if needed for trade detail sections
- **Table** — for trade history (use standard HTML table or shadcn Table if installed)

Check if `@/components/ui/table.tsx` exists. If not, install: `cd frontend && npx shadcn@latest add table`

### Pagination Pattern

Backend returns: `{ trades: [...], total_count: 150, page: 1, page_size: 50, total_pages: 3 }`

Frontend pagination controls:
```tsx
<div className="flex items-center justify-between">
  <span>Showing {startIndex}-{endIndex} of {totalCount} trades</span>
  <div className="flex gap-2">
    <Button onClick={() => setPage(p => p - 1)} disabled={page <= 1}>Previous</Button>
    <span>Page {page} of {totalPages}</span>
    <Button onClick={() => setPage(p => p + 1)} disabled={page >= totalPages}>Next</Button>
  </div>
</div>
```

### Filter URL Persistence

Save filters in URL query params for shareable links:
```typescript
import { useSearchParams } from 'react-router-dom'
const [searchParams, setSearchParams] = useSearchParams()
// Read filters from URL on mount
// Update URL when filters change
```

### Project Structure Notes

- Backend trade endpoint: `backend/api/routes/trades.py` (MODIFY — replace stub)
- Backend system endpoint: `backend/api/routes/system.py` (MODIFY — extend existing)
- Frontend pages: `frontend/src/pages/TradeHistory.tsx`, `frontend/src/pages/SystemStatus.tsx` (NEW)
- Frontend trade components: `frontend/src/components/trades/` (NEW directory)
- Frontend system components: `frontend/src/components/system/` (NEW directory)
- Frontend hooks: `frontend/src/hooks/useTrades.ts`, `frontend/src/hooks/useSystemStatus.ts` (NEW)
- Frontend types: `frontend/src/lib/types.ts` (MODIFY — add Trade, SystemStatus types)
- Frontend routing: `frontend/src/App.tsx` (MODIFY — add /trades and /status routes)
- Frontend nav: `frontend/src/components/shared/Header.tsx` (MODIFY — add Trade History and System Status nav links)

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Epic 14, Story 14.4]
- [Source: _bmad-output/planning-artifacts/architecture.md — REST API Structure, Trade History, System Status]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md — Trade History Screen, System Status Screen, Filter Patterns]
- [Source: backend/models/position.py — Position model with all trade data columns]
- [Source: backend/models/audit_log.py — AuditLog model for confidence/reasoning data]
- [Source: backend/api/routes/trades.py — Current stub endpoint]
- [Source: backend/api/routes/system.py — Current system status endpoint]
- [Source: backend/api/routes/positions.py — ConfidenceBreakdownResponse pattern]
- [Source: frontend/src/components/positions/ConfidenceChart.tsx — Reusable confidence visualization]
- [Source: _bmad-output/implementation-artifacts/14-3-configuration-panel-with-150-parameters.md — Story 14.3 learnings]

## Dev Agent Record

### Agent Model Used

{{agent_model_name_version}}

### Debug Log References

### Completion Notes List

- Trade history derived from closed Position records — no separate trades table needed
- P&L computed server-side: (exit - entry) * qty * direction_mult for both absolute and percentage
- Duration computed from closed_at - opened_at as total_seconds()
- Audit log correlation uses symbol + ±5min timestamp window to find TRADE_DECISION entries
- CSV export uses StreamingResponse with io.StringIO for memory efficiency
- System status extended (not rewritten) — added daily_pnl, open_positions_count, database_health, broker_api, market_data_ws
- ConfidenceChart reused in trade detail via constructing ConfidenceBreakdownResponse from TradeDetail data
- Frontend auto-refresh for system status uses 5-second setInterval polling
- Existing test assertions updated: test_fastapi_app.py trades stub → paginated response, config stub → categories response

### File List

**Modified:**
- `backend/api/routes/trades.py` — Full trade history implementation (GET /trades, GET /trades/export, GET /trades/{id})
- `backend/api/routes/system.py` — Extended system status + GET /system/alerts endpoint
- `frontend/src/lib/types.ts` — Added Trade, TradeListResponse, TradeDetail, TradeFilters, SystemStatusResponse, AlertEntry interfaces
- `frontend/src/App.tsx` — Added /trades and /status routes
- `frontend/src/components/shared/Header.tsx` — Added Trade History and System Status nav links
- `tests/test_fastapi_app.py` — Updated trades and config test assertions for new response shapes
- `tests/test_account_config.py` — Updated config test assertion for new categories response shape

**New:**
- `frontend/src/hooks/useTrades.ts` — Trade history hook with pagination, filters, CSV export
- `frontend/src/hooks/useSystemStatus.ts` — System status polling hook (5s interval)
- `frontend/src/pages/TradeHistory.tsx` — Trade history page wrapper
- `frontend/src/pages/SystemStatus.tsx` — System status page wrapper
- `frontend/src/components/trades/TradeTable.tsx` — Paginated table with expandable rows
- `frontend/src/components/trades/TradeFilters.tsx` — Filter bar component
- `frontend/src/components/trades/TradeStats.tsx` — Summary stats bar with export button
- `frontend/src/components/system/HealthCard.tsx` — Reusable health metric card
- `frontend/src/components/system/AlertHistory.tsx` — Audit log entries table
- `tests/test_trades_api.py` — 8 backend tests for trade history and system status APIs
