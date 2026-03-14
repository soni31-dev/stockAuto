# Story 14.3: Configuration Panel with 150+ Parameters

Status: done

## Story

As a system operator,
I want to edit all 150+ system parameters via the Dashboard,
so that I can tune the system without code changes.

## Acceptance Criteria

1. **Given** I navigate to `/config` route, **When** the Config Panel loads, **Then** it displays parameters grouped by category tabs: Risk Management, Confidence Thresholds, Timeframes, Indicators, Watchlist, Events.

2. **Given** I view a category tab, **When** I see parameters listed, **Then** each parameter shows: name, current value, data type, min/max constraints, description.

3. **Given** I edit a parameter value, **When** I blur the input field, **Then** inline validation prevents invalid values (e.g., confidence threshold >100, values outside min/max range).

4. **Given** I have made valid changes, **When** I click "Save Configuration", **Then** changes are saved to `system_config` table via `PUT /api/v1/config` endpoint and a success toast is shown.

5. **Given** I have unsaved changes, **When** I try to navigate away, **Then** a warning banner "Unsaved changes will be lost" is displayed.

6. **Given** a parameter is marked `is_editable = false`, **When** I view that parameter, **Then** it is displayed but the input is disabled (read-only).

7. **Given** I want to reset parameters, **When** I click "Reset Defaults" for a category, **Then** all parameters in that category are reset to their `default_value`.

8. **Given** the backend receives a config update request, **When** `PUT /api/v1/config` is called with parameter changes, **Then** parameter changes are validated, saved, and logged in the audit trail.

9. **Given** I want to search for a parameter, **When** I type in the search box, **Then** parameters are filtered across all categories by name or description.

## Tasks / Subtasks

- [x] Task 1: Backend — SystemConfig ORM model (AC #2, #6)
  - [x] 1.1: Create `backend/models/system_config.py` with SQLAlchemy model matching `system_config` table schema
  - [x] 1.2: Model imported directly where needed (project convention — `__init__.py` not used for re-exports)
  - [x] 1.3: Tests: model creation, constraints validation

- [x] Task 2: Backend — Config CRUD REST endpoints (AC #4, #8, #7)
  - [x] 2.1: Replace stub in `backend/api/routes/config.py` with full implementation
  - [x] 2.2: `GET /api/v1/config` — returns all parameters grouped by category with metadata
  - [x] 2.3: `GET /api/v1/config?category={cat}` — filter by category
  - [x] 2.4: `PUT /api/v1/config` — batch update multiple parameters with validation
  - [x] 2.5: `POST /api/v1/config/reset` — reset category to defaults
  - [x] 2.6: Validate each parameter: check data_type, check min/max range, check is_editable
  - [x] 2.7: Log config changes to audit_log table (event_type="CONFIG_CHANGE")
  - [x] 2.8: Create Pydantic schemas: ConfigParameterResponse, ConfigUpdateItem, ConfigUpdateRequest, ConfigUpdateResponse, ConfigResetRequest, ConfigResetResponse
  - [x] 2.9: All endpoints protected with `Depends(get_current_user)` JWT auth
  - [x] 2.10: Tests: 9 tests covering GET, PUT, reset, validation, auth

- [x] Task 3: Frontend — Install missing shadcn/ui components (AC #1)
  - [x] 3.1: Install `tabs` component via shadcn CLI
  - [x] 3.2: Install `select` component
  - [x] 3.3: Install `sonner` toast component
  - [x] 3.4: Verify build clean after installation

- [x] Task 4: Frontend — Type definitions and API hook (AC #1, #2)
  - [x] 4.1: Add `ConfigParameter`, `ConfigResponse`, `ConfigUpdatePayload` interfaces to `frontend/src/lib/types.ts`
  - [x] 4.2: Create `frontend/src/hooks/useConfig.ts` with fetchConfig, updateParam, save, resetCategory
  - [x] 4.3: Track dirty state and validation errors per parameter
  - [x] 4.4: Expose config, isLoading, isDirty, hasErrors, errors, save, resetCategory state

- [x] Task 5: Frontend — ConfigPanel page and components (AC #1, #2, #3, #5, #6, #9)
  - [x] 5.1: Create `frontend/src/pages/Configuration.tsx` with tabbed layout
  - [x] 5.2: Create `frontend/src/components/config/ConfigPanel.tsx` — main panel with 6 tabs, search, save/reset buttons
  - [x] 5.3: Create `frontend/src/components/config/ParamEditor.tsx` — parameter row with label, input, range, description
  - [x] 5.4: Input types by data_type: number for int/float, Switch for bool, text for string
  - [x] 5.5: Inline validation — red border + error message for invalid values
  - [x] 5.6: Disabled inputs for `is_editable = false` parameters
  - [x] 5.7: Search box filters parameters by name or description across all tabs
  - [x] 5.8: "Unsaved changes" warning banner when isDirty
  - [x] 5.9: Success toast on save, error toast on failure

- [x] Task 6: Frontend — Route integration (AC #1)
  - [x] 6.1: Add `/config` route to `frontend/src/App.tsx` as protected route
  - [x] 6.2: Add "Configuration" nav link to Header component
  - [x] 6.3: Added Toaster component to App.tsx

- [x] Task 7: Integration and regression tests
  - [x] 7.1: Backend test: GET config returns grouped parameters
  - [x] 7.2: Backend test: PUT config validates and persists
  - [x] 7.3: Backend test: PUT config rejects invalid values
  - [x] 7.4: Backend test: PUT config rejects non-editable parameters
  - [x] 7.5: Backend test: POST reset restores defaults
  - [x] 7.6: Backend test: 401 without token (3 tests)
  - [x] 7.7: Frontend builds clean with `vite build`
  - [x] 7.8: Full regression pass — 2753 passed, 0 failed, 2 skipped

## Dev Notes

### Architecture Pattern

This story implements the Dashboard's configuration management UI. The backend serves parameters from the existing `system_config` PostgreSQL table via REST endpoints. The frontend renders a tabbed interface using shadcn/ui Tabs component, with parameter editing via form inputs with inline validation.

### Existing Infrastructure (DO NOT RECREATE)

- **`system_config` table**: Already exists in `database/schemas/system_config.sql` with columns: parameter_name (UNIQUE), parameter_value (TEXT), data_type, category, min_value, max_value, default_value, description, is_editable
- **50+ seed files**: Parameters already seeded across categories in `database/seeds/` (risk_config.sql, ema_config.sql, confidence_config.sql, etc.)
- **Config route stub**: `backend/api/routes/config.py` — currently returns `{"config": {}, "editable": False}`. REPLACE with full implementation.
- **Config route already mounted**: `main.py` line 45: `app.include_router(config.router, prefix="/api/v1")` — no changes to main.py needed
- **ConfigResolver service**: `backend/services/config_resolver.py` — handles per-account config resolution. Story 14.3 focuses on SYSTEM-LEVEL config, not per-account.
- **JWT auth**: `backend/api/dependencies.py` — `get_current_user()` and `get_db()` dependencies
- **Frontend auth**: `frontend/src/contexts/AuthContext.tsx`, `frontend/src/hooks/useAuth.ts`, `frontend/src/lib/api.ts` with Axios interceptor
- **Audit log model**: `backend/models/audit_log.py` — use for logging config changes

### NO SQLAlchemy Model Exists Yet

The `system_config` table exists in SQL but there is NO `backend/models/system_config.py` ORM model. You MUST create one. Follow the pattern from `backend/models/audit_log.py` or `backend/models/position.py`.

### Backend Implementation Notes

**SystemConfig ORM Model:**
```python
# backend/models/system_config.py
from sqlalchemy import Boolean, Column, DateTime, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from backend.database import Base

class SystemConfig(Base):
    __tablename__ = "system_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    parameter_name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    parameter_value: Mapped[str] = mapped_column(Text, nullable=False)
    data_type: Mapped[str] = mapped_column(String, nullable=False)  # int, float, bool, string, json
    category: Mapped[str] = mapped_column(String, nullable=False)
    min_value: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    max_value: Mapped[float | None] = mapped_column(Numeric, nullable=True)
    default_value: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_editable: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
```

**Config API Endpoints:**
```python
# GET /api/v1/config — returns parameters grouped by category
@router.get("/config")
async def get_config(
    category: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    query = select(SystemConfig)
    if category:
        query = query.where(SystemConfig.category == category)
    query = query.order_by(SystemConfig.category, SystemConfig.parameter_name)
    result = await db.execute(query)
    params = result.scalars().all()
    # Group by category
    grouped = {}
    for p in params:
        grouped.setdefault(p.category, []).append(p)
    return {"categories": grouped}

# PUT /api/v1/config — batch update parameters
@router.put("/config")
async def update_config(
    updates: ConfigUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    # For each parameter:
    # 1. Load from DB
    # 2. Check is_editable
    # 3. Validate data_type and min/max range
    # 4. Update parameter_value
    # 5. Log to audit_log
    ...

# POST /api/v1/config/reset — reset category to defaults
@router.post("/config/reset")
async def reset_config(
    body: ConfigResetRequest,
    db: AsyncSession = Depends(get_db),
    current_user: str = Depends(get_current_user),
):
    # Set parameter_value = default_value for all params in category
    ...
```

**Pydantic Schemas:**
```python
class ConfigParameterResponse(BaseModel):
    parameter_name: str
    parameter_value: str
    data_type: str
    category: str
    min_value: float | None = None
    max_value: float | None = None
    default_value: str
    description: str | None = None
    is_editable: bool
    model_config = {"from_attributes": True}

class ConfigUpdateItem(BaseModel):
    parameter_name: str
    parameter_value: str

class ConfigUpdateRequest(BaseModel):
    parameters: list[ConfigUpdateItem]

class ConfigResetRequest(BaseModel):
    category: str
```

**Audit Trail Logging Pattern:**
```python
from backend.models.audit_log import AuditLog

audit_entry = AuditLog(
    event_type="CONFIG_CHANGE",
    symbol=None,
    timeframe=None,
    pattern_detected=None,
    confidence_score=None,
    decision_reasoning=f"Config updated: {param.parameter_name} from '{old_value}' to '{new_value}'",
)
db.add(audit_entry)
```

### Frontend Implementation Notes

**Missing shadcn/ui Components — MUST INSTALL:**
- `tabs` — for category tab navigation
- `select` — for dropdown parameter inputs
- `sonner` — for success/error toast notifications

Install with:
```bash
cd frontend && npx shadcn@latest add tabs select sonner
```

After installing sonner, add `<Toaster />` to the App layout (in `App.tsx` or Layout component).

**ConfigPanel Component Pattern:**
```tsx
// frontend/src/pages/Configuration.tsx
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

const CATEGORIES = [
  { key: 'risk_management', label: 'Risk Management' },
  { key: 'confidence', label: 'Confidence' },
  { key: 'timeframes', label: 'Timeframes' },
  { key: 'indicators', label: 'Indicators' },
  { key: 'stock_selection', label: 'Watchlist' },
  { key: 'events', label: 'Events' },
]

// Tabbed layout with parameter grid per category
```

**ParamEditor Component:**
```tsx
// frontend/src/components/config/ParamEditor.tsx
// Renders appropriate input based on data_type:
// - "int" | "float" → <Input type="number" step={type === 'float' ? '0.01' : '1'} />
// - "bool" → <Switch />
// - "string" → <Input type="text" />
// - "json" → <textarea />
// Shows min/max as muted text, description below
// Red border + error message when validation fails
// Disabled when is_editable = false
```

**useConfig Hook:**
```typescript
// frontend/src/hooks/useConfig.ts
export function useConfig() {
  const [config, setConfig] = useState<Record<string, ConfigParameter[]>>({})
  const [dirtyParams, setDirtyParams] = useState<Record<string, string>>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [isLoading, setIsLoading] = useState(true)

  const fetchConfig = async () => {
    const response = await api.get(`${API_BASE_URL}/config`)
    setConfig(response.data.categories)
  }

  const updateParam = (name: string, value: string) => {
    setDirtyParams(prev => ({ ...prev, [name]: value }))
    // Validate inline
  }

  const save = async () => {
    const updates = Object.entries(dirtyParams).map(([name, value]) => ({
      parameter_name: name, parameter_value: value,
    }))
    await api.put(`${API_BASE_URL}/config`, { parameters: updates })
    setDirtyParams({})
    await fetchConfig()
  }

  const isDirty = Object.keys(dirtyParams).length > 0
  return { config, isLoading, isDirty, errors, updateParam, save, reset, fetchConfig }
}
```

**Route Addition:**
```tsx
// In App.tsx, add to protected routes:
<Route path="/config" element={<ProtectedRoute><Configuration /></ProtectedRoute>} />
```

**Nav Link Addition:**
The `Header` component at `frontend/src/components/shared/Header.tsx` needs a "Configuration" link added to the navigation.

### Category Mapping

Based on the seed files, the actual categories in `system_config` are:
- `risk_management` — Risk limits, position sizing, daily loss
- `risk` — ATR multipliers, trailing SL
- `confidence` — Confidence weights, thresholds
- `pattern_detection` — Pattern filtering, min candle sizes
- `timeframes` — Timeframe priorities, EMA configs
- `indicators` — EMA, RSI, MACD, ADX, VWAP parameters
- `stock_selection` — Watchlist scoring, market cap, liquidity
- `exit_management` — Exit priority, partial profits, dead trades
- `orb` — Opening Range Breakout parameters
- `order_flow` — OBI, volume delta, large order detection
- `fii_dii` — FII/DII bias adjustment
- `system` — Non-editable system params (environment)

The UI tabs should aggregate these into 6 user-friendly groups as specified in the UX design.

### Frontend Tech Stack (ALREADY INSTALLED)

- React 19.2.0 + React Router DOM 7.13.1
- TypeScript 5.9.3
- Vite (bundler)
- Tailwind CSS 4.2.1
- shadcn/ui components (Button, Card, Input, Label, Badge, Switch, Alert, Separator, Dialog, DropdownMenu)
- Axios for HTTP
- Lucide React for icons
- **NEED TO INSTALL**: Tabs, Select, Sonner (toast)

### Project Structure Notes

- Backend ORM model: `backend/models/system_config.py` (NEW)
- Backend API: `backend/api/routes/config.py` (MODIFY — replace stub)
- Frontend page: `frontend/src/pages/Configuration.tsx` (NEW)
- Frontend components: `frontend/src/components/config/` (NEW directory)
- Frontend hook: `frontend/src/hooks/useConfig.ts` (NEW)
- Frontend types: `frontend/src/lib/types.ts` (MODIFY — add config types)
- Frontend routing: `frontend/src/App.tsx` (MODIFY — add /config route)
- Frontend nav: `frontend/src/components/shared/Header.tsx` (MODIFY — add nav link)

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Epic 14, Story 14.3]
- [Source: _bmad-output/planning-artifacts/architecture.md — Configuration Management, System Config Table, API Patterns]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md — Screen 2: Configuration Panel, Parameter Grid, Tabs, Save Behavior]
- [Source: database/schemas/system_config.sql — Table schema with constraints]
- [Source: backend/api/routes/config.py — Current stub endpoint]
- [Source: backend/services/config_resolver.py — ConfigResolver for per-account params]
- [Source: backend/models/audit_log.py — Audit log model for change tracking]
- [Source: _bmad-output/implementation-artifacts/14-2-confidence-breakdown-visualization.md — Story 14.2 learnings]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None

### Completion Notes List

- Created SystemConfig ORM model with all columns matching system_config table
- Replaced config stub endpoint with full CRUD: GET (grouped by category), PUT (batch update with validation), POST reset (category defaults)
- Validation covers data_type (int/float/bool), min/max range, is_editable checks
- Audit logging for CONFIG_CHANGE and CONFIG_RESET events
- Installed shadcn/ui tabs, select, sonner components
- ConfigPanel uses 6 tab groups aggregating 12+ raw DB categories into user-friendly groups
- ParamEditor renders appropriate inputs by data_type with inline validation
- Search filters across all tabs by parameter name or description
- Fixed regression: updated old stub tests in test_fastapi_app.py and test_account_config.py to expect new response format
- Code Review Fix M1: Removed unused `from decimal import Decimal, InvalidOperation` import from config.py
- Code Review Fix L3: Corrected Task 1.2 description — models imported directly per project convention

### File List

- `backend/models/system_config.py` — NEW: SystemConfig ORM model
- `backend/api/routes/config.py` — MODIFIED: Full CRUD replacing stub
- `frontend/src/lib/types.ts` — MODIFIED: Added ConfigParameter, ConfigResponse, ConfigUpdatePayload
- `frontend/src/hooks/useConfig.ts` — NEW: Config fetch/update/reset hook with dirty tracking
- `frontend/src/components/config/ConfigPanel.tsx` — NEW: Tabbed config panel with search, save, reset
- `frontend/src/components/config/ParamEditor.tsx` — NEW: Per-parameter editor component
- `frontend/src/pages/Configuration.tsx` — NEW: Config page wrapper
- `frontend/src/App.tsx` — MODIFIED: Added /config route, Toaster component
- `frontend/src/components/shared/Header.tsx` — MODIFIED: Added Configuration nav link
- `frontend/src/components/ui/tabs.tsx` — NEW: shadcn/ui Tabs component
- `frontend/src/components/ui/select.tsx` — NEW: shadcn/ui Select component
- `frontend/src/components/ui/sonner.tsx` — NEW: shadcn/ui Sonner toast component
- `tests/test_config_api.py` — NEW: 9 backend config endpoint tests
- `tests/test_fastapi_app.py` — MODIFIED: Updated config stub test to match new response
- `tests/test_account_config.py` — MODIFIED: Updated shared config test to match new response
