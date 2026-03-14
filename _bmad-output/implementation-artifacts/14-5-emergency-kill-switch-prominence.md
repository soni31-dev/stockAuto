# Story 14.5: Emergency Kill Switch Prominence

Status: done

## Story

As a trader,
I want the kill switch always visible in the top-right header,
so that I can halt trading instantly in emergencies from any screen.

## Acceptance Criteria

1. **Given** I am on any Dashboard page, **When** I view the header, **Then** a red "KILL SWITCH" button (48px height, #FF1744 color) is always visible in the top-right area of the header.

2. **Given** I click the Kill Switch button, **When** the confirmation modal appears, **Then** it reads: "Emergency Stop Trading? Open positions will remain with stop-losses active." with Confirm and Cancel actions.

3. **Given** I confirm the kill switch activation, **When** the API call completes, **Then** it triggers the global kill switch via `POST /api/v1/trading/killall` and the button changes to "RESUME" (green) state.

4. **Given** the kill switch is active (trading stopped), **When** I view the header, **Then** the button shows as "RESUME" in green, and clicking it calls `POST /api/v1/trading/resumeall` with a confirmation modal: "Resume all trading?"

5. **Given** kill switch state changes, **When** I reload the page or navigate between pages, **Then** the kill switch state persists (read from system status API on page load).

6. **Given** the kill switch is active, **When** I view any page, **Then** a red banner appears below the header: "EMERGENCY STOP — ALL TRADING HALTED" to ensure the stopped state is unmistakable.

## Tasks / Subtasks

- [x] Task 1: Frontend — KillSwitchButton component (AC #1, #2, #3, #4)
  - [x] 1.1: Create `frontend/src/components/shared/KillSwitchButton.tsx` — prominent red button with 48px height, #FF1744 background
  - [x] 1.2: Button states: "KILL SWITCH" (red, destructive) when trading active, "RESUME" (green) when trading stopped
  - [x] 1.3: On click, open confirmation Dialog with appropriate message for current state
  - [x] 1.4: Call `POST /api/v1/trading/killall` on kill confirmation, `POST /api/v1/trading/resumeall` on resume confirmation
  - [x] 1.5: Show loading spinner during API call, disable button to prevent double-click

- [x] Task 2: Frontend — useKillSwitch hook (AC #3, #4, #5)
  - [x] 2.1: Create `frontend/src/hooks/useKillSwitch.ts` — manages kill switch state and API calls
  - [x] 2.2: Read initial state from system status API (`kill_switch_status.global_stop`)
  - [x] 2.3: Provide `activateKillSwitch()` and `resumeTrading()` async methods
  - [x] 2.4: Auto-refresh state every 5 seconds (piggyback on existing system status polling or poll independently)
  - [x] 2.5: Track loading and error states

- [x] Task 3: Frontend — TradingStoppedBanner component (AC #6)
  - [x] 3.1: Create `frontend/src/components/shared/TradingStoppedBanner.tsx` — red alert banner below header
  - [x] 3.2: Text: "EMERGENCY STOP — ALL TRADING HALTED"
  - [x] 3.3: Only visible when kill switch is active (global_stop = true)

- [x] Task 4: Frontend — Header integration (AC #1, #5, #6)
  - [x] 4.1: Add KillSwitchButton to Header.tsx in the far-right position (before Admin dropdown)
  - [x] 4.2: Add TradingStoppedBanner to Layout.tsx below Header (visible on all pages)
  - [x] 4.3: Ensure kill switch state is shared via useKillSwitch hook (avoid duplicate polling)

- [x] Task 5: Frontend — Build verification and regression
  - [x] 5.1: Frontend builds clean with `vite build`
  - [x] 5.2: All existing backend tests still pass (2761 passed, 0 failed, 2 skipped)
  - [x] 5.3: Verify kill switch state display works with existing SystemStatus page (fixed global_stop bug)

## Dev Notes

### Architecture Pattern

This story adds a **prominent interactive kill switch** to the global header. The backend kill switch is already fully implemented (Story 4.8) with comprehensive test coverage (36 tests). This story is **purely frontend** — adding the KillSwitchButton component, a useKillSwitch hook, and a TradingStoppedBanner.

### Existing Infrastructure (DO NOT RECREATE)

- **Kill switch backend** (`backend/core/kill_switch.py`): Fully implemented `KillSwitchManager` with thread-safe state management. Singleton via `get_kill_switch_manager()`.
- **Global endpoints** (`backend/api/routes/system.py`):
  - `POST /api/v1/system/kill-switch` — backward-compatible global stop
  - `POST /api/v1/trading/killall` — global stop all accounts
  - `POST /api/v1/trading/resumeall` — global resume all accounts
- **Per-account endpoints** (`backend/api/routes/accounts.py`):
  - `POST /api/v1/accounts/{id}/trading/kill`
  - `POST /api/v1/accounts/{id}/trading/resume`
- **System status** (`GET /api/v1/system/status`): Returns `kill_switch_status` field with `{ global_stop: bool, stopped_accounts: [...] }`
- **Kill switch response format** (from `system.py:_result_to_dict`):
  ```json
  {
    "account_id": "global",
    "action": "STOP",
    "scope": "global",
    "success": true,
    "message": "All trading stopped",
    "stopped_accounts": ["acc1", "acc2"]
  }
  ```
- **Existing SystemStatus page** (`frontend/src/pages/SystemStatus.tsx`): Already reads `kill_switch_status` and shows "STOPPED" or "Active" in a health card. Uses `ksStatus?.trading_enabled === false` — **BUT** the backend returns `global_stop`, not `trading_enabled`. Check and fix if needed.
- **useSystemStatus hook** (`frontend/src/hooks/useSystemStatus.ts`): Already polls every 5 seconds. Can be extended or its state reused.
- **Accounts page** (`frontend/src/pages/Accounts.tsx`): Already has "Stop All" / "Start All" buttons for account-level control (uses `toggleAllActive`).
- **Dialog component** (`frontend/src/components/ui/dialog.tsx`): Already installed via shadcn/ui.
- **Axios client** (`frontend/src/lib/api.ts`): Pre-configured with JWT interceptor.

### Kill Switch State Field

The backend `get_kill_switch_manager().get_status()` returns:
```python
{
    "global_stop": bool,     # True when all trading stopped
    "stopped_accounts": []   # List of individually stopped account IDs
}
```

The existing SystemStatus.tsx checks `ksStatus?.trading_enabled === false` which is WRONG — the field is `global_stop`, not `trading_enabled`. The useKillSwitch hook should read `kill_switch_status.global_stop`.

### API Endpoints to Call

**Activate kill switch (stop all):**
```
POST /api/v1/trading/killall
Authorization: Bearer <token>
Response: { account_id, action: "STOP", scope: "global", success: true, message, stopped_accounts }
```

**Resume trading:**
```
POST /api/v1/trading/resumeall
Authorization: Bearer <token>
Response: { account_id, action: "RESUME", scope: "global", success: true, message, stopped_accounts }
```

**Check current state:**
```
GET /api/v1/system/status
Response: { ..., kill_switch_status: { global_stop: bool, stopped_accounts: [] } }
```

### Component Design

**KillSwitchButton:**
```tsx
// When trading active (default state):
<Button
  variant="destructive"
  className="bg-[#FF1744] hover:bg-[#FF1744]/90 text-white font-bold h-12"
>
  KILL SWITCH
</Button>

// When trading stopped:
<Button
  className="bg-profit hover:bg-profit/90 text-white font-bold h-12"
>
  RESUME
</Button>
```

**Confirmation Dialog:**
- Kill action: "Emergency Stop Trading? Open positions will remain with stop-losses active."
- Resume action: "Resume all trading? The system will begin scanning for new trade entries."
- Use existing `Dialog` from `@/components/ui/dialog`

**TradingStoppedBanner:**
```tsx
// Only shown when globalStop = true
<div className="bg-[#FF1744] text-white text-center py-2 font-bold text-sm">
  EMERGENCY STOP — ALL TRADING HALTED
</div>
```

### Header Layout (current → target)

**Current Header layout:**
```
[Logo] [Dashboard] [Accounts] [Configuration] [Trade History] [System Status]  ...  [Admin ▾]
```

**Target Header layout:**
```
[Logo] [Dashboard] [Accounts] [Configuration] [Trade History] [System Status]  ...  [KILL SWITCH] [Admin ▾]
```

### State Persistence Across Reloads

Kill switch state is server-side (in-memory `KillSwitchManager`). On page load, the hook reads state from `GET /system/status` response's `kill_switch_status.global_stop` field. No localStorage needed — the source of truth is the server.

### shadcn/ui Components Needed

All required components already installed:
- **Button** — for kill switch button (variant="destructive" for red)
- **Dialog** (DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter) — for confirmation modal

### Project Structure Notes

- New components go in existing directories: `frontend/src/components/shared/`, `frontend/src/hooks/`
- Follow existing naming patterns: PascalCase components, camelCase hooks with `use` prefix
- CSS custom properties for colors: `text-profit` (green), `text-loss` (red) already defined in `index.css`
- The `#FF1744` color is specified by UX design — use it directly (not a CSS variable) for the kill switch button background

### Bug Fix Note

The existing SystemStatus page has a bug at line 42:
```typescript
const isKilled = ksStatus?.trading_enabled === false
```
This should be:
```typescript
const isKilled = ksStatus?.global_stop === true
```
Fix this as part of this story since it's directly related to kill switch state reading.

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 14.5, Story 4.8]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md — Kill Switch Prominence (lines 704-710), Navigation Architecture (lines 603-621), Custom Button Component (lines 581-596)]
- [Source: _bmad-output/planning-artifacts/architecture.md — Kill Switch API endpoints (lines 494-498), KillSwitch.tsx component reference (line 1918)]
- [Source: backend/core/kill_switch.py — KillSwitchManager implementation]
- [Source: backend/api/routes/system.py — Kill switch endpoints and _result_to_dict]
- [Source: backend/api/routes/accounts.py — Per-account kill/resume endpoints]
- [Source: frontend/src/components/ui/dialog.tsx — Dialog component for confirmation modal]
- [Source: _bmad-output/implementation-artifacts/14-4-trade-history-with-pagination-and-filters-system-status-monitoring.md — Previous story learnings]

## Dev Agent Record

### Agent Model Used

{{agent_model_name_version}}

### Debug Log References

### Completion Notes List

- KillSwitchButton renders as prominent red (#FF1744) 48px-height button in header, toggles to green RESUME when active
- Confirmation Dialog uses shadcn Dialog component with distinct messaging for kill vs resume actions
- useKillSwitch hook polls system status every 5s for kill switch state, provides activateKillSwitch/resumeTrading methods
- Hook is owned by Layout (not Header) to avoid duplicate polling and share state with TradingStoppedBanner
- TradingStoppedBanner conditionally renders red alert bar below header when globalStop=true
- Fixed bug in SystemStatus.tsx: was checking `trading_enabled` (nonexistent) instead of `global_stop`
- All backend endpoints already existed from Story 4.8 — this story was purely frontend

### File List

**New:**
- `frontend/src/components/shared/KillSwitchButton.tsx` — Kill switch button with Dialog confirmation
- `frontend/src/components/shared/TradingStoppedBanner.tsx` — Red alert banner for stopped state
- `frontend/src/hooks/useKillSwitch.ts` — Kill switch state management and API calls

**Modified:**
- `frontend/src/components/shared/Header.tsx` — Added KillSwitchButton, accepts kill switch props from Layout
- `frontend/src/components/shared/Layout.tsx` — Owns useKillSwitch hook, renders TradingStoppedBanner
- `frontend/src/pages/SystemStatus.tsx` — Fixed kill switch state check (trading_enabled → global_stop)
