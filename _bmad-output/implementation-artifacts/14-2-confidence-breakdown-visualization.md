# Story 14.2: Confidence Breakdown Visualization

Status: done

## Story

As a trader,
I want to see the 6-dimension confidence breakdown for each position,
so that I understand why a trade was taken.

## Acceptance Criteria

1. **Given** I am viewing the positions table, **When** I click a position row, **Then** the row expands to show a detailed confidence breakdown section with 300ms animation.

2. **Given** a position row is expanded, **When** I view the confidence breakdown, **Then** a horizontal stacked bar chart displays the 6 dimensions: Order Flow (30%), EMA (20%), RSI (15%), MACD (15%), S/R+VWAP (10%), FII/DII (10%).

3. **Given** the confidence breakdown is displayed, **When** I view each dimension segment, **Then** each segment is color-coded distinctly (Order Flow: blue, EMA: green, RSI: purple, MACD: orange, S/R+VWAP: cyan, FII/DII: amber).

4. **Given** the confidence breakdown is displayed, **When** I view the total score, **Then** the total confidence score is displayed prominently (e.g., "72/100").

5. **Given** I expand a position row, **When** the expanded view renders, **Then** it also shows: entry details (price, time, pattern detected) and entry reasoning text.

6. **Given** one position row is expanded, **When** I click another position row, **Then** the previously expanded row collapses (accordion behavior).

7. **Given** a position has no confidence breakdown data, **When** I expand the row, **Then** a fallback message "Confidence data not available" is displayed.

8. **Given** the backend receives a request for confidence breakdown, **When** `GET /api/v1/positions/{id}/confidence` is called, **Then** it returns the 6-dimension breakdown from the `audit_log` table's `all_dimension_scores` JSONB column.

9. **Given** the expanded position view, **When** viewed on keyboard, **Then** Enter/Space toggles expansion and the row has `aria-expanded` attribute.

## Tasks / Subtasks

- [x] Task 1: Backend — Confidence breakdown REST endpoint (AC #8, #7)
  - [x] 1.1: Create `GET /api/v1/positions/{id}/confidence` endpoint in `backend/api/routes/positions.py`
  - [x] 1.2: Query `audit_log` table for most recent entry matching position's symbol/timeframe with `all_dimension_scores IS NOT NULL`
  - [x] 1.3: Create Pydantic schema `ConfidenceBreakdownResponse` with `dimension_breakdown`, `dimension_weights`, `raw_scores`, `final_score`, `dimensions_available`, `dimensions_missing`
  - [x] 1.4: Return 404 if no confidence data found for position
  - [x] 1.5: Protect with `Depends(get_current_user)` JWT auth
  - [x] 1.6: Tests: endpoint returns breakdown, 404 when no data, 401 without token

- [x] Task 2: Frontend — `ConfidenceBreakdown` type definitions (AC #2, #4)
  - [x] 2.1: Add `ConfidenceBreakdownResponse` interface to `frontend/src/lib/types.ts`
  - [x] 2.2: Add dimension metadata constants (names, colors, weights) to a new `frontend/src/lib/dimensions.ts`

- [x] Task 3: Frontend — `useConfidenceBreakdown` hook (AC #8, #7)
  - [x] 3.1: Create `frontend/src/hooks/useConfidenceBreakdown.ts`
  - [x] 3.2: Fetch `GET /api/v1/positions/{id}/confidence` via api client on demand (when row expanded)
  - [x] 3.3: Cache results by position ID to avoid redundant fetches
  - [x] 3.4: Expose `breakdown`, `isLoading`, `error` state

- [x] Task 4: Frontend — `ConfidenceChart` component (AC #2, #3, #4, #7)
  - [x] 4.1: Create `frontend/src/components/positions/ConfidenceChart.tsx`
  - [x] 4.2: Render horizontal stacked bar using pure CSS/Tailwind (no Recharts dependency needed)
  - [x] 4.3: Each dimension segment color-coded and proportionally sized
  - [x] 4.4: Total score displayed prominently as "XX/100"
  - [x] 4.5: Dimension labels with individual scores shown below the bar
  - [x] 4.6: Fallback "Confidence data not available" when breakdown is null
  - [x] 4.7: Accessible text alternative listing all dimension scores

- [x] Task 5: Frontend — `ExpandablePositionRow` update (AC #1, #5, #6, #9)
  - [x] 5.1: Update `PositionsTable.tsx` to support expandable rows with accordion behavior
  - [x] 5.2: Add `expandedId` state — only one row expanded at a time
  - [x] 5.3: Expanded section shows: entry details, ConfidenceChart, pattern detected text
  - [x] 5.4: 300ms CSS transition for expand/collapse animation
  - [x] 5.5: `aria-expanded` attribute on row, Enter/Space keyboard toggle
  - [x] 5.6: Click handler on row toggles expansion

- [x] Task 6: Integration and regression tests
  - [x] 6.1: Backend test: confidence endpoint with mock audit_log data
  - [x] 6.2: Backend test: 404 when no audit data
  - [x] 6.3: Frontend builds clean with `vite build`
  - [x] 6.4: Full regression pass

## Dev Notes

### Architecture Pattern

This story adds confidence breakdown visualization to the existing PositionsTable. The backend serves dimension data from `audit_log.all_dimension_scores` (JSONB column), and the frontend renders a horizontal stacked bar chart using pure CSS — no charting library needed for this simple visualization.

### 6-Dimension Scoring System

The `DimensionIntegrationEngine` (`backend/core/dimension_integration_engine.py`) produces a `DimensionIntegrationResult` with:
```python
@dataclass(frozen=True)
class DimensionIntegrationResult:
    final_score: int           # 0-100 weighted final score
    dimension_breakdown: dict  # Normalized 0-100 per dimension
    dimension_weights: dict    # Weights used (sum to 1.0)
    raw_scores: dict           # Raw scores before normalization
    dimensions_available: int  # How many dimensions had data
    dimensions_missing: tuple  # Which were missing
```

This result is stored as JSONB in `audit_log.all_dimension_scores` via `to_json()`.

### Dimension Metadata

| Dimension | Key | Weight | Max Raw | Color |
|-----------|-----|--------|---------|-------|
| Order Flow | `order_flow` | 30% | 30 | Blue (#3B82F6) |
| EMA Alignment | `ema` | 20% | 25 | Green (#22C55E) |
| RSI Momentum | `rsi` | 15% | 20 | Purple (#A855F7) |
| MACD Trend | `macd` | 15% | 20 | Orange (#F97316) |
| S/R+VWAP | `sr_vwap` | 10% | 20 | Cyan (#06B6D4) |
| FII/DII | `fii_dii` | 10% | [-5, +10] | Amber (#F59E0B) |

### Existing Infrastructure (DO NOT RECREATE)

- **`audit_log` model**: `backend/models/audit_log.py` — has `all_dimension_scores` JSONB, `confidence_score` int, `symbol`, `timeframe`, `pattern_detected`
- **Position REST/WS endpoints**: `backend/api/routes/positions.py` — has `PositionResponse` schema, `get_positions()`, WebSocket broadcast
- **JWT auth**: `backend/api/dependencies.py` — `get_current_user()` and `get_db()` dependencies
- **Frontend PositionsTable**: `frontend/src/components/positions/PositionsTable.tsx` — renders positions with status badges, P&L flash animations
- **Frontend types**: `frontend/src/lib/types.ts` — has `Position` interface
- **Frontend hooks**: `usePositions.ts`, `useWebSocket.ts`, `useAuth.ts`

### Backend Implementation Notes

**Confidence Breakdown Endpoint:**
```python
# In backend/api/routes/positions.py

class DimensionScore(BaseModel):
    order_flow: float | None = None
    ema: float | None = None
    rsi: float | None = None
    macd: float | None = None
    sr_vwap: float | None = None
    fii_dii: float | None = None

class ConfidenceBreakdownResponse(BaseModel):
    position_id: int
    final_score: int
    dimension_breakdown: DimensionScore
    dimension_weights: DimensionScore
    raw_scores: DimensionScore
    dimensions_available: int
    dimensions_missing: list[str]
    pattern_detected: str | None
    entry_reasoning: str | None

@router.get("/positions/{position_id}/confidence")
async def get_confidence_breakdown(
    position_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    # 1. Get position to find symbol/timeframe
    position = await db.get(Position, position_id)
    if not position:
        raise HTTPException(404, "Position not found")

    # 2. Query audit_log for most recent dimension scores
    result = await db.execute(
        select(AuditLog)
        .where(
            AuditLog.symbol == position.symbol,
            AuditLog.timeframe == position.timeframe,
            AuditLog.all_dimension_scores.isnot(None),
            AuditLog.event_type == "TRADE_ENTRY",
        )
        .order_by(AuditLog.logged_at.desc())
        .limit(1)
    )
    audit = result.scalar_one_or_none()
    if not audit or not audit.all_dimension_scores:
        raise HTTPException(404, "No confidence breakdown data")

    scores = audit.all_dimension_scores
    return ConfidenceBreakdownResponse(
        position_id=position_id,
        final_score=scores.get("final_score", 0),
        dimension_breakdown=scores.get("dimension_breakdown", {}),
        dimension_weights=scores.get("dimension_weights", {}),
        raw_scores=scores.get("raw_scores", {}),
        dimensions_available=scores.get("dimensions_available", 0),
        dimensions_missing=scores.get("dimensions_missing", []),
        pattern_detected=audit.pattern_detected,
        entry_reasoning=audit.decision_reasoning,
    )
```

### Frontend Implementation Notes

**NO Recharts needed** — The stacked bar chart is a simple horizontal bar with CSS widths proportional to dimension weights. Each segment is a `<div>` with `width: XX%` and background color.

**ConfidenceChart pattern (pure CSS):**
```tsx
// frontend/src/components/positions/ConfidenceChart.tsx
const DIMENSIONS = [
  { key: 'order_flow', label: 'Order Flow', color: '#3B82F6', weight: 0.30 },
  { key: 'ema', label: 'EMA', color: '#22C55E', weight: 0.20 },
  { key: 'rsi', label: 'RSI', color: '#A855F7', weight: 0.15 },
  { key: 'macd', label: 'MACD', color: '#F97316', weight: 0.15 },
  { key: 'sr_vwap', label: 'S/R+VWAP', color: '#06B6D4', weight: 0.10 },
  { key: 'fii_dii', label: 'FII/DII', color: '#F59E0B', weight: 0.10 },
]

// Bar segments: each has width proportional to (weight * dimension_score/100)
// So a 30% weight dimension with 80/100 score = 24% of the bar filled
```

**Expandable Row pattern:**
```tsx
// In PositionsTable.tsx
const [expandedId, setExpandedId] = useState<number | null>(null)

// Row click handler
const toggleExpand = (id: number) => {
  setExpandedId(prev => prev === id ? null : id)
}

// After each <tr>, conditionally render expanded content:
{expandedId === p.id && (
  <tr>
    <td colSpan={11} className="p-0">
      <div className="overflow-hidden transition-all duration-300">
        <ExpandedPositionContent position={p} />
      </div>
    </td>
  </tr>
)}
```

**useConfidenceBreakdown hook:**
```typescript
// Fetches on demand, caches by position ID
const cache = useRef<Record<number, ConfidenceBreakdownResponse>>({})

const fetchBreakdown = async (positionId: number) => {
  if (cache.current[positionId]) return cache.current[positionId]
  const response = await api.get(`/api/v1/positions/${positionId}/confidence`)
  cache.current[positionId] = response.data
  return response.data
}
```

### Frontend Tech Stack (ALREADY INSTALLED)

- React 19.2.0 + React Router DOM 7.13.1
- TypeScript 5.9.3
- Vite (bundler)
- Tailwind CSS 4.2.1
- shadcn/ui components (via @base-ui/react)
- Axios for HTTP
- Lucide React for icons
- **NO Recharts** — use pure CSS for the stacked bar chart

### Accessibility Requirements

- Expandable rows must have `aria-expanded="true|false"` attribute
- Enter and Space keys must toggle expansion
- ConfidenceChart must have a text alternative (sr-only) listing all dimension scores
- Focus management: expanded content should be focusable

### Project Structure Notes

- Backend endpoint added to existing `backend/api/routes/positions.py`
- Frontend components in `frontend/src/components/positions/`
- New hook in `frontend/src/hooks/useConfidenceBreakdown.ts`
- Dimension constants in `frontend/src/lib/dimensions.ts`
- Type additions in `frontend/src/lib/types.ts`

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Epic 14, Story 14.2]
- [Source: _bmad-output/planning-artifacts/architecture.md — 6-Dimension Scoring, Frontend Architecture]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md — ConfidenceChart spec, ExpandablePositionRow spec]
- [Source: backend/core/dimension_integration_engine.py — DimensionIntegrationResult, _NORMALIZERS, DimensionWeightConfig]
- [Source: backend/models/audit_log.py — all_dimension_scores JSONB column]
- [Source: backend/api/routes/positions.py — existing REST/WS endpoints]
- [Source: frontend/src/components/positions/PositionsTable.tsx — existing table component]
- [Source: _bmad-output/implementation-artifacts/14-1-real-time-positions-table-with-websocket-updates-jwt-authentication.md — Story 14.1 learnings]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

### Completion Notes List

- All 14 backend tests pass (5 REST + 5 WebSocket + 4 Confidence)
- Full regression: 2744 passed, 2 skipped
- Frontend builds clean with `vite build` (0 TypeScript errors)
- ConfidenceChart uses pure CSS stacked bar (no Recharts dependency)
- useConfidenceBreakdown hook caches results by position ID via useRef
- Expandable rows use maxHeight transition (300ms) for smooth animation
- Accordion behavior: only one row expanded at a time via expandedId state
- aria-expanded attribute on rows, Enter/Space keyboard toggle supported
- Fallback "Confidence data not available" shown when API returns 404
- sr-only text alternative lists all dimension scores for accessibility

### Review Fixes

- **H1**: Root `.gitignore` had `lib/` ignoring `frontend/src/lib/` — fixed to `/lib/` (root-only)
- **M1**: Lifted `useConfidenceBreakdown` hook to `PositionsTable` level so cache persists across row collapse/expand cycles
- **M2**: Added 'OPEN' status case to `StatusBadge` (Position model uses both 'OPEN' and 'ACTIVE')
- **M3**: Removed unused `filledWidth`/`emptyWidth` variables from ConfidenceChart

### File List

- `backend/api/routes/positions.py` (MODIFIED — confidence breakdown endpoint added in prior task)
- `tests/test_positions_api.py` (MODIFIED — confidence breakdown tests added in prior task)
- `frontend/src/lib/types.ts` (MODIFIED — added DimensionScores, ConfidenceBreakdownResponse interfaces)
- `frontend/src/lib/dimensions.ts` (NEW — dimension metadata constants)
- `frontend/src/hooks/useConfidenceBreakdown.ts` (NEW — on-demand fetch hook with caching)
- `frontend/src/components/positions/ConfidenceChart.tsx` (NEW — pure CSS stacked bar chart)
- `frontend/src/components/positions/PositionsTable.tsx` (MODIFIED — expandable rows with accordion behavior)
- `.gitignore` (MODIFIED — fixed lib/ pattern to /lib/ so frontend/src/lib/ is tracked)
