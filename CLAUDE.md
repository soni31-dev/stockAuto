# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Algorithmic trading system for Indian stock markets (NSE/BSE). FastAPI backend with React/TypeScript frontend, PostgreSQL database, and multi-broker support (FYERS primary, Zerodha failover).

## Commands

### Backend
```bash
# Run dev server (from repo root)
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

# Run as module (alternative)
python -m uvicorn backend.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm run dev       # Dev server on port 3000 (proxies /api and /ws to :8000)
npm run build     # TypeScript check + Vite build
npm run lint      # ESLint
```

### Tests
```bash
pytest tests/ -v                        # All tests
pytest tests/test_database.py -v        # Single file
pytest -m "not broker_api"              # Skip live broker API tests
pytest --cov=src --cov-report=html      # With coverage
```

Test markers: `unit`, `integration`, `e2e`, `slow`, `database`, `redis`, `broker_api`

### Python Linting (tools in requirements.txt)
```bash
black backend/        # Format
flake8 backend/       # Lint
mypy backend/         # Type check
isort backend/        # Sort imports
```

## Architecture

### Backend (`backend/`)
- **Entry point:** `backend/main.py` — FastAPI app with lifespan manager that auto-authenticates all active broker accounts on startup
- **API routes:** `backend/api/routes/` — All mounted under `/api/v1` prefix. Health check at `/health` (root level)
- **Core trading:** `backend/core/` — Pattern detection (38+ patterns), confidence scoring (6 dimensions), risk management, ORB breakout detection, market regime analysis, FII/DII bias, exit strategies
- **Services:** `backend/services/` — Broker clients (`fyers_client.py`, `zerodha_client.py`), auto-login (`fyers_auto_login.py`), WebSocket managers, notification service
- **Models:** `backend/models/` — SQLAlchemy 2.0 async ORM models
- **Schemas:** `backend/schemas/` — Pydantic v2 request/response schemas
- **Database:** `backend/database.py` — Async session factory using asyncpg

### Frontend (`frontend/`)
- **Stack:** React 19 + TypeScript + Vite + Tailwind CSS v4 + shadcn/ui
- **Path alias:** `@/` maps to `frontend/src/`
- **Auth:** JWT stored in localStorage, `AuthContext` provider, `ProtectedRoute` wrapper
- **API client:** Axios with proxy — Vite dev server proxies `/api` to backend at `:8000`
- **WebSocket:** `/ws` endpoint for real-time dashboard updates (also proxied)

### Database
- PostgreSQL 15+ with asyncpg driver
- Schemas in `database/schemas/` (16 SQL files)
- Migrations via Alembic in `database/migrations/`
- Credentials encrypted with Fernet (`backend/utils/encryption.py`)

### Deployment
- GitHub Actions: push to `main` triggers SSH deploy via `deployment/auto-deploy.sh`
- Production: systemd service + Nginx reverse proxy + Certbot SSL
- Server setup scripts in `deployment/` and `scripts/`

## Key Patterns

- **Async everywhere:** Backend uses async/await throughout — database sessions, broker API calls, route handlers. Use `async def` for new endpoints.
- **Multi-account:** System manages multiple broker accounts. Account ID flows through most API operations.
- **Broker abstraction:** `services/broker_manager.py` abstracts over FYERS and Zerodha clients. FYERS uses TOTP-based auto-login or OAuth2 flow.
- **Configuration:** Environment config in `config/.env` (template at `config/.env.template`). System config also stored in database via `/api/v1/config` endpoints.
- **Rate limiting:** Custom middleware at 100 req/min per IP. CORS restricted to `localhost:3000`.

## Config

- Environment: `config/.env` (not committed). Template: `config/.env.template`
- Frontend dev port: 3000 (configured in `frontend/vite.config.ts`)
- Backend port: 8000
- Database: localhost:5432, database `stock_automation`
