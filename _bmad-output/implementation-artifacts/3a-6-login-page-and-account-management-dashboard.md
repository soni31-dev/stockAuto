# Story 3A.6: Login Page and Account Management Dashboard

Status: done

## Story

As a system operator,
I want a login page and account management UI,
so that I can securely access the system and connect/disconnect FYERS accounts.

## Acceptance Criteria

1. **Given** the React frontend is running, **When** I navigate to any route without a valid JWT token, **Then** I am redirected to `/login`.
2. **And** the login page displays username/password form (single admin user).
3. **And** successful login stores JWT in localStorage and redirects to Dashboard (`/`).
4. **And** failed login shows "Invalid credentials" error.
5. **And** after login, the header displays a user menu with "Account Management" and "Logout" options.
6. **When** I navigate to `/accounts` (Account Management section), **Then** I see a list of configured FYERS accounts with: account_name, auth_status (connected/disconnected/error), capital_amount, is_active toggle.
7. **And** I can add a new account (up to 5): enter account_name, FYERS app_id, API key, API secret, capital amount.
8. **And** I can connect/disconnect individual accounts (triggers auth flow per Story 3A.2).
9. **And** I can edit account details (capital amount, credentials).
10. **And** I can start/stop trading per account independently (is_active toggle).
11. **And** a "Start All" / "Stop All" button controls all accounts simultaneously.
12. **And** credentials are never displayed in plaintext after initial entry (masked with *****).

## Tasks / Subtasks

- [x] Task 1: Frontend project scaffolding (AC: #1)
  - [x] 1.1 Initialize Vite + React + TypeScript project in `frontend/`
  - [x] 1.2 Install and configure Tailwind CSS with trading terminal color palette
  - [x] 1.3 Install and initialize shadcn/ui (dark theme)
  - [x] 1.4 Create `frontend/src/lib/api.ts` — Axios client with base URL and JWT interceptor
  - [x] 1.5 Create `frontend/src/lib/types.ts` — TypeScript interfaces for Account, LoginResponse
  - [x] 1.6 Create `frontend/src/lib/constants.ts` — API_BASE_URL, color tokens
  - [x] 1.7 Verify `npm run dev` starts on port 3000 and CORS works with backend

- [x] Task 2: Authentication system (AC: #1, #2, #3, #4)
  - [x] 2.1 Create `frontend/src/hooks/useAuth.ts` — JWT token management (store/retrieve/clear from localStorage, expiry check)
  - [x] 2.2 Create `frontend/src/contexts/AuthContext.tsx` — auth state provider (isAuthenticated, login, logout)
  - [x] 2.3 Create `frontend/src/components/ProtectedRoute.tsx` — redirect to /login if no valid token
  - [x] 2.4 Create `frontend/src/pages/Login.tsx` — centered card with username/password form, error display, submit handler calling POST /api/v1/auth/token
  - [x] 2.5 Create `frontend/src/App.tsx` — React Router with ProtectedRoute wrapper, /login and / routes
  - [x] 2.6 Verify: unauthenticated access redirects to /login, successful login redirects to /, invalid creds show error

- [x] Task 3: App layout and navigation (AC: #5)
  - [x] 3.1 Create `frontend/src/components/shared/Header.tsx` — app logo, navigation links, user menu dropdown (Account Management, Logout)
  - [x] 3.2 Create `frontend/src/components/shared/Layout.tsx` — header + main content area wrapper
  - [x] 3.3 Wire Layout into App.tsx for all authenticated routes
  - [x] 3.4 Verify: header shows on all pages after login, Logout clears token and redirects to /login

- [x] Task 4: Account Management page (AC: #6, #7, #8, #9, #10, #11, #12)
  - [x] 4.1 Create `frontend/src/hooks/useAccounts.ts` — CRUD operations (list, create, update, delete) calling /api/v1/accounts endpoints
  - [x] 4.2 Create `frontend/src/pages/Accounts.tsx` — main accounts page with account cards list
  - [x] 4.3 Create `frontend/src/components/accounts/AccountCard.tsx` — per-account card: name, auth_status badge, capital, is_active toggle, edit/connect/disconnect buttons
  - [x] 4.4 Create `frontend/src/components/accounts/AddAccountDialog.tsx` — modal form: account_name, fyers_app_id, api_key, api_secret, capital_amount
  - [x] 4.5 Create `frontend/src/components/accounts/EditAccountDialog.tsx` — edit form with masked credentials, capital_amount editable
  - [x] 4.6 Implement connect/disconnect buttons calling POST /api/v1/accounts/{id}/auth/connect and /disconnect
  - [x] 4.7 Implement is_active toggle calling PATCH /api/v1/accounts/{id} with {is_active: bool}
  - [x] 4.8 Implement "Start All" / "Stop All" buttons toggling is_active for all accounts
  - [x] 4.9 Verify: credentials masked after entry, max 5 accounts enforced, status badges color-coded

- [x] Task 5: Testing (AC: all)
  - [x] 5.1 Verify all existing backend tests still pass (932+ passed)
  - [x] 5.2 Manual E2E verification: login flow, account CRUD, connect/disconnect, start/stop
  - [x] 5.3 Verify CORS: frontend on :3000 successfully calls backend on :8000

## Dev Notes

### CRITICAL: First Frontend Story — Full Scaffolding Required

NO frontend code exists in this project. You must scaffold the entire frontend from scratch. The backend is fully functional with 8 route modules and 932+ passing tests.

### Technology Stack (MUST USE)

| Technology | Version | Purpose |
|-----------|---------|---------|
| React | 18+ | UI framework |
| Vite | 5+ | Build tool and dev server |
| TypeScript | 5+ | Type safety |
| Tailwind CSS | 3+ | Utility-first styling |
| shadcn/ui | latest | Component library (Radix UI + Tailwind) |
| Axios | 1+ | HTTP client |
| React Router | 6+ | Client-side routing |

**DO NOT USE**: Redux, Next.js, Vue, Angular, styled-components, Material UI, Ant Design.

### Frontend Directory Structure (MUST FOLLOW)

```
frontend/
├── package.json
├── vite.config.ts
├── tsconfig.json
├── tailwind.config.js
├── postcss.config.js
├── index.html
└── src/
    ├── App.tsx
    ├── main.tsx
    ├── index.css              # Tailwind imports + CSS variables
    ├── components/
    │   ├── shared/
    │   │   ├── Header.tsx
    │   │   ├── Layout.tsx
    │   │   └── StatusBadge.tsx  # Color-coded status indicators
    │   ├── accounts/
    │   │   ├── AccountCard.tsx
    │   │   ├── AddAccountDialog.tsx
    │   │   └── EditAccountDialog.tsx
    │   └── ProtectedRoute.tsx
    ├── pages/
    │   ├── Login.tsx
    │   ├── Dashboard.tsx       # Placeholder for Epic 14
    │   └── Accounts.tsx
    ├── contexts/
    │   └── AuthContext.tsx
    ├── hooks/
    │   ├── useAuth.ts
    │   └── useAccounts.ts
    └── lib/
        ├── api.ts             # Axios instance with JWT interceptor
        ├── types.ts           # TypeScript interfaces
        ├── utils.ts           # Helper functions
        └── constants.ts       # API_BASE_URL, app constants
```

### Tailwind CSS Configuration (Trading Terminal Dark Theme)

```javascript
// tailwind.config.js
module.exports = {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        background: "#0D1117",
        foreground: "#E6EDF3",
        card: "#1E222D",
        border: "#30363D",
        profit: "#00C853",
        loss: "#FF1744",
        warning: "#FFD600",
        primary: "#2563EB",
        "muted-foreground": "#8B949E",
      },
      fontFamily: {
        mono: ["JetBrains Mono", "monospace"],
      },
    },
  },
}
```

### Backend API Endpoints (Already Exist — Consume These)

**Authentication:**
- `POST /api/v1/auth/token` — `{"username": str, "password": str}` → `{"access_token": str, "token_type": "bearer", "expires_in": int}`
- All other endpoints require `Authorization: Bearer <token>` header

**Account CRUD:**
- `GET /api/v1/accounts` — list all accounts (with masked credentials)
- `POST /api/v1/accounts` — create account: `{"account_name", "fyers_app_id", "api_key", "api_secret", "capital_amount", "broker": "fyers"}`
- `GET /api/v1/accounts/{id}` — get single account
- `PATCH /api/v1/accounts/{id}` — update fields (partial update, `exclude_unset=True`)
- `DELETE /api/v1/accounts/{id}` — soft-delete (sets `is_active=FALSE`)

**Account Auth:**
- `POST /api/v1/accounts/{id}/auth/connect` — trigger FYERS auth flow
- `POST /api/v1/accounts/{id}/auth/disconnect` — disconnect account

**Account Config (Story 3A.5):**
- `GET /api/v1/accounts/{id}/config` — get effective config
- `PATCH /api/v1/accounts/{id}/config` — update per-account config override

**Response Format:**
- Success: Direct data (no wrapper object)
- Error: `{"detail": "message"}` with appropriate HTTP status
- Account responses always return credentials masked (`*****`)

### Account Response Shape (TypeScript Interface)

```typescript
interface Account {
  id: string;
  account_name: string;
  broker: string;
  fyers_app_id: string;
  api_key: string;        // Always masked from API: "*****"
  api_secret: string;     // Always masked from API: "*****"
  capital_amount: string;  // Decimal as string
  is_active: boolean;
  auth_status: string;     // "connected" | "disconnected" | "error"
  has_refresh_token: boolean;
  created_at: string;      // ISO 8601
  updated_at: string;      // ISO 8601
}

interface AccountListResponse {
  accounts: Account[];
  count: number;
}

interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}
```

### JWT Token Handling

- Store in `localStorage` as `"access_token"`
- Add to all API requests via Axios interceptor: `Authorization: Bearer ${token}`
- On 401 response: clear token, redirect to `/login`
- Token has 24-hour expiry (86400 seconds)
- WebSocket auth (future): query param `?token=<jwt>`

### CORS Configuration (Already Set Up)

Backend `main.py` already configures CORS for `http://localhost:3000`. Frontend dev server MUST run on port 3000.

### shadcn/ui Components to Use

Use these shadcn/ui components (install via `npx shadcn-ui@latest add <component>`):
- **Card** — login form container, account cards
- **Button** — all actions
- **Input** — form fields
- **Label** — form labels
- **Dialog** — add/edit account modals
- **Badge** — auth_status indicators (connected=green, disconnected=gray, error=red)
- **Switch** — is_active toggle (or use a toggle button)
- **Alert** — error messages, login failure
- **Separator** — visual dividers
- **DropdownMenu** — user menu in header

DO NOT install unused components. Add only what's needed for this story.

### Status Badge Color Mapping

| Status | Color | CSS Class |
|--------|-------|-----------|
| connected | Green (#00C853) | `bg-profit/20 text-profit` |
| disconnected | Gray (#8B949E) | `bg-muted-foreground/20 text-muted-foreground` |
| error | Red (#FF1744) | `bg-loss/20 text-loss` |
| warning | Yellow (#FFD600) | `bg-warning/20 text-warning` |

### Login Page Design

- Full-page dark background (#0D1117)
- Centered card (#1E222D) with max-width 400px
- App title "stock_Automation" at top
- Username input, Password input, Login button (blue primary)
- Error message in red below form on failure
- Auto-redirect to `/` if valid token exists in localStorage

### Account Card Design

Each account shown as a Card with:
- **Header**: account_name (bold), auth_status Badge
- **Body**: capital_amount (formatted ₹X,XX,XXX.XX), broker type
- **Footer**: is_active Switch, Edit button, Connect/Disconnect button
- Connected accounts: green left border
- Disconnected accounts: gray left border
- Error accounts: red left border

### Dashboard Page

Create a minimal placeholder Dashboard page at `/` that shows:
- "Dashboard" heading
- "Coming in Epic 14" subtext
- Link to Account Management

This is intentionally minimal — the full dashboard is built in Epic 14.

### Existing Backend Code — DO NOT Modify

| File | Reason |
|------|--------|
| `backend/main.py` | CORS already configured, routes registered |
| `backend/api/routes/auth.py` | Login endpoint working |
| `backend/api/routes/accounts.py` | Account CRUD working |
| `backend/api/routes/account_auth.py` | Connect/disconnect working |
| `backend/api/routes/account_config.py` | Per-account config working |
| `backend/api/auth.py` | JWT create/verify working |
| All `tests/` files | 932+ tests must continue passing |

### Vite Configuration

```typescript
// vite.config.ts
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://localhost:8000',
        ws: true,
      },
    },
  },
})
```

With this proxy config, the Axios base URL can be just `""` (empty string) in development — requests to `/api/v1/*` are proxied to the backend automatically.

### Previous Story Intelligence (3A.5)

Key learnings from Story 3A.5:
- **ORM pattern**: SQLAlchemy 2.0 `Mapped`/`mapped_column` with `UUID(as_uuid=False)` for string UUIDs
- **API patterns**: FastAPI routers with `Depends(get_current_user)` for auth, `Depends(get_db)` for DB sessions
- **Pydantic v2**: Use `model_config = {"from_attributes": True}` for ORM compatibility
- **Test patterns**: `TestClient`, `app.dependency_overrides`, JWT auth headers via `create_access_token({"sub": "admin"})`
- **Code review findings**: Use parameterized queries (not f-strings), `ON CONFLICT DO NOTHING` for idempotent seeds, avoid redundant mock decorators
- **Test count**: 932 passed, 2 skipped after 3A.5 completion

### Number Formatting

Use Indian number format for currency: `₹1,23,456.78` (not `₹123,456.78`).

Utility function:
```typescript
function formatINR(amount: number | string): string {
  const num = typeof amount === 'string' ? parseFloat(amount) : amount;
  return '₹' + num.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
```

### Project Structure Notes

- All frontend code goes in `frontend/` directory (new, doesn't exist yet)
- Backend is in `backend/` — completely separate, no modifications needed
- Frontend connects to backend via HTTP API calls (CORS or Vite proxy)
- No server-side rendering — pure SPA (Single Page Application)

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-3A Story 3A.6]
- [Source: _bmad-output/planning-artifacts/architecture.md#Frontend Project Structure]
- [Source: _bmad-output/planning-artifacts/architecture.md#Technical Stack]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md#Login Screen]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md#Accounts Screen]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md#Color Palette]
- [Source: backend/api/routes/auth.py — JWT login endpoint]
- [Source: backend/api/routes/accounts.py — Account CRUD endpoints]
- [Source: backend/main.py — CORS config for localhost:3000]
- [Source: _bmad-output/implementation-artifacts/3a-5-per-account-configuration-system.md — previous story]

## Change Log

| Date | Author | Change |
|------|--------|--------|
| 2026-03-10 | Dev Agent | Implemented all 5 tasks: Frontend scaffolding (Vite + React 19 + TypeScript + Tailwind CSS v4 + shadcn/ui), authentication system (JWT login, ProtectedRoute, AuthContext), app layout (Header with nav + user dropdown, Layout wrapper), Account Management page (CRUD, AccountCard, AddAccountDialog, EditAccountDialog, connect/disconnect, is_active toggle, Start/Stop All), full test verification. 932 backend tests pass, 0 regressions. |
| 2026-03-10 | Code Review | Fixed 1H+5M+1L issues: Used TOKEN_KEY constant in api.ts interceptors (H1), fixed index.html title and removed dead favicon link (M1), added NaN guard to formatINR (M2), fixed fragile capital comparison in EditAccountDialog to use numeric comparison (M3), reset AddAccountDialog form on close without submit (M4), added error handling with user feedback to AccountCard toggle/connect handlers (M5), replaced unsafe type casting with axios.isAxiosError in dialog error handlers (L1). 932 backend tests pass. |

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- shadcn/ui v4 requires `@base-ui/react` instead of Radix — no `asChild` prop, use `render` prop for custom element rendering on DropdownMenuTrigger
- Tailwind CSS v4 uses CSS-based configuration (`@theme` in index.css) instead of `tailwind.config.js`
- ESLint `react-refresh/only-export-components` false positives on shadcn/ui files and context files — suppressed via eslint.config.js override

### Completion Notes List

- Scaffolded complete React frontend in `frontend/` using Vite 7 + React 19 + TypeScript 5.9
- Configured Tailwind CSS v4 with trading terminal dark theme colors (#0D1117 background, #00C853 profit, #FF1744 loss, #FFD600 warning, #2563EB primary)
- Initialized shadcn/ui with 10 components: Button, Card, Input, Label, Dialog, Badge, Switch, Alert, Separator, DropdownMenu
- Created JWT authentication system: useAuth hook (localStorage), AuthContext (login/logout), ProtectedRoute (redirect to /login)
- Created Login page with centered card, username/password form, error handling, auto-redirect if already authenticated
- Created Header with app navigation (Dashboard, Accounts) and user dropdown menu (Account Management, Logout)
- Created Layout component wrapping Header + content area via React Router Outlet
- Created useAccounts hook with full CRUD + connect/disconnect + toggle active + toggle all
- Created AccountCard component with status badge (color-coded), capital display (₹ Indian format), is_active Switch, Edit/Connect/Disconnect buttons, left border color based on auth_status
- Created AddAccountDialog with form validation, error display, auto-reset on success
- Created EditAccountDialog with masked credential placeholders, capital amount editing
- Created Accounts page with account grid, Start All/Stop All buttons, max 5 enforcement, empty state
- Created StatusBadge component with color mapping (connected=green, disconnected=gray, error=red)
- Created Dashboard placeholder page with link to Account Management
- Vite proxy configured for /api and /ws — frontend on :3000 proxies to backend on :8000
- Backend tests verified: 932 passed, 2 skipped, 0 failures
- ESLint passes clean after configuring suppression for shadcn/ui and context files

### File List

- `frontend/package.json` (NEW) — Project dependencies and scripts
- `frontend/vite.config.ts` (NEW) — Vite config with proxy, path aliases, Tailwind plugin
- `frontend/tsconfig.json` (MODIFIED) — Added path alias for @/
- `frontend/tsconfig.app.json` (MODIFIED) — Added baseUrl and path alias
- `frontend/eslint.config.js` (MODIFIED) — Suppressed react-refresh rule for UI/context files
- `frontend/src/index.css` (MODIFIED) — Trading terminal dark theme, shadcn/ui integration
- `frontend/src/main.tsx` (EXISTING) — Entry point (unmodified)
- `frontend/src/App.tsx` (MODIFIED) — React Router with auth-protected routes
- `frontend/src/lib/api.ts` (NEW) — Axios client with JWT interceptor
- `frontend/src/lib/types.ts` (NEW) — TypeScript interfaces (Account, LoginResponse, payloads)
- `frontend/src/lib/constants.ts` (NEW) — API_BASE_URL, TOKEN_KEY, APP_NAME, MAX_ACCOUNTS
- `frontend/src/lib/utils.ts` (MODIFIED) — Added formatINR utility
- `frontend/src/hooks/useAuth.ts` (NEW) — JWT token management hook
- `frontend/src/hooks/useAccounts.ts` (NEW) — Account CRUD operations hook
- `frontend/src/contexts/AuthContext.tsx` (NEW) — Auth state provider
- `frontend/src/components/ProtectedRoute.tsx` (NEW) — Auth guard redirect
- `frontend/src/components/shared/Header.tsx` (NEW) — App header with nav and user menu
- `frontend/src/components/shared/Layout.tsx` (NEW) — Page layout wrapper
- `frontend/src/components/shared/StatusBadge.tsx` (NEW) — Color-coded status indicator
- `frontend/src/components/accounts/AccountCard.tsx` (NEW) — Per-account card component
- `frontend/src/components/accounts/AddAccountDialog.tsx` (NEW) — Add account modal form
- `frontend/src/components/accounts/EditAccountDialog.tsx` (NEW) — Edit account modal form
- `frontend/src/pages/Login.tsx` (NEW) — Login page
- `frontend/src/pages/Dashboard.tsx` (NEW) — Dashboard placeholder
- `frontend/src/pages/Accounts.tsx` (NEW) — Account management page
- `frontend/src/components/ui/*.tsx` (NEW) — shadcn/ui components (10 files)
