---
stepsCompleted: [1, 2, 3, 4, 5, 6, 7, 8]
workflowType: 'architecture'
lastStep: 8
status: 'complete'
completedAt: '2026-03-06'
inputDocuments:
  - _bmad-output/planning-artifacts/prd.md
  - _bmad-output/planning-artifacts/product-brief-stock_Automation-2026-03-05.md
  - docs/Algo_Trading_Final_Product_Plan.md
  - docs/Algo_Trading_System_Complete_Specification.md
  - docs/Algo_Trading_System_Detailed_Specification.md
  - docs/Algo_Trading_System_Full_Discussion_Document.md
workflowType: 'architecture'
project_name: 'stock_Automation'
user_name: 'Amit'
date: '2026-03-06'
---

# Architecture Decision Document - stock_Automation

**Author:** Amit
**Date:** 2026-03-06
**Document Type:** Technical Architecture & Solution Design

---

_This document builds collaboratively through step-by-step discovery. Sections are appended as we work through each architectural decision together._

---

## Project Context Analysis

### Requirements Overview

**Functional Requirements:**

The system encompasses **100+ functional requirements** across 14 phases, implementing a comprehensive algorithmic trading platform:

- **Pattern Detection (38+ patterns)**: Candlestick patterns (single/dual/triple), chart patterns (reversal/continuation/breakout), special setups, and ORB strategy
- **Multi-Timeframe Engine**: Concurrent processing of 5-minute, 15-minute, and 1-hour data with priority hierarchy (1H > 15M > 5M)
- **6-Dimension Confidence Scoring**: Order Flow (30%), EMA alignment (20%), RSI momentum (15%), MACD trend (15%), S/R+VWAP confluence (10%), FII/DII institutional bias (10%)
- **Risk Management**: Position sizing (1% risk per trade), daily loss limits (3%), per-stock allocation (20%), trailing SL (80% profit lock), max 3 concurrent positions
- **Order Flow Analysis**: Real-time Order Book Imbalance (OBI) calculation from 5-level market depth, Volume Delta tracking, large order detection
- **Market Regime Detection**: ADX-based trending/ranging/volatile classification with adaptive system behavior
- **Dynamic Exit System**: 6-priority framework (SL > ATR Target > S/R Zone > Momentum Death > Dead Trade > Max Time)
- **Stock Selection**: Daily watchlist generation based on relative strength vs Nifty, liquidity filter (₹50 Cr), ATR%, market cap classification
- **Event Calendar**: Risk adjustment on high-impact days (RBI Policy, F&O Expiry, Union Budget, US Fed decisions)
- **FII/DII Integration**: Daily institutional flow scraping from NSE, 5-day bias classification, confidence adjustments
- **Dashboard UI**: Real-time position monitoring, configuration panel (150+ parameters), trade history, system status, kill switch, backtesting UI
- **Frozen Backtesting**: Historical validation engine with zero lookahead bias, production logic reuse
- **SEBI Compliance**: Audit trail (5-year retention), order rate limiting (<10 OPS), static IP enforcement, security hardening

**Non-Functional Requirements:**

**Performance Requirements:**
- Order execution latency: <500ms (signal → broker order placement)
- Pattern detection: <2s per symbol per candle close
- Confidence scoring: <1s for all 6 dimensions
- WebSocket throughput: 20 symbols @ 1 tick/sec + 100 depth updates/sec without lag
- Database queries: <100ms for positions, <2s for audit trails
- System startup: <2 minutes at 9:10 AM pre-market

**Security Requirements:**
- Fernet encryption for all credentials at rest
- HTTPS (TLS 1.2+) for all API communication
- SSH key-only authentication, UFW firewall
- JWT session auth for dashboard (24-hour expiry)
- Quarterly API key rotation policy
- No credential logging (masked in all logs)

**Reliability Requirements:**
- 99.5% uptime during market hours (9:15 AM - 3:30 PM IST)
- WebSocket auto-reconnect: <30s with exponential backoff
- API retry logic: 3 attempts @ 2s intervals
- State recovery on crash: reload positions from broker, reconcile discrepancies
- Telegram alerts within 10s of critical failure
- Daily PostgreSQL backups with tested restore procedures

**Scalability Requirements:**
- Current capacity: 20 active symbols
- Performance target: <5s per candle close to process all symbols
- Expansion capability: 50 symbols with optimization
- Data retention: 5-year audit logs (2yr hot + 3yr cold archive), 1-year historical candles
- Resource limits: Alert if CPU >80% or memory >1.5GB sustained

**Scale & Complexity:**

- **Primary domain**: Financial Technology (FinTech) - Algorithmic Trading System
- **Complexity level**: HIGH (Enterprise-grade real-time system with personal deployment)
- **Deployment architecture**: Monolithic single-server (Ubuntu 22.04 LTS, Indian VPS with static IP)
- **User base**: Single-user personal system (Amit only - no multi-tenancy)
- **Estimated architectural components**: 15-20 major components
  - WebSocket clients (3): Market data, Market depth, Order updates
  - Pattern detection engine
  - Confidence scoring engine (6 dimensions)
  - Order flow analyzer (OBI + Volume Delta)
  - Market regime detector
  - Risk manager
  - Order execution engine
  - Position tracker
  - Dynamic exit system
  - Stock selector
  - FII/DII scraper & analyzer
  - Event calendar manager
  - Dashboard backend (FastAPI)
  - Dashboard frontend (React + shadcn/ui)
  - Backtesting engine
  - Audit logger
  - Configuration manager
  - Alert system (Telegram + Discord)

### Technical Constraints & Dependencies

**Broker API Constraints:**
- **Primary**: FYERS API v3 (free, TBT feed for order flow, 50-level DOM, refresh token for auto-auth)
- **Failover**: Removed — FYERS is sole broker for all accounts (up to 5)
- **Rate Limits**: 100,000 requests/day (FYERS), SEBI <10 OPS hard limit
- **WebSocket Subscriptions**: Max 5,000 symbols (FYERS), currently using 20
- **Market Hours**: 9:15 AM - 3:30 PM IST (6.25 hours), no overnight positions

**SEBI Regulatory Constraints:**
- Order-per-second (OPS) limit: <10 OPS to avoid exchange penalties
- Static IP requirement: Broker API whitelisting and compliance tracking
- Audit trail requirement: Complete logging with 5-year retention
- Personal use only: Single user (Amit), no commercial activity, no client management

**Technology Stack Constraints:**
- **Backend**: Python 3.11+, FastAPI, fyers_apiv3, TA-Lib, pandas, APScheduler
- **Database**: PostgreSQL 15+ (ACID transactions required for financial data)
- **Frontend**: React 18+, shadcn/ui (Tailwind CSS), WebSocket client
- **Infrastructure**: Ubuntu 22.04 LTS, Nginx reverse proxy, systemd + Supervisor for process management
- **Hosting**: Indian cloud provider with static IP (AWS Mumbai, DigitalOcean, Linode, or equivalent)

**Deployment Constraints:**
- **Monolithic architecture**: All components on single VPS (no microservices, no Kubernetes)
- **Single-server deployment**: Database, backend, frontend on one instance for simplicity
- **Static IP**: Required for FYERS API whitelisting and SEBI compliance
- **Market hours uptime**: Critical 9:15 AM - 3:30 PM IST, flexible outside trading

**Data Constraints:**
- **FII/DII data**: NSE website scraping daily at 7 PM IST (not available via broker API)
- **Market cap data**: NSE Bhavcopy CSV download (weekly refresh)
- **TBT feed limitation**: FYERS provides tick-by-tick only for NFO (F&O) instruments; equity cash uses 5-level depth for OBI
- **Historical data**: FYERS provides free OHLCV candles, but 1-year retention in local PostgreSQL for performance

**Configuration Constraints:**
- **Zero hardcoded values**: All 150+ parameters must be stored in PostgreSQL `system_config` table
- **Runtime modification**: Dashboard must allow editing all parameters with validation (min/max ranges)
- **Parameter categories**: Risk (17), Confidence (20), Pattern (15), Regime (10), Stock Selection (12), Timeframe/EMA (18), Exits (10), ORB (8), Partial Profit (5), FII/DII (8), Order Flow (10), WebSocket (7), Logging (5), Paper Trading (5)

### Cross-Cutting Concerns Identified

**1. Real-Time Data Processing Pipeline:**
- WebSocket ingestion (3 concurrent connections) → buffering → candle formation → pattern detection → confidence scoring → order execution
- Requires non-blocking I/O, async processing, and event-driven architecture
- Sub-second decision-making while processing 20 symbols × 3 timeframes concurrently

**2. State Management Across Market Sessions:**
- **Pre-market (8:00-9:15 AM)**: Load configuration, generate watchlist, fetch FII/DII bias, validate positions with broker
- **Live trading (9:15 AM-3:30 PM)**: Active position tracking, trailing SL updates, partial profit management, regime transitions
- **Post-market (3:30-5:00 PM)**: Generate daily reports, calculate statistics, backup database, alert summary
- **Crash recovery**: Reload positions from broker API, reconcile local state, restore WebSocket connections

**3. Error Recovery & Resilience:**
- **WebSocket failures**: Auto-reconnect with exponential backoff (<30s), pause new trades if disconnected >10s, alert on prolonged outage
- **API failures**: Retry logic (3 attempts @ 2s intervals per account), graceful degradation if order flow unavailable
- **Database failures**: Connection pooling, reconnect attempts (3 max), halt trading if all fail, alert immediately
- **Crash recovery**: systemd watchdog auto-restart, state recovery from database, position reconciliation with broker
- **Network failures**: Detect via health checks, pause trading, alert user, resume when connectivity restored

**4. Audit & Compliance Logging:**
- **Decision trail**: Every trade/skip with full reasoning (pattern detected, confidence breakdown by 6 dimensions, regime classification, FII/DII bias)
- **Immutability**: Logs cannot be modified or deleted (append-only)
- **Retention**: 5-year storage (2yr hot PostgreSQL + 3yr cold S3 archive)
- **Compliance reports**: Daily OPS count, order audit trail, position reconciliation, exception incidents

**5. Configuration Management:**
- **Storage**: PostgreSQL `system_config` table (parameter_name, parameter_value, data_type, category, min/max/default, description)
- **Loading**: All parameters loaded at startup into memory cache for performance
- **Modification**: Dashboard UI with validation (type checking, range validation), hot-reload capability, audit log of all changes
- **Versioning**: Track parameter changes with timestamp and user (always Amit)

**6. Multi-Timeframe Coordination:**
- **Independent scanning loops**: Each timeframe (5m, 15m, 1H) has its own thread/task scanning for patterns on candle close
- **Priority hierarchy**: 1H > 15M > 5M (if multiple signals at same moment, highest timeframe wins)
- **Conflict prevention**: If higher-timeframe trade is active, lower-timeframe signals are logged but not executed (tagged 'SKIPPED - Higher TF active')
- **Shared execution engine**: All timeframes use same order placement, risk management, and position tracking

**7. Performance Optimization:**
- **Sub-second decision-making**: Pattern detection (2s) + confidence scoring (1s) + order placement (500ms) = <4s total
- **Concurrent processing**: Multi-threading for independent symbol analysis, async I/O for WebSocket and API calls
- **Caching**: EMA values, ADX, RSI, MACD cached per candle close to avoid recalculation, VWAP calculated incrementally
- **Database optimization**: Indexed tables (symbol, timestamp), connection pooling, prepared statements

**8. Data Persistence:**
- **PostgreSQL 15+**: ACID transactions for financial data integrity
- **20+ tables**: trades, orders, positions, confidence_scores, pattern_detections, candles (3 tables for 5m/15m/1h), market_regime_log, fii_dii_data, system_config, event_calendar, daily_watchlist, audit_log, compliance_incidents, order_flow_log, backtest_jobs
- **Partitioning**: Trade history partitioned by year for performance
- **Backup strategy**: Daily pg_dump backups, S3/equivalent cold archive (90-day retention)

---

## Project Initialization Approach

### Primary Technology Domain

**Financial Technology (FinTech) - Custom Algorithmic Trading System**

This is a specialized real-time financial application requiring greenfield implementation with domain-specific architecture.

### Starter Template Decision: Custom Greenfield Implementation

**Rationale for NOT Using Standard Web App Starters:**

Standard starter templates (Next.js, T3, Vite+React, etc.) are designed for typical web applications and are **not applicable** to this project due to:

1. **Domain-Specific Requirements:**
   - Real-time financial data processing with WebSocket streams (3 concurrent connections)
   - Broker API integration (FYERS + Zerodha) with Python SDK requirements
   - Technical analysis libraries (TA-Lib) requiring C extensions and Python runtime
   - SEBI compliance requirements (OPS rate limiting, static IP, 5-year audit trails)

2. **Specialized Architecture:**
   - Multi-threaded/async pattern detection across 3 timeframes (5m, 15m, 1H)
   - Event-driven market hours state machine (pre-market → trading → post-market)
   - Custom scheduling for time-based operations (9:15 AM start, 3:20 PM auto-squareoff)
   - Zero-tolerance financial precision requirements (no rounding errors in OBI calculations)

3. **Technology Stack Constraints:**
   - **Python backend required** (not Node.js/TypeScript ecosystem)
   - Specific broker SDKs (fyers_apiv3, kiteconnect) only available in Python
   - TA-Lib C library dependency with Python bindings
   - PostgreSQL required for ACID transactions (not generic ORM-agnostic)

4. **Deployment Model:**
   - Monolithic single-server deployment (not serverless, not containerized initially)
   - systemd service management for market hours operation
   - Static IP requirement for broker API whitelisting
   - Market hours operation model (6.25 hours/day, not 24/7 web app)

### Technology Stack (Pre-Selected from Requirements)

**Backend (Python 3.11+):**
- **FastAPI**: REST API framework for dashboard backend
- **fyers_apiv3**: Primary broker SDK (FYERS API v3)
- **TA-Lib 0.4.x**: Technical analysis library for indicators (EMA, RSI, MACD, ADX, ATR)
- **pandas 2.x**: Data manipulation and time-series analysis
- **APScheduler**: Task scheduler for cron jobs (FII/DII scraping at 7 PM, regime updates every 15 min)
- **psycopg2-binary or psycopg3**: PostgreSQL adapter
- **python-telegram-bot**: Telegram alerts and notifications
- **discord.py**: Discord alerts (secondary channel)
- **uvicorn**: ASGI server for FastAPI

**Database (PostgreSQL 15+):**
- **PostgreSQL 15+**: Primary database for ACID transactions
- **20+ tables**: trades, orders, positions, confidence_scores, pattern_detections, candles_5m/15m/1h, market_regime_log, fii_dii_data, system_config, event_calendar, daily_watchlist, audit_log, compliance_incidents, order_flow_log, backtest_jobs
- **Connection**: Direct psycopg3 or SQLAlchemy ORM (to be decided in architectural decisions)
- **Backup**: Daily pg_dump with S3/equivalent archive

**Frontend (React 18+):**
- **Vite**: Build tool for React (fast HMR, optimized production builds)
- **React 18+**: UI framework
- **shadcn/ui**: Component library built on Radix UI + Tailwind CSS
- **Tailwind CSS**: Utility-first CSS framework
- **React Context API**: State management (no Redux initially for simplicity)
- **Axios**: HTTP client for FastAPI communication
- **Native WebSocket API**: Real-time position updates from backend
- **Recharts or similar**: Charts for P&L visualization, equity curve

**Infrastructure:**
- **Ubuntu 22.04 LTS**: Base operating system
- **Nginx**: Reverse proxy (FastAPI backend + React static file serving)
- **systemd**: Service management for trading engine
- **Supervisor**: Process monitoring and auto-restart
- **Let's Encrypt**: SSL certificate (auto-renewal)
- **UFW**: Firewall configuration
- **fail2ban**: Intrusion prevention

**Monitoring & Alerts:**
- **Prometheus**: Metrics collection (optional, can be added post-MVP)
- **Grafana**: Dashboard for system metrics (optional, post-MVP)
- **Telegram Bot**: Primary alert channel (trade notifications, errors, daily reports)
- **Discord Webhook**: Secondary alert channel
- **Python logging module**: File-based logging with rotation

### Initialization Commands (First Implementation Story)

**Step 1: Project Structure Setup**
```bash
# Create root project structure
mkdir -p stock_automation
cd stock_automation

# Create directory structure
mkdir -p backend/{api,core,models,services,utils,websockets,tests}
mkdir -p frontend/src/{components,pages,contexts,hooks,lib,types}
mkdir -p database/{schemas,migrations,seeds}
mkdir -p config
mkdir -p logs
mkdir -p scripts
mkdir -p docs
```

**Step 2: Backend Initialization**
```bash
cd backend

# Create Python virtual environment
python3.11 -m venv venv
source venv/bin/activate  # On Linux/Mac
# venv\Scripts\activate   # On Windows

# Install core dependencies
pip install --upgrade pip
pip install fastapi uvicorn[standard]
pip install fyers-apiv3
pip install ta-lib pandas numpy
pip install apscheduler
pip install psycopg2-binary  # or psycopg[binary]
pip install python-telegram-bot discord.py
pip install python-dotenv pydantic pydantic-settings
pip install pytest pytest-asyncio httpx  # Testing

# Generate requirements.txt
pip freeze > requirements.txt
```

**Step 3: Frontend Initialization**
```bash
cd ../frontend

# Create Vite + React + TypeScript project
npm create vite@latest . -- --template react-ts

# Install core dependencies
npm install

# Install shadcn/ui (Tailwind CSS + Radix components)
npx shadcn-ui@latest init

# Install additional dependencies
npm install axios date-fns
npm install recharts  # For charts
npm install @tanstack/react-table  # For trade history table
npm install lucide-react  # Icons (included with shadcn/ui)

# Development dependencies
npm install -D @types/node
```

**Step 4: Database Initialization**
```bash
cd ../database

# Create PostgreSQL database (assumes PostgreSQL 15+ installed)
# This will be done via psql or pgAdmin:
# CREATE DATABASE stock_automation;
# CREATE USER trading_user WITH ENCRYPTED PASSWORD 'secure_password';
# GRANT ALL PRIVILEGES ON DATABASE stock_automation TO trading_user;

# Create schema files
touch schemas/01_core_tables.sql
touch schemas/02_confidence_tables.sql
touch schemas/03_market_data_tables.sql
touch schemas/04_system_config_tables.sql
touch schemas/05_audit_compliance_tables.sql
```

**Step 5: Configuration Setup**
```bash
cd ../config

# Create environment configuration template
cat > .env.example << 'EOF'
# FYERS API Configuration
FYERS_APP_ID=your_fyers_app_id
FYERS_SECRET_KEY=your_fyers_secret_key
FYERS_REDIRECT_URL=http://localhost:8000/api/auth/fyers/callback

# Note: FYERS credentials now stored per-account in accounts table (encrypted)
# .env only holds shared infrastructure config, not broker credentials

# Database Configuration
DB_HOST=localhost
DB_PORT=5432
DB_NAME=stock_automation
DB_USER=trading_user
DB_PASSWORD=secure_password

# Telegram Configuration
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
TELEGRAM_CHAT_ID=your_telegram_chat_id

# Discord Configuration (Optional)
DISCORD_WEBHOOK_URL=your_discord_webhook_url

# Application Configuration
ENVIRONMENT=development
LOG_LEVEL=INFO
STATIC_IP=your_static_ip
EOF

# Copy to actual .env (not committed to git)
cp .env.example .env
```

**Note:** Project initialization using these commands should be the **first implementation story** in the sprint plan.

### Architectural Decisions NOT Made by Starter Template

Since we're not using a pre-built starter, we need to explicitly decide the following in the next architectural decision steps:

**1. Python Module Structure & Organization:**
- How to organize backend code (layered architecture, domain-driven design, or custom structure)
- Service layer patterns for pattern detection, confidence scoring, order execution
- Model layer design (ORM vs raw SQL, Pydantic models)

**2. WebSocket Architecture:**
- How to manage 3 concurrent FYERS WebSocket connections (threads, async tasks, separate processes)
- Buffer strategy for WebSocket data (queue, in-memory buffer, direct processing)
- Reconnection strategy and state recovery

**3. Multi-Timeframe Coordination:**
- Concurrency model (threading, asyncio, multiprocessing, or hybrid)
- How to handle candle close events across 3 timeframes simultaneously
- Priority resolution when multiple signals occur at same moment

**4. State Management:**
- How to track open positions (in-memory cache + PostgreSQL persistence)
- Configuration hot-reload mechanism (from PostgreSQL `system_config` table)
- Market session state machine (pre-market → trading → post-market)

**5. Configuration Management:**
- Loading strategy for 150+ parameters at startup (cache in memory vs query per use)
- Validation framework for parameter constraints (min/max ranges, enum values)
- Dashboard UI for parameter modification (direct SQL vs API layer)

**6. Error Handling & Recovery:**
- Retry logic patterns (exponential backoff, circuit breaker)
- Per-account error isolation (one account failure does not affect others)
- Crash recovery protocol (state reconstruction from database + broker API)

**7. Testing Strategy:**
- Unit testing approach for pattern detection (mock candle data)
- Integration testing for WebSocket connections (mock FYERS responses)
- Frozen backtesting validation (ensure zero lookahead bias)

**8. Logging Architecture:**
- Structured logging format (JSON logs for parsing vs human-readable)
- Audit trail implementation (separate log files, database table, or both)
- Log rotation and retention strategy (5-year compliance requirement)

**9. Data Flow & Event Handling:**
- Event-driven architecture for candle close → pattern detection → confidence scoring pipeline
- Message passing between components (publish-subscribe, command pattern, or direct calls)
- How to propagate WebSocket depth updates to OBI calculator in real-time

**10. Performance Optimization:**
- Caching strategy for technical indicators (EMA, RSI, MACD computed once per candle)
- Database query optimization (connection pooling, prepared statements, indexes)
- Concurrent processing limits (max threads/tasks to avoid CPU overload)

**These critical architectural decisions will be addressed in Step 4: Architectural Decisions.**

---

### Multi-Account Architecture

**Decision: Account Isolation Model**
- **Pattern**: Each FYERS account operates as an independent execution context
- **Shared resources**: Market data WebSocket (SymbolUpdate), depth WebSocket (DepthUpdate), analysis engine (pattern detection, confidence scoring, regime detection, watchlist)
- **Per-account resources**: FYERS auth token, order WebSocket connection, position state, risk state, daily P&L tracker
- **Isolation guarantee**: One account's failure (auth error, daily loss limit, order rejection) NEVER affects other accounts
- **Implementation**: `AccountManager` class holds a dict of `AccountContext` objects keyed by account_id

**Decision: Account-Scoped Database Queries**
- All position/trade/order queries MUST include `account_id` filter
- Legacy queries (pre-multi-account) use default account_id for backward compatibility

**Decision: Per-Account Order Execution**
- Trading signals are generated ONCE by the shared analysis engine
- Signals are distributed to all active accounts via `AccountManager.distribute_signal()`
- Each account independently evaluates risk limits before executing
- Order placement uses each account's FYERS auth token
- Order WebSocket per account tracks fills/rejections independently

**Decision: Configuration Hierarchy**
- **Level 1 (Shared)**: `system_config` table — analysis params, pattern settings, indicators, timeframe config
- **Level 2 (Per-Account)**: `account_config` table — capital, risk %, position limits, trading enabled/disabled
- **Resolution**: account_config overrides system_config for per-account parameters
- **API**: `/api/v1/config` (shared), `/api/v1/accounts/{id}/config` (per-account)

**Decision: Per-Account API Endpoints**
- Account CRUD: `/api/v1/accounts` (GET, POST), `/api/v1/accounts/{id}` (GET, PATCH, DELETE)
- Account actions: `/api/v1/accounts/{id}/auth/connect`, `/api/v1/accounts/{id}/trading/kill`, `/api/v1/accounts/{id}/trading/resume`
- Account-scoped data: `/api/v1/accounts/{id}/positions`, `/api/v1/accounts/{id}/trades`, `/api/v1/accounts/{id}/pnl`
- Global actions: `/api/v1/trading/killall`, `/api/v1/trading/resumeall`
- Backward compatibility: `/api/v1/positions` returns ALL accounts' positions (with account_id in response)

**Decision: WebSocket Connection Strategy**
- Market data WebSocket: 1 shared connection (SymbolUpdate mode, 20 symbols)
- Market depth WebSocket: 1 shared connection (DepthUpdate mode, 20 symbols)
- Order WebSocket: N connections (1 per authenticated account, max 5)
- Each order WebSocket managed independently with its own reconnection logic
- Total WebSocket connections: 2 + N (where N = active accounts, max 7 total)

**Per-Account Concurrency:**
- Each account's order execution runs in its own asyncio task
- Account-level locks prevent race conditions on per-account state (position count, daily P&L)
- Signal distribution uses asyncio.gather() to send to all accounts concurrently
- Account lifecycle (connect/disconnect/pause/resume) managed by AccountManager

---

## Core Architectural Decisions

### Decision Priority Analysis

**Critical Decisions (Block Implementation):**
- Database access layer (SQLAlchemy ORM)
- WebSocket concurrency model (hybrid asyncio + threading)
- Multi-timeframe coordination mechanism (thread-per-timeframe + shared lock)
- Position tracking pattern (in-memory + write-through)
- OPS rate limiting (8 OPS hard-stop with rolling 1-second window)

**Important Decisions (Shape Architecture):**
- Data validation strategy (Pydantic + database constraints)
- Configuration management (startup load + hot-reload)
- Session state machine (enum-based with scheduled transitions)
- API error handling (structured responses with HTTP codes)
- Logging architecture (JSON logs + separate audit trail)

**Deferred Decisions (Post-MVP):**
- Advanced monitoring (Prometheus + Grafana) - start with application metrics + Telegram
- Automated deployment (CI/CD) - manual deployment initially for safety
- Redis caching - in-memory Python dicts sufficient for 20-symbol scale
- End-to-end testing - rely on paper trading validation initially

---

## 1. Data Architecture

### 1.1 Database Access Layer
**Decision:** SQLAlchemy ORM with Alembic Migrations

**Technology Stack:**
- SQLAlchemy 2.0+ (async support)
- Alembic for database migrations
- asyncpg for async PostgreSQL driver
- PostgreSQL 15+ with DECIMAL types for financial precision

**Implementation Pattern:**
```python
# models/base.py
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

class Base(DeclarativeBase):
    pass

# Async engine with connection pooling
engine = create_async_engine(
    f"postgresql+asyncpg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}",
    pool_size=10,
    max_overflow=20,
    echo=False  # Set to True for SQL debugging
)

async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

# models/trade.py
from sqlalchemy import Column, Integer, String, DECIMAL, DateTime, Enum
from sqlalchemy.sql import func

class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True)
    symbol = Column(String(50), nullable=False, index=True)
    timeframe = Column(Enum("5M", "15M", "1H", name="timeframe_enum"), nullable=False)
    entry_price = Column(DECIMAL(10, 2), nullable=False)  # Financial precision
    exit_price = Column(DECIMAL(10, 2))
    pnl_rupees = Column(DECIMAL(10, 2))
    confidence_score = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
```

**Migration Management:**
```bash
# Initialize Alembic
alembic init alembic

# Generate migration after model changes
alembic revision --autogenerate -m "Add trades table"

# Apply migrations
alembic upgrade head

# Rollback if needed
alembic downgrade -1
```

**Rationale:** Type safety and automatic migrations outweigh negligible performance overhead for 20-symbol personal system. Financial precision handled via DECIMAL types. Testing benefits (mock ORM) are significant for pattern detection and confidence scoring unit tests.

---

### 1.2 Data Validation Strategy
**Decision:** Layered Validation (Pydantic Models + Database Constraints)

**Implementation Pattern:**
```python
# schemas/trade.py (Pydantic models for API)
from pydantic import BaseModel, Field, validator
from decimal import Decimal
from datetime import datetime

class TradeCreate(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=50)
    timeframe: str = Field(..., pattern="^(5M|15M|1H)$")
    entry_price: Decimal = Field(..., gt=0, decimal_places=2)
    quantity: int = Field(..., gt=0, le=10000)
    confidence_score: int = Field(..., ge=0, le=100)

    @validator('entry_price')
    def validate_price_precision(cls, v):
        if v.as_tuple().exponent < -2:
            raise ValueError('Price precision limited to 2 decimal places')
        return v

# Database-level constraints (SQLAlchemy models)
class Trade(Base):
    __tablename__ = "trades"

    entry_price = Column(
        DECIMAL(10, 2),
        nullable=False,
        CheckConstraint('entry_price > 0', name='entry_price_positive')
    )
    confidence_score = Column(
        Integer,
        nullable=False,
        CheckConstraint('confidence_score >= 0 AND confidence_score <= 100',
                       name='confidence_score_range')
    )
```

**Rationale:** Double validation ensures data integrity at both application (API requests) and database layers. Critical for financial system where data corruption could cause trading losses or compliance violations.

---

### 1.3 Caching Strategy
**Decision:** In-Memory Python Dictionaries with TTL Management (No Redis)

**Implementation Pattern:**
```python
# core/cache.py
from datetime import datetime, timedelta
from typing import Dict, Tuple, Optional

class IndicatorCache:
    """Cache for computed technical indicators to avoid recalculation."""

    def __init__(self):
        # Key: (symbol, timeframe, timestamp) -> Value: {ema_9, ema_20, rsi, macd, ...}
        self._cache: Dict[Tuple[str, str, datetime], dict] = {}

    def get(self, symbol: str, timeframe: str, timestamp: datetime) -> Optional[dict]:
        key = (symbol, timeframe, timestamp)
        return self._cache.get(key)

    def set(self, symbol: str, timeframe: str, timestamp: datetime, indicators: dict):
        key = (symbol, timeframe, timestamp)
        self._cache[key] = indicators

    def invalidate_old(self, cutoff_hours: int = 24):
        """Remove cache entries older than cutoff_hours."""
        cutoff = datetime.utcnow() - timedelta(hours=cutoff_hours)
        keys_to_remove = [k for k in self._cache.keys() if k[2] < cutoff]
        for key in keys_to_remove:
            del self._cache[key]

# Usage in pattern detection
indicator_cache = IndicatorCache()

def calculate_indicators(symbol: str, timeframe: str, candles: list):
    latest_timestamp = candles[-1].timestamp

    # Check cache first
    cached = indicator_cache.get(symbol, timeframe, latest_timestamp)
    if cached:
        return cached

    # Compute indicators (expensive TA-Lib operations)
    indicators = {
        'ema_9': talib.EMA(closes, 9),
        'ema_20': talib.EMA(closes, 20),
        'rsi': talib.RSI(closes, 14),
        'macd': talib.MACD(closes),
    }

    # Cache for future use
    indicator_cache.set(symbol, timeframe, latest_timestamp, indicators)
    return indicators
```

**Cache Invalidation:**
- Automatic on new candle close (timestamp-based key naturally invalidates old data)
- Periodic cleanup of entries older than 24 hours (run daily at midnight)
- Cache size: ~7,500 candles/day × 3 timeframes × 20 symbols = 450K entries max (~50MB memory)

**Rationale:** Redis adds complexity without benefit at this scale. In-memory Python dicts provide microsecond access times and automatic cleanup. Upgrade to Redis only if expanding beyond 50 symbols or adding multi-process deployment.

---

## 2. WebSocket & Concurrency Architecture

### 2.1 Concurrency Model
**Decision:** Hybrid asyncio + Threading

**Architecture Diagram:**
```
┌─────────────────────────────────────────────────────────────┐
│                   Main asyncio Event Loop                   │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │ WS-1: Market │  │ WS-2: Depth  │  │ WS-3: Orders │     │
│  │     Data     │  │   (OBI)      │  │   Updates    │     │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘     │
│         │                  │                  │             │
│         └──────────────────┴──────────────────┘             │
│                           │                                 │
│                    asyncio.Queue                            │
│                           │                                 │
└───────────────────────────┼─────────────────────────────────┘
                            │
                 ┌──────────┴──────────┐
                 │   Thread Pool       │
                 │  (3-6 threads)      │
                 ├─────────────────────┤
                 │ Thread 1: 5M Scanner│
                 │ Thread 2: 15M Scanner│
                 │ Thread 3: 1H Scanner│
                 │ Thread 4-6: Pattern │
                 │      Detection      │
                 └─────────────────────┘
                            │
                    Shared Execution Lock
                            │
                 ┌──────────┴──────────┐
                 │  Order Execution    │
                 │     (asyncio)       │
                 └─────────────────────┘
```

**Implementation Pattern:**
```python
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from queue import Queue

# Main application
class TradingEngine:
    def __init__(self):
        self.executor = ThreadPoolExecutor(max_workers=6)
        self.data_queue = asyncio.Queue(maxsize=1000)
        self.execution_lock = threading.Lock()

    async def start(self):
        # Start WebSocket connections (async)
        ws_tasks = [
            asyncio.create_task(self.market_data_websocket()),
            asyncio.create_task(self.depth_websocket()),
            asyncio.create_task(self.orders_websocket()),
        ]

        # Start timeframe scanners (threads)
        scanner_tasks = [
            asyncio.create_task(self.run_scanner_thread("5M")),
            asyncio.create_task(self.run_scanner_thread("15M")),
            asyncio.create_task(self.run_scanner_thread("1H")),
        ]

        # Start FastAPI server (async)
        api_task = asyncio.create_task(self.run_api_server())

        await asyncio.gather(*ws_tasks, *scanner_tasks, api_task)

    async def run_scanner_thread(self, timeframe: str):
        """Run pattern scanner in separate thread."""
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            self.executor,
            self.scanner_loop,
            timeframe
        )

    def scanner_loop(self, timeframe: str):
        """Thread function: pattern detection and execution."""
        while True:
            # Wait for candle close event
            candle_data = self.wait_for_candle_close(timeframe)

            # Detect patterns (CPU-bound, releases GIL via TA-Lib)
            patterns = self.detect_patterns(candle_data)

            if patterns:
                # Acquire execution lock (priority-based)
                with self.execution_lock:
                    if self.can_execute(timeframe):
                        # Calculate confidence (CPU-bound)
                        confidence = self.calculate_confidence(patterns, candle_data)

                        if confidence >= 70:
                            # Execute order (delegate to async)
                            asyncio.run_coroutine_threadsafe(
                                self.execute_order(patterns, confidence),
                                self.main_loop
                            )
```

**Rationale:**
- **asyncio for I/O-bound**: WebSocket connections, API server, database queries (naturally async with asyncpg)
- **Threading for CPU-bound**: Pattern detection and confidence scoring benefit from threads (TA-Lib releases GIL for C operations)
- **Avoids multiprocessing**: No IPC overhead, simpler debugging, shared memory access for position state
- **Proven pattern**: Used in production financial systems (Interactive Brokers API, Alpaca)

---

### 2.2 WebSocket Connection Management
**Decision:** 3 Persistent Connections with Exponential Backoff Auto-Reconnect

**Implementation Pattern:**
```python
import asyncio
from fyers_apiv3 import fyersModel

class WebSocketManager:
    def __init__(self):
        self.ws_market_data = None  # WS-1: CRITICAL PATH
        self.ws_depth = None        # WS-2: CRITICAL for OBI
        self.ws_orders = None       # WS-3: Important but not blocking
        self.reconnect_attempts = 0
        self.max_backoff = 30  # seconds

    async def connect_market_data(self, symbols: list):
        """WS-1: SymbolUpdate for OHLCV ticks."""
        while True:
            try:
                self.ws_market_data = fyersModel.FyersDataSocket(
                    access_token=self.access_token,
                    run_background=False,
                    log_path=""
                )

                self.ws_market_data.subscribe(
                    symbols=symbols,
                    data_type="SymbolUpdate"
                )

                self.ws_market_data.on_message = self.on_market_data
                self.ws_market_data.on_error = self.on_market_data_error
                self.ws_market_data.on_close = self.on_market_data_close

                self.ws_market_data.connect()
                self.reconnect_attempts = 0  # Reset on successful connection

                # Keep connection alive with heartbeat
                while self.ws_market_data.is_connected():
                    await asyncio.sleep(30)
                    # Heartbeat handled by FYERS SDK

            except Exception as e:
                await self.handle_reconnect("market_data", e)

    async def handle_reconnect(self, ws_name: str, error: Exception):
        """Exponential backoff reconnection strategy."""
        self.reconnect_attempts += 1
        backoff = min(2 ** self.reconnect_attempts, self.max_backoff)

        logger.error(f"WebSocket {ws_name} disconnected: {error}")
        logger.info(f"Reconnecting in {backoff}s (attempt {self.reconnect_attempts})")

        # CRITICAL: Pause new trades if market data or depth disconnected >10s
        if ws_name in ["market_data", "depth"] and backoff > 10:
            self.pause_new_trades()
            await self.send_telegram_alert(
                f"🔴 CRITICAL: {ws_name} WebSocket down for >{backoff}s. Trading paused."
            )

        await asyncio.sleep(backoff)

    def pause_new_trades(self):
        """Set system flag to prevent new order execution."""
        global TRADING_PAUSED
        TRADING_PAUSED = True
        logger.warning("New trades PAUSED due to WebSocket disconnection")

    async def on_market_data_close(self):
        """Handle market data WebSocket closure."""
        logger.warning("Market data WebSocket closed. Reconnecting...")
        await self.connect_market_data(self.symbols)
```

**Connection Priority:**
1. **WS-1 (Market Data)**: CRITICAL PATH - if down >10s, pause all new trades
2. **WS-2 (Market Depth)**: CRITICAL for OBI - if down >10s, pause all new trades
3. **WS-3 (Order Updates)**: Important but non-blocking - if down, fallback to REST API polling

**Heartbeat Monitoring:**
- FYERS SDK handles heartbeat internally (ping/pong every 30s)
- Application monitors last message timestamp
- If no message >60s, trigger reconnection

**Rationale:** Market data and depth are critical for decision-making; order updates can be polled via REST API if WebSocket fails. Exponential backoff prevents thundering herd on reconnection.

---

### 2.3 Multi-Timeframe Coordination
**Decision:** Independent Thread-Per-Timeframe + Shared Execution Lock with Priority

**Implementation Pattern:**
```python
import threading
from enum import IntEnum

class TimeframePriority(IntEnum):
    """Priority values (higher = more important)."""
    TF_1H = 3
    TF_15M = 2
    TF_5M = 1

class MultiTimeframeCoordinator:
    def __init__(self):
        # Shared lock for execution phase
        self.execution_lock = threading.Lock()

        # Track active trades by timeframe
        self.active_trades = {
            "1H": None,
            "15M": None,
            "5M": None
        }

    def scanner_thread(self, timeframe: str, priority: TimeframePriority):
        """Each timeframe runs in separate thread."""
        while True:
            # Wait for candle close event
            candle = self.wait_for_candle_close(timeframe)

            # Pattern detection (runs concurrently across timeframes)
            patterns = self.detect_patterns(candle, timeframe)

            if patterns:
                # Confidence scoring (runs concurrently)
                confidence = self.calculate_confidence(patterns, candle)

                if confidence >= 70:
                    # Execution phase: Acquire lock to enforce priority
                    with self.execution_lock:
                        # Check if higher priority timeframe has active trade
                        if self.has_higher_priority_trade(timeframe):
                            self.log_skipped_signal(
                                timeframe, patterns, confidence,
                                reason="SKIPPED - Higher TF active"
                            )
                            continue

                        # Execute trade
                        trade_id = self.execute_order(patterns, confidence, timeframe)
                        self.active_trades[timeframe] = trade_id

    def has_higher_priority_trade(self, current_timeframe: str) -> bool:
        """Check if higher priority timeframe has active trade."""
        current_priority = self.get_priority(current_timeframe)

        for tf, trade_id in self.active_trades.items():
            if trade_id is not None:  # Active trade exists
                if self.get_priority(tf) > current_priority:
                    return True

        return False

    def get_priority(self, timeframe: str) -> TimeframePriority:
        """Map timeframe to priority value."""
        return {
            "1H": TimeframePriority.TF_1H,
            "15M": TimeframePriority.TF_15M,
            "5M": TimeframePriority.TF_5M
        }[timeframe]
```

**Priority Enforcement:**
```
Scenario 1: 1H signal at 10:00 AM
  - 1H acquires lock, executes trade
  - 15M and 5M signals at 10:05 AM → SKIPPED (1H active)

Scenario 2: 15M signal at 10:00 AM
  - 15M acquires lock, executes trade
  - 5M signals at 10:02 AM → SKIPPED (15M active)
  - 1H signal at 11:00 AM → 1H acquires lock, can execute (higher priority)

Scenario 3: Simultaneous signals at 10:00 AM
  - Race condition: First to acquire lock wins
  - In practice, 1H pattern detection finishes first (fewer candles to process)
  - Lock ensures only one trade executed
```

**Rationale:** Prevents race conditions, enforces 1H > 15M > 5M priority cleanly, allows concurrent pattern detection (CPU utilization) until execution phase (mutex).

---

## 3. State Management

### 3.1 Position Tracking
**Decision:** In-Memory State + Write-Through to PostgreSQL

**Implementation Pattern:**
```python
from typing import Dict, Optional
from dataclasses import dataclass
from decimal import Decimal
import asyncio

@dataclass
class PositionState:
    """In-memory position state for fast access."""
    symbol: str
    timeframe: str
    direction: str  # LONG or SHORT
    entry_price: Decimal
    quantity: int
    current_price: Decimal
    sl_price: Decimal
    target_price: Decimal
    unrealized_pnl: Decimal
    trailing_sl_active: bool = False
    peak_profit_seen: Decimal = Decimal('0')
    entry_time: datetime = None

class PositionManager:
    def __init__(self, db_session):
        self.positions: Dict[str, PositionState] = {}  # Key: symbol
        self.db = db_session
        self.lock = asyncio.Lock()

    async def open_position(self, trade_data: dict) -> PositionState:
        """Open new position: Update memory immediately, persist async."""
        async with self.lock:
            position = PositionState(**trade_data)
            self.positions[trade_data['symbol']] = position

            # Write-through to PostgreSQL (non-blocking)
            asyncio.create_task(self._persist_position(position))

            return position

    async def update_position(self, symbol: str, current_price: Decimal):
        """Update position with latest price: Memory first, DB async."""
        async with self.lock:
            if symbol not in self.positions:
                return

            position = self.positions[symbol]
            position.current_price = current_price

            # Calculate unrealized P&L
            if position.direction == "LONG":
                pnl = (current_price - position.entry_price) * position.quantity
            else:
                pnl = (position.entry_price - current_price) * position.quantity

            position.unrealized_pnl = pnl

            # Update trailing SL if active
            if position.trailing_sl_active:
                self._update_trailing_sl(position)

            # Async persist (non-blocking)
            asyncio.create_task(self._persist_position(position))

    async def close_position(self, symbol: str, exit_price: Decimal, reason: str):
        """Close position: Remove from memory, persist final state."""
        async with self.lock:
            position = self.positions.pop(symbol, None)
            if not position:
                return

            # Calculate final P&L
            final_pnl = self._calculate_final_pnl(position, exit_price)

            # Persist to trades table
            await self._save_closed_trade(position, exit_price, final_pnl, reason)

    async def recover_positions_from_db(self):
        """Crash recovery: Reload positions from database + reconcile with broker."""
        # Load from PostgreSQL
        db_positions = await self.db.query(Position).filter(
            Position.status == "ACTIVE"
        ).all()

        # Load from broker API
        broker_positions = await self.get_broker_positions()

        # Reconcile discrepancies
        for db_pos in db_positions:
            broker_pos = broker_positions.get(db_pos.symbol)

            if not broker_pos:
                # Position in DB but not at broker → Mark as closed (system crash during exit)
                logger.warning(f"Position {db_pos.symbol} in DB but not at broker. Marking closed.")
                await self.close_position(db_pos.symbol, db_pos.current_price, "CRASH_RECOVERY")
            else:
                # Restore to in-memory state
                self.positions[db_pos.symbol] = self._db_to_memory_position(db_pos)

                # Update with latest broker data
                await self.update_position(db_pos.symbol, Decimal(str(broker_pos.ltp)))

    async def _persist_position(self, position: PositionState):
        """Async persist to PostgreSQL."""
        await self.db.execute(
            update(Position)
            .where(Position.symbol == position.symbol)
            .values(
                current_price=position.current_price,
                sl_price=position.sl_price,
                unrealized_pnl=position.unrealized_pnl,
                last_updated=func.now()
            )
        )
        await self.db.commit()
```

**Crash Recovery Protocol:**
1. **On system startup**: Load positions from PostgreSQL (filter `status = 'ACTIVE'`)
2. **Fetch from broker API**: Get current positions from FYERS
3. **Reconcile discrepancies**:
   - Position in DB but not broker → Mark as closed (likely closed during crash)
   - Position in broker but not DB → Alert error (manual investigation needed)
   - Position in both → Restore to in-memory state with latest broker price
4. **Resume trading**: System continues from recovered state

**Rationale:** Sub-second in-memory access for decision-making (critical for <500ms order execution), durable PostgreSQL persistence for crash recovery and audit trail.

---

### 3.2 Configuration Management
**Decision:** Startup Load + Hot-Reload via Dashboard API

**Implementation Pattern:**
```python
from pydantic import BaseModel, validator
from typing import Dict, Any
import asyncio

class SystemConfig(BaseModel):
    """Type-safe configuration with validation."""
    # Risk Management
    RISK_PER_TRADE_PCT: float = 0.01  # HARD-CODED
    DAILY_LOSS_LIMIT_PCT: float = 0.03  # HARD-CODED
    PER_STOCK_ALLOCATION_LIMIT_PCT: float = 0.20
    MAX_OPEN_POSITIONS: int = 3

    # Confidence Scoring
    CONFIDENCE_THRESHOLD_BASE: int = 70
    OBI_STRONG_THRESHOLD: float = 0.30

    # ... (150+ parameters)

    @validator('PER_STOCK_ALLOCATION_LIMIT_PCT')
    def validate_allocation(cls, v):
        if not 0.10 <= v <= 0.40:
            raise ValueError('PER_STOCK_ALLOCATION_LIMIT_PCT must be between 0.10 and 0.40')
        return v

class ConfigManager:
    """Singleton configuration manager with hot-reload."""
    _instance = None
    _config: SystemConfig = None
    _lock = asyncio.Lock()

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    async def load_from_database(self, db_session):
        """Load all parameters from PostgreSQL at startup."""
        async with self._lock:
            params = await db_session.query(SystemConfigTable).all()

            config_dict = {}
            for param in params:
                # Parse value based on data_type
                if param.data_type == "INTEGER":
                    config_dict[param.parameter_name] = int(param.parameter_value)
                elif param.data_type == "FLOAT":
                    config_dict[param.parameter_name] = float(param.parameter_value)
                elif param.data_type == "BOOLEAN":
                    config_dict[param.parameter_name] = param.parameter_value.lower() == 'true'
                else:
                    config_dict[param.parameter_name] = param.parameter_value

            # Validate and load into Pydantic model
            self._config = SystemConfig(**config_dict)
            logger.info(f"Loaded {len(config_dict)} configuration parameters from database")

    def get(self, param_name: str) -> Any:
        """Get parameter value (fast in-memory access)."""
        return getattr(self._config, param_name)

    async def update(self, param_name: str, new_value: Any, db_session):
        """Hot-reload parameter: Validate, update DB, reload config."""
        async with self._lock:
            # Validate parameter exists and value is valid
            current_config_dict = self._config.dict()
            current_config_dict[param_name] = new_value

            # Pydantic validation
            try:
                updated_config = SystemConfig(**current_config_dict)
            except ValueError as e:
                raise ValueError(f"Invalid value for {param_name}: {e}")

            # Update database
            await db_session.execute(
                update(SystemConfigTable)
                .where(SystemConfigTable.parameter_name == param_name)
                .values(parameter_value=str(new_value), last_modified=func.now())
            )
            await db_session.commit()

            # Update in-memory config
            self._config = updated_config

            # Audit log
            await self.log_config_change(param_name, new_value, db_session)

            logger.info(f"Hot-reloaded config: {param_name} = {new_value}")

# Usage
config = ConfigManager()
await config.load_from_database(db)

# Fast access during trading
if confidence >= config.get('CONFIDENCE_THRESHOLD_BASE'):
    execute_trade()

# Hot-reload from dashboard
@app.patch("/api/v1/config/{param_name}")
async def update_config(param_name: str, new_value: Any):
    await config.update(param_name, new_value, db)
    return {"message": f"Updated {param_name} to {new_value}"}
```

**Rationale:** Fast in-memory access (no DB query per parameter use), type-safe validation via Pydantic, hot-reload capability without system restart (critical for testing parameter adjustments during paper trading).

---

### 3.3 Market Session State Machine
**Decision:** Enum-Based State with APScheduler Transitions

**Implementation Pattern:**
```python
from enum import Enum
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from datetime import time

class MarketSession(Enum):
    """Market session states."""
    PRE_MARKET = "pre_market"      # 8:00-9:15 AM
    TRADING = "trading"            # 9:15 AM-3:30 PM
    POST_MARKET = "post_market"    # 3:30-5:00 PM
    CLOSED = "closed"              # Outside hours

class SessionManager:
    def __init__(self):
        self.current_session = MarketSession.CLOSED
        self.scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")
        self._setup_transitions()

    def _setup_transitions(self):
        """Schedule automatic session transitions."""
        # 8:00 AM: Pre-market setup
        self.scheduler.add_job(
            self.transition_to_premarket,
            trigger='cron',
            hour=8, minute=0,
            day_of_week='mon-fri'
        )

        # 9:15 AM: Start trading
        self.scheduler.add_job(
            self.transition_to_trading,
            trigger='cron',
            hour=9, minute=15,
            day_of_week='mon-fri'
        )

        # 3:20 PM: Auto-squareoff warning
        self.scheduler.add_job(
            self.send_squareoff_warning,
            trigger='cron',
            hour=15, minute=20,
            day_of_week='mon-fri'
        )

        # 3:30 PM: Transition to post-market (force close all positions)
        self.scheduler.add_job(
            self.transition_to_postmarket,
            trigger='cron',
            hour=15, minute=30,
            day_of_week='mon-fri'
        )

        # 5:00 PM: Close session
        self.scheduler.add_job(
            self.transition_to_closed,
            trigger='cron',
            hour=17, minute=0,
            day_of_week='mon-fri'
        )

    async def transition_to_premarket(self):
        """8:00 AM: Pre-market preparation."""
        self.current_session = MarketSession.PRE_MARKET
        logger.info("📊 Transitioning to PRE_MARKET session")

        # Load configuration
        await config_manager.load_from_database(db)

        # Generate daily watchlist
        await stock_selector.generate_watchlist()

        # Fetch FII/DII bias
        await fii_dii_analyzer.update_bias()

        # Validate broker connection
        await broker.validate_connection()

        # Reconcile positions (if any carried over)
        await position_manager.recover_positions_from_db()

        logger.info("✅ Pre-market setup complete")

    async def transition_to_trading(self):
        """9:15 AM: Enable trading."""
        self.current_session = MarketSession.TRADING
        logger.info("🟢 Transitioning to TRADING session - Orders ENABLED")

        # Enable order execution
        global TRADING_ENABLED
        TRADING_ENABLED = True

        # Send Telegram notification
        await telegram.send_message("🟢 Trading session started. System ACTIVE.")

    async def send_squareoff_warning(self):
        """3:20 PM: 10-minute warning before force close."""
        logger.warning("⚠️ 10 minutes until auto-squareoff")
        await telegram.send_message(
            "⚠️ Auto-squareoff in 10 minutes (3:30 PM). "
            "All positions will be closed."
        )

    async def transition_to_postmarket(self):
        """3:30 PM: Force close all positions."""
        self.current_session = MarketSession.POST_MARKET
        logger.info("🔴 Transitioning to POST_MARKET - Force closing all positions")

        # Disable new orders
        global TRADING_ENABLED
        TRADING_ENABLED = False

        # Force close all open positions
        open_positions = position_manager.get_all_positions()
        for symbol, position in open_positions.items():
            try:
                await order_executor.close_position(
                    symbol=symbol,
                    reason="AUTO_SQUAREOFF_EOD"
                )
                logger.info(f"Closed {symbol} at market price (EOD)")
            except Exception as e:
                logger.error(f"Failed to close {symbol}: {e}")
                await telegram.send_alert(f"🔴 CRITICAL: Failed to close {symbol}: {e}")

        # Generate daily report
        await report_generator.generate_daily_report()

        # Send daily summary to Telegram
        await telegram.send_daily_summary()

    async def transition_to_closed(self):
        """5:00 PM: Session closed."""
        self.current_session = MarketSession.CLOSED
        logger.info("💤 Market session CLOSED")

        # Backup database
        await backup_manager.trigger_daily_backup()

        # System idle until next 8:00 AM

    def can_place_orders(self) -> bool:
        """Check if order placement is allowed."""
        return self.current_session == MarketSession.TRADING and TRADING_ENABLED
```

**Rationale:** Clear state boundaries prevent trading outside market hours, audit trail for session transitions, APScheduler provides reliable cron-like scheduling for automated operations.

---

## 4. API & Communication Patterns

### 4.1 REST API Design
**Decision:** RESTful FastAPI with Versioned Domain-Driven Endpoints

**API Structure:**
```
/api/v1/
  ├── positions/
  │   ├── GET     → List all positions (with filters)
  │   ├── POST    → Manual position override (emergency)
  │   └── /{symbol}/
  │       ├── GET    → Get specific position
  │       ├── PUT    → Modify SL/target
  │       └── DELETE → Close position
  │
  ├── trades/
  │   ├── GET     → Trade history (paginated, filters: date, symbol, timeframe, pnl)
  │   └── /{trade_id}/
  │       └── GET → Trade details with confidence breakdown
  │
  ├── config/
  │   ├── GET     → Get all configuration parameters (categorized)
  │   ├── PATCH   → Update single parameter
  │   └── /categories/{category} → GET params by category
  │
  ├── system/
  │   ├── /status          → GET system health, session state, WebSocket status
  │   ├── /kill-switch     → POST emergency stop all trading
  │   ├── /pause           → POST pause new trades (keep existing)
  │   ├── /resume          → POST resume trading
  │   └── /metrics         → GET OPS count, API latency, processing times
  │
  ├── backtest/
  │   ├── POST    → Start backtest job
  │   ├── GET     → List backtest jobs
  │   └── /{job_id}/
  │       ├── GET → Job status and results
  │       └── DELETE → Cancel job
  │
  ├── watchlist/
  │   ├── GET     → Current watchlist with scores
  │   └── POST    → Regenerate watchlist
  │
  ├── events/
  │   ├── GET     → Event calendar
  │   ├── POST    → Add event
  │   ├── PUT     → Update event
  │   └── DELETE  → Remove event
  │
  └── auth/
      └── /login  → POST JWT token generation
```

**Implementation Pattern:**
```python
from fastapi import FastAPI, HTTPException, Depends, status
from fastapi.security import HTTPBearer
from typing import Optional, List

app = FastAPI(title="stock_Automation API", version="1.0.0")
security = HTTPBearer()

# Positions endpoints
@app.get("/api/v1/positions", response_model=List[PositionResponse])
async def list_positions(
    symbol: Optional[str] = None,
    timeframe: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    token: str = Depends(security)
):
    """List all open positions with optional filters."""
    verify_token(token)

    query = select(Position).where(Position.status == "ACTIVE")
    if symbol:
        query = query.where(Position.symbol == symbol)
    if timeframe:
        query = query.where(Position.timeframe == timeframe)

    result = await db.execute(query)
    positions = result.scalars().all()

    return [PositionResponse.from_orm(p) for p in positions]

@app.delete("/api/v1/positions/{symbol}", status_code=status.HTTP_204_NO_CONTENT)
async def close_position(
    symbol: str,
    reason: str = "MANUAL_CLOSE",
    token: str = Depends(security)
):
    """Close position immediately at market price."""
    verify_token(token)

    try:
        await order_executor.close_position(symbol, reason)
        await telegram.send_message(f"✅ Manually closed position: {symbol}")
        return
    except PositionNotFound:
        raise HTTPException(
            status_code=404,
            detail=f"No open position found for {symbol}"
        )

# Configuration management
@app.patch("/api/v1/config", response_model=ConfigUpdateResponse)
async def update_config(
    param_update: ConfigUpdate,
    db: AsyncSession = Depends(get_db),
    token: str = Depends(security)
):
    """Update single configuration parameter with validation."""
    verify_token(token)

    try:
        await config_manager.update(
            param_name=param_update.parameter_name,
            new_value=param_update.new_value,
            db_session=db
        )

        return ConfigUpdateResponse(
            parameter_name=param_update.parameter_name,
            old_value=param_update.old_value,
            new_value=param_update.new_value,
            updated_at=datetime.now()
        )
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail={"error": "VALIDATION_ERROR", "message": str(e)}
        )

# Kill switch
@app.post("/api/v1/system/kill-switch", status_code=status.HTTP_200_OK)
async def activate_kill_switch(token: str = Depends(security)):
    """Emergency stop: Close all positions, disable trading."""
    verify_token(token)

    logger.critical("🔴 KILL SWITCH ACTIVATED")

    # Disable trading immediately
    global TRADING_ENABLED
    TRADING_ENABLED = False

    # Close all open positions at market price
    positions = position_manager.get_all_positions()
    closed_count = 0

    for symbol in positions.keys():
        try:
            await order_executor.close_position(symbol, reason="KILL_SWITCH")
            closed_count += 1
        except Exception as e:
            logger.error(f"Kill switch failed to close {symbol}: {e}")

    # Alert via Telegram
    await telegram.send_alert(
        f"🔴 KILL SWITCH ACTIVATED\n"
        f"Closed {closed_count}/{len(positions)} positions\n"
        f"Trading DISABLED"
    )

    # Log to compliance incidents
    await log_compliance_incident(
        incident_type="KILL_SWITCH_ACTIVATION",
        description="Manual kill switch activated",
        severity="CRITICAL"
    )

    return {
        "message": "Kill switch activated",
        "positions_closed": closed_count,
        "total_positions": len(positions),
        "trading_status": "DISABLED"
    }
```

**Rationale:** RESTful conventions provide predictable API structure, versioning allows future changes without breaking clients, domain-driven organization aligns with business logic.

---

### 4.2 Error Handling Standards
**Decision:** Structured HTTP Status Codes + Error Response Format

**Error Response Schema:**
```python
from pydantic import BaseModel
from datetime import datetime
from typing import Optional, Dict, Any

class ErrorResponse(BaseModel):
    """Standardized error response format."""
    error: ErrorDetail

class ErrorDetail(BaseModel):
    code: str                      # Machine-readable error code
    message: str                   # Human-readable message
    details: Optional[Dict[str, Any]] = None  # Additional context
    timestamp: datetime
    request_id: str                # For tracking and debugging

    class Config:
        schema_extra = {
            "example": {
                "error": {
                    "code": "INSUFFICIENT_MARGIN",
                    "message": "Cannot place order: margin available ₹4,500, required ₹6,000",
                    "details": {
                        "symbol": "RELIANCE",
                        "quantity": 50,
                        "required_margin": 6000,
                        "available_margin": 4500
                    },
                    "timestamp": "2026-03-06T10:45:23Z",
                    "request_id": "550e8400-e29b-41d4-a716-446655440000"
                }
            }
        }
```

**HTTP Status Code Standards:**
```python
# Success codes
200 OK                  # Successful GET, PATCH, general success
201 Created             # Successful POST (resource created)
204 No Content          # Successful DELETE

# Client error codes
400 Bad Request         # Validation errors, insufficient margin, confidence <70
401 Unauthorized        # Invalid JWT token
403 Forbidden           # Kill switch active, outside market hours, trading paused
404 Not Found           # Position not found, trade not found
409 Conflict            # Duplicate order, position already exists for symbol
422 Unprocessable       # Business logic validation failed (e.g., max positions reached)
429 Too Many Requests   # Rate limit exceeded (approaching 8 OPS)

# Server error codes
500 Internal Server     # Caught exceptions, database errors
503 Service Unavailable # WebSocket disconnected, broker API down

# Custom application errors
class ErrorCode(str, Enum):
    # Trading errors
    INSUFFICIENT_CONFIDENCE = "INSUFFICIENT_CONFIDENCE"
    INSUFFICIENT_MARGIN = "INSUFFICIENT_MARGIN"
    MAX_POSITIONS_REACHED = "MAX_POSITIONS_REACHED"
    DAILY_LOSS_LIMIT_EXCEEDED = "DAILY_LOSS_LIMIT_EXCEEDED"
    STOCK_ALLOCATION_EXCEEDED = "STOCK_ALLOCATION_EXCEEDED"

    # System errors
    WEBSOCKET_DISCONNECTED = "WEBSOCKET_DISCONNECTED"
    BROKER_API_ERROR = "BROKER_API_ERROR"
    KILL_SWITCH_ACTIVE = "KILL_SWITCH_ACTIVE"
    OUTSIDE_MARKET_HOURS = "OUTSIDE_MARKET_HOURS"

    # Configuration errors
    INVALID_PARAMETER_VALUE = "INVALID_PARAMETER_VALUE"
    PARAMETER_OUT_OF_RANGE = "PARAMETER_OUT_OF_RANGE"

    # Rate limiting
    OPS_LIMIT_APPROACHING = "OPS_LIMIT_APPROACHING"
    OPS_LIMIT_EXCEEDED = "OPS_LIMIT_EXCEEDED"
```

**Exception Handler:**
```python
from fastapi import Request, status
from fastapi.responses import JSONResponse
import uuid

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catch-all exception handler with structured response."""
    request_id = str(uuid.uuid4())

    # Log exception
    logger.error(
        f"Unhandled exception [{request_id}]: {exc}",
        exc_info=True,
        extra={
            "request_id": request_id,
            "path": request.url.path,
            "method": request.method
        }
    )

    # Return structured error
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred. Please contact support.",
                "details": {
                    "request_id": request_id,
                    "path": request.url.path
                },
                "timestamp": datetime.utcnow().isoformat(),
                "request_id": request_id
            }
        }
    )

# Custom business logic exceptions
class TradingException(Exception):
    """Base exception for trading-related errors."""
    def __init__(self, code: ErrorCode, message: str, details: dict = None):
        self.code = code
        self.message = message
        self.details = details or {}

@app.exception_handler(TradingException)
async def trading_exception_handler(request: Request, exc: TradingException):
    """Handle trading-specific exceptions."""
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "error": {
                "code": exc.code.value,
                "message": exc.message,
                "details": exc.details,
                "timestamp": datetime.utcnow().isoformat(),
                "request_id": str(uuid.uuid4())
            }
        }
    )
```

**Rationale:** Predictable error handling enables robust frontend error management, machine-readable error codes support automated error recovery, detailed context aids debugging without exposing sensitive internals.

---

## 5. Frontend Architecture

### 5.1 React State Management
**Decision:** React Context API + Custom Hooks (No Redux)

**Context Structure:**
```typescript
// contexts/TradingContext.tsx
import { createContext, useContext, useEffect, useState } from 'react';

interface Position {
  symbol: string;
  timeframe: string;
  entryPrice: number;
  currentPrice: number;
  quantity: number;
  slPrice: number;
  unrealizedPnl: number;
  direction: 'LONG' | 'SHORT';
}

interface TradingContextType {
  positions: Position[];
  totalPnl: number;
  isLoading: boolean;
  error: string | null;
  refreshPositions: () => Promise<void>;
}

const TradingContext = createContext<TradingContextType | undefined>(undefined);

export function TradingProvider({ children }: { children: React.ReactNode }) {
  const [positions, setPositions] = useState<Position[]>([]);
  const [totalPnl, setTotalPnl] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // WebSocket connection for real-time updates
  useEffect(() => {
    const ws = new WebSocket('ws://localhost:8000/api/v1/ws/positions');

    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);
      setPositions(data.positions);
      setTotalPnl(data.totalPnl);
    };

    ws.onerror = (error) => {
      console.error('WebSocket error:', error);
      setError('Real-time connection lost. Falling back to polling.');
      // Fallback to polling
      startPolling();
    };

    return () => ws.close();
  }, []);

  const refreshPositions = async () => {
    setIsLoading(true);
    try {
      const response = await fetch('/api/v1/positions');
      const data = await response.json();
      setPositions(data);
      setTotalPnl(data.reduce((sum, p) => sum + p.unrealizedPnl, 0));
    } catch (err) {
      setError('Failed to fetch positions');
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <TradingContext.Provider value={{
      positions,
      totalPnl,
      isLoading,
      error,
      refreshPositions
    }}>
      {children}
    </TradingContext.Provider>
  );
}

export const useTradingContext = () => {
  const context = useContext(TradingContext);
  if (!context) {
    throw new Error('useTradingContext must be used within TradingProvider');
  }
  return context;
};
```

**Custom Hooks:**
```typescript
// hooks/usePositions.ts
export function usePositions() {
  const { positions, refreshPositions } = useTradingContext();

  return {
    positions,
    refreshPositions,
    getPositionBySymbol: (symbol: string) =>
      positions.find(p => p.symbol === symbol),
    hasOpenPosition: (symbol: string) =>
      positions.some(p => p.symbol === symbol)
  };
}

// hooks/useConfig.ts
export function useConfig() {
  const [config, setConfig] = useState<SystemConfig | null>(null);

  const updateParam = async (paramName: string, newValue: any) => {
    const response = await fetch(`/api/v1/config`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ parameter_name: paramName, new_value: newValue })
    });

    if (!response.ok) {
      throw new Error('Failed to update parameter');
    }

    // Refresh config
    await fetchConfig();
  };

  return { config, updateParam };
}
```

**Rationale:** React Context API is sufficient for single-user dashboard (no complex state sharing needs), custom hooks provide clean abstraction and reusability, avoids Redux boilerplate for simpler codebase.

---

### 5.2 Component Organization
**Decision:** Feature-Based Structure + Shared Components

**Directory Structure:**
```
frontend/src/
├── components/
│   ├── shared/              # Reusable UI components
│   │   ├── Button.tsx       # shadcn/ui Button
│   │   ├── Card.tsx         # shadcn/ui Card
│   │   ├── Table.tsx        # shadcn/ui Table
│   │   ├── Badge.tsx        # Status badges
│   │   └── Alert.tsx        # Toast notifications
│   │
│   ├── positions/           # Position-related components
│   │   ├── PositionTable.tsx       # Main position list
│   │   ├── PositionCard.tsx        # Single position card
│   │   ├── PositionActions.tsx     # Close/modify actions
│   │   └── PnLDisplay.tsx          # P&L visualization
│   │
│   ├── trades/              # Trade history components
│   │   ├── TradeHistory.tsx        # Paginated trade list
│   │   ├── TradeFilters.tsx        # Date/symbol/PnL filters
│   │   ├── TradeStats.tsx          # Win rate, avg P&L stats
│   │   └── TradeDetailModal.tsx    # Confidence breakdown
│   │
│   ├── config/              # Configuration management
│   │   ├── ConfigPanel.tsx         # Main config UI
│   │   ├── ParamEditor.tsx         # Single param editor
│   │   ├── ParamCategory.tsx       # Category grouping
│   │   └── ValidationDisplay.tsx   # Min/max range display
│   │
│   ├── system/              # System status components
│   │   ├── SystemStatus.tsx        # Health indicators
│   │   ├── KillSwitch.tsx          # Emergency stop button
│   │   ├── WebSocketStatus.tsx     # Connection health
│   │   └── SessionIndicator.tsx    # Market session state
│   │
│   └── charts/              # Data visualization
│       ├── EquityCurve.tsx         # Cumulative P&L chart
│       ├── PnLChart.tsx            # Daily P&L bar chart
│       └── ConfidenceDistribution.tsx  # Histogram
│
├── pages/
│   ├── Dashboard.tsx        # Main trading dashboard
│   ├── TradeHistory.tsx     # Historical trades page
│   ├── Config.tsx           # Configuration management
│   ├── Backtest.tsx         # Backtesting UI
│   └── Login.tsx            # Simple JWT auth
│
├── contexts/
│   ├── TradingContext.tsx   # Position & P&L state
│   ├── ConfigContext.tsx    # System configuration
│   ├── SystemContext.tsx    # Session state, health
│   └── AlertContext.tsx     # Toast notifications
│
├── hooks/
│   ├── usePositions.ts      # Position management
│   ├── useTrades.ts         # Trade history
│   ├── useConfig.ts         # Config CRUD
│   ├── useWebSocket.ts      # WebSocket connection
│   └── useAuth.ts           # JWT authentication
│
├── lib/
│   ├── api.ts               # Axios API client
│   ├── types.ts             # TypeScript interfaces
│   ├── utils.ts             # Helper functions
│   └── constants.ts         # App constants
│
└── App.tsx                  # Root component with providers
```

**Rationale:** Feature-based organization scales well as features grow, shared components prevent duplication, clear separation between presentational (components) and logic (hooks/contexts).

---

## 6. Infrastructure & Operations

### 6.1 Logging Architecture
**Decision:** Structured JSON Logging + Separate Audit Trail

**Application Logging Configuration:**
```python
import logging
import json
from datetime import datetime
from pythonjsonlogger import jsonlogger

class CustomJsonFormatter(jsonlogger.JsonFormatter):
    """Custom JSON formatter with trading-specific fields."""

    def add_fields(self, log_record, record, message_dict):
        super().add_fields(log_record, record, message_dict)
        log_record['timestamp'] = datetime.utcnow().isoformat()
        log_record['level'] = record.levelname
        log_record['module'] = record.module

        # Add trading context if available
        if hasattr(record, 'symbol'):
            log_record['symbol'] = record.symbol
        if hasattr(record, 'timeframe'):
            log_record['timeframe'] = record.timeframe

# Configure root logger
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# JSON file handler
json_handler = logging.handlers.RotatingFileHandler(
    'logs/application.json.log',
    maxBytes=100*1024*1024,  # 100MB
    backupCount=7  # 7 days retention
)
json_handler.setFormatter(CustomJsonFormatter())
logger.addHandler(json_handler)

# Human-readable console handler (development)
console_handler = logging.StreamHandler()
console_handler.setFormatter(
    logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
)
logger.addHandler(console_handler)

# Usage
logger.info(
    "Pattern detected",
    extra={
        'symbol': 'RELIANCE',
        'timeframe': '15m',
        'pattern': 'Morning Star',
        'confidence': 85
    }
)
```

**Audit Trail Implementation:**
```python
# models/audit_log.py
class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True)
    event_type = Column(String(100), nullable=False, index=True)
    event_description = Column(Text, nullable=False)
    decision_reasoning = Column(Text)  # Why was this decision made?
    pattern_detected = Column(String(100))
    confidence_score = Column(Integer)
    all_dimension_scores = Column(JSON)  # 6-dimension breakdown
    trade_executed = Column(Boolean, default=False)
    symbol = Column(String(50), index=True)
    timeframe = Column(String(10))
    logged_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

# Audit logging function
async def audit_trade_decision(
    pattern: str,
    confidence: int,
    dimension_scores: dict,
    executed: bool,
    reasoning: str,
    symbol: str,
    timeframe: str
):
    """Immutable audit log entry for every trade decision."""
    await db.execute(
        insert(AuditLog).values(
            event_type="TRADE_DECISION",
            event_description=f"Pattern '{pattern}' detected on {symbol} {timeframe}",
            decision_reasoning=reasoning,
            pattern_detected=pattern,
            confidence_score=confidence,
            all_dimension_scores=dimension_scores,
            trade_executed=executed,
            symbol=symbol,
            timeframe=timeframe
        )
    )
    await db.commit()

# Example audit log entry
await audit_trade_decision(
    pattern="Morning Star",
    confidence=85,
    dimension_scores={
        "order_flow": 25,
        "ema": 20,
        "rsi": 13,
        "macd": 12,
        "sr_vwap": 10,
        "fii_dii": 5
    },
    executed=True,
    reasoning="All 6 dimensions favorable. OBI >0.3, EMA aligned, RSI optimal range 50-60.",
    symbol="RELIANCE",
    timeframe="15M"
)
```

**Log Retention Strategy:**
- **Application logs**: 7-day retention (JSON format), daily rotation at midnight
- **Audit trail**: 5-year retention in PostgreSQL (SEBI requirement)
  - 2 years: Hot storage (PostgreSQL)
  - 3 years: Cold storage (S3/equivalent archive)
- **Archive process**: Monthly job to move audit logs older than 2 years to S3

**Rationale:** JSON logs are machine-parseable for automated analysis, separate audit trail meets SEBI 5-year requirement with complete decision traceability, immutable INSERT-only audit table prevents tampering.

---

### 6.2 Environment Configuration
**Decision:** .env Files + Pydantic Settings

**Configuration Loading:**
```python
# config/settings.py
from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    """Type-safe application settings with environment validation."""

    # FYERS API
    fyers_app_id: str
    fyers_secret_key: str
    fyers_redirect_url: str = "http://localhost:8000/api/auth/fyers/callback"


    # Database
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "stock_automation"
    db_user: str
    db_password: str

    # Telegram
    telegram_bot_token: str
    telegram_chat_id: str

    # Discord (Optional)
    discord_webhook_url: Optional[str] = None

    # Application
    environment: str = "development"  # development, paper_trading, production
    log_level: str = "INFO"
    static_ip: str

    # JWT
    jwt_secret_key: str = "CHANGE_THIS_IN_PRODUCTION"
    jwt_algorithm: str = "HS256"
    jwt_expiration_hours: int = 24

    # System
    max_workers: int = 6
    ops_limit: int = 8  # SEBI <10 OPS, use 8 for safety buffer

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False

# Load settings (auto-reads from .env)
settings = Settings()

# Usage throughout application
DATABASE_URL = f"postgresql+asyncpg://{settings.db_user}:{settings.db_password}@{settings.db_host}:{settings.db_port}/{settings.db_name}"
```

**.env.example (Template):**
```bash
# FYERS API Configuration
FYERS_APP_ID=your_fyers_app_id_here
FYERS_SECRET_KEY=your_fyers_secret_key_here
FYERS_REDIRECT_URL=http://localhost:8000/api/auth/fyers/callback


# Database Configuration
DB_HOST=localhost
DB_PORT=5432
DB_NAME=stock_automation
DB_USER=trading_user
DB_PASSWORD=secure_password_here

# Telegram Configuration
TELEGRAM_BOT_TOKEN=your_telegram_bot_token_here
TELEGRAM_CHAT_ID=your_telegram_chat_id_here

# Discord Configuration (Optional)
DISCORD_WEBHOOK_URL=your_discord_webhook_url_here

# Application Configuration
ENVIRONMENT=development
LOG_LEVEL=INFO
STATIC_IP=your_static_ip_here

# JWT Configuration
JWT_SECRET_KEY=generate_random_secret_key_here
JWT_ALGORITHM=HS256
JWT_EXPIRATION_HOURS=24

# System Configuration
MAX_WORKERS=6
OPS_LIMIT=8
```

**.gitignore (CRITICAL):**
```
# Environment files (NEVER commit)
.env
.env.local
.env.production

# Credentials and secrets
*_credentials.json
*_secret_key*
*.pem
*.key

# Logs with potential sensitive data
logs/
*.log

# Database dumps
*.sql
*.dump
```

**Rationale:** .env files keep secrets out of version control, Pydantic provides type safety and validation, single source of truth for all environment-specific configuration, easy to switch between development/paper_trading/production environments.

---

### 6.3 CI/CD Pipeline
**Decision:** GitHub Actions for Automated Testing (Manual Deployment Initially)

**GitHub Actions Workflow:**
```yaml
# .github/workflows/test.yml
name: Test Suite

on:
  push:
    branches: [ main, develop ]
  pull_request:
    branches: [ main ]

jobs:
  backend-tests:
    runs-on: ubuntu-latest

    services:
      postgres:
        image: postgres:15
        env:
          POSTGRES_PASSWORD: test_password
          POSTGRES_DB: stock_automation_test
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5
        ports:
          - 5432:5432

    steps:
      - uses: actions/checkout@v3

      - name: Set up Python 3.11
        uses: actions/setup-python@v4
        with:
          python-version: '3.11'

      - name: Install TA-Lib dependencies
        run: |
          sudo apt-get update
          sudo apt-get install -y wget
          wget http://prdownloads.sourceforge.net/ta-lib/ta-lib-0.4.0-src.tar.gz
          tar -xzf ta-lib-0.4.0-src.tar.gz
          cd ta-lib/
          ./configure --prefix=/usr
          make
          sudo make install

      - name: Install Python dependencies
        run: |
          cd backend
          pip install --upgrade pip
          pip install -r requirements.txt
          pip install pytest pytest-asyncio pytest-cov

      - name: Run unit tests
        env:
          DB_HOST: localhost
          DB_PORT: 5432
          DB_NAME: stock_automation_test
          DB_USER: postgres
          DB_PASSWORD: test_password
        run: |
          cd backend
          pytest tests/ -v --cov=. --cov-report=xml

      - name: Run type checking
        run: |
          cd backend
          pip install mypy
          mypy --ignore-missing-imports .

      - name: Run linting
        run: |
          cd backend
          pip install ruff
          ruff check .

  frontend-tests:
    runs-on: ubuntu-latest

    steps:
      - uses: actions/checkout@v3

      - name: Set up Node.js
        uses: actions/setup-node@v3
        with:
          node-version: '18'

      - name: Install dependencies
        run: |
          cd frontend
          npm ci

      - name: Run type checking
        run: |
          cd frontend
          npm run type-check

      - name: Build frontend
        run: |
          cd frontend
          npm run build

      - name: Run tests (if any)
        run: |
          cd frontend
          # npm test (add when tests exist)
```

**Manual Deployment Process (First 3 Months):**
```bash
# deployment/deploy.sh
#!/bin/bash

set -e  # Exit on error

echo "🚀 Starting deployment to production..."

# 1. SSH into VPS
ssh trading@your-vps-ip << 'ENDSSH'
  cd /opt/stock_automation

  # 2. Pull latest code
  echo "📥 Pulling latest code from main branch..."
  git pull origin main

  # 3. Backup database
  echo "💾 Creating database backup..."
  pg_dump stock_automation > backups/backup_$(date +%Y%m%d_%H%M%S).sql
  gzip backups/backup_$(date +%Y%m%d_%H%M%S).sql

  # 4. Update backend dependencies
  echo "📦 Updating backend dependencies..."
  cd backend
  source venv/bin/activate
  pip install -r requirements.txt

  # 5. Run database migrations
  echo "🗄️ Running database migrations..."
  alembic upgrade head

  # 6. Build frontend
  echo "🎨 Building frontend..."
  cd ../frontend
  npm install
  npm run build

  # 7. Restart backend service
  echo "🔄 Restarting backend service..."
  sudo systemctl restart stock-automation

  # 8. Reload Nginx
  echo "🌐 Reloading Nginx..."
  sudo systemctl reload nginx

  # 9. Verify health
  echo "✅ Checking system health..."
  sleep 5
  curl -f http://localhost:8000/api/v1/system/status || echo "⚠️ Health check failed"

  echo "✅ Deployment complete!"
ENDSSH

echo "📊 Deployment finished. Monitor logs for any issues."
```

**Automated Deployment (Post-MVP):**
- Add GitHub Actions deployment workflow after 3 months of stable operation
- Requires SSH key setup, automated health checks, rollback capability
- Safety-first approach: Manual deployment ensures human verification before restart

**Rationale:** Automated testing catches regressions early, manual deployment for financial system ensures human oversight before restart during critical market hours, gradual automation after stability proven.

---

### 6.4 Monitoring & Alerting
**Decision:** Application-Level Metrics + Telegram Alerts (No Prometheus Initially)

**Metrics Tracking:**
```python
from dataclasses import dataclass
from datetime import datetime, timedelta
from collections import deque
from threading import Lock

@dataclass
class OPSTracker:
    """Rolling 1-second window OPS counter with hard-stop at 8 OPS."""

    def __init__(self, limit: int = 8):
        self.limit = limit
        self.orders = deque()  # Timestamps of orders placed
        self.lock = Lock()

    def can_place_order(self) -> tuple[bool, int]:
        """
        Check if order can be placed without exceeding OPS limit.
        Returns: (can_place, current_ops_count)
        """
        with self.lock:
            now = datetime.now()
            cutoff = now - timedelta(seconds=1)

            # Remove orders older than 1 second
            while self.orders and self.orders[0] < cutoff:
                self.orders.popleft()

            current_ops = len(self.orders)

            # Hard-stop at 8 OPS (2 OPS safety buffer below SEBI limit of 10)
            if current_ops >= self.limit:
                logger.critical(
                    f"🔴 OPS LIMIT REACHED: {current_ops} orders in last second "
                    f"(limit: {self.limit}). Order REJECTED."
                )
                return False, current_ops

            # Warning at 6 OPS (75% of limit)
            if current_ops >= self.limit * 0.75:
                logger.warning(
                    f"⚠️ OPS WARNING: {current_ops}/{self.limit} orders in last second"
                )

            return True, current_ops

    def record_order(self):
        """Record order placement timestamp."""
        with self.lock:
            self.orders.append(datetime.now())

# Global OPS tracker
ops_tracker = OPSTracker(limit=8)

# Usage in order placement
async def place_order(symbol: str, order_data: dict):
    """Place order with OPS rate limiting."""
    can_place, current_ops = ops_tracker.can_place_order()

    if not can_place:
        # Log compliance incident
        await log_compliance_incident(
            incident_type="OPS_LIMIT_EXCEEDED",
            description=f"Order rejected: {current_ops} OPS in last second",
            severity="CRITICAL",
            details={"symbol": symbol, "current_ops": current_ops, "limit": 8}
        )

        # Alert immediately
        await telegram.send_alert(
            f"🔴 CRITICAL: OPS limit reached ({current_ops}/8)\n"
            f"Order for {symbol} REJECTED\n"
            f"Trading paused for 1 second."
        )

        raise TradingException(
            code=ErrorCode.OPS_LIMIT_EXCEEDED,
            message=f"Order rejected: OPS limit reached ({current_ops}/8)",
            details={"symbol": symbol, "current_ops": current_ops}
        )

    # Place order
    order_id = await broker_api.place_order(order_data)

    # Record order placement
    ops_tracker.record_order()

    return order_id
```

**Application Metrics Collection:**
```python
class MetricsCollector:
    """In-memory metrics collection (sufficient for single-user system)."""

    def __init__(self):
        self.websocket_uptime = {}  # {ws_name: uptime_percentage}
        self.api_latencies = []     # Recent API call latencies
        self.pattern_detection_times = []  # Processing times
        self.confidence_scores = []  # Recent confidence scores
        self.daily_ops_count = 0
        self.daily_ops_max = 0

    def record_api_latency(self, endpoint: str, latency_ms: float):
        """Track FYERS API latency."""
        self.api_latencies.append({
            'endpoint': endpoint,
            'latency_ms': latency_ms,
            'timestamp': datetime.now()
        })

        # Keep last 1000 entries
        if len(self.api_latencies) > 1000:
            self.api_latencies = self.api_latencies[-1000:]

        # Alert if latency >1000ms
        if latency_ms > 1000:
            logger.warning(f"High API latency: {endpoint} took {latency_ms}ms")

    def get_metrics_summary(self) -> dict:
        """Get current metrics snapshot for dashboard."""
        recent_latencies = [m['latency_ms'] for m in self.api_latencies[-100:]]

        return {
            'websocket_uptime': self.websocket_uptime,
            'api_latency_avg': sum(recent_latencies) / len(recent_latencies) if recent_latencies else 0,
            'api_latency_p95': sorted(recent_latencies)[int(len(recent_latencies) * 0.95)] if recent_latencies else 0,
            'daily_ops_count': self.daily_ops_count,
            'daily_ops_max': self.daily_ops_max,
            'ops_utilization_pct': (self.daily_ops_max / 8) * 100
        }

metrics = MetricsCollector()
```

**Telegram Alert System:**
```python
from telegram import Bot
from telegram.error import TelegramError

class TelegramAlerter:
    """Telegram bot for real-time alerts."""

    def __init__(self, bot_token: str, chat_id: str):
        self.bot = Bot(token=bot_token)
        self.chat_id = chat_id

    async def send_trade_alert(self, trade_data: dict):
        """Alert on trade execution/skip."""
        message = (
            f"{'✅' if trade_data['executed'] else '⏭️'} "
            f"{trade_data['action']} {trade_data['symbol']} {trade_data['timeframe']}\n"
            f"Pattern: {trade_data['pattern']}\n"
            f"Confidence: {trade_data['confidence']}/100\n"
            f"Entry: ₹{trade_data['entry_price']}\n"
            f"SL: ₹{trade_data['sl_price']}\n"
            f"Target: ₹{trade_data['target_price']}\n"
            f"Risk: ₹{trade_data['risk_amount']}\n"
            f"{'Executed' if trade_data['executed'] else f'Skipped: {trade_data[\"skip_reason\"]}'}"
        )
        await self._send(message)

    async def send_daily_summary(self, summary: dict):
        """Send end-of-day P&L summary."""
        message = (
            f"📊 Daily Summary - {summary['date']}\n\n"
            f"Total Trades: {summary['total_trades']}\n"
            f"Winners: {summary['winners']} ({summary['win_rate']}%)\n"
            f"Losers: {summary['losers']}\n"
            f"Total P&L: ₹{summary['total_pnl']:,.2f}\n"
            f"Best Trade: ₹{summary['best_trade']:,.2f}\n"
            f"Worst Trade: ₹{summary['worst_trade']:,.2f}\n"
            f"Avg P&L: ₹{summary['avg_pnl']:,.2f}\n\n"
            f"OPS Peak: {summary['ops_peak']}/8\n"
            f"Max DD: {summary['max_drawdown_pct']}%"
        )
        await self._send(message)

    async def send_alert(self, message: str):
        """Send critical alert (errors, kill switch, WebSocket down)."""
        await self._send(f"🔴 ALERT:\n{message}")

    async def send_warning(self, message: str):
        """Send warning (approaching limits, degraded performance)."""
        await self._send(f"⚠️ WARNING:\n{message}")

    async def _send(self, message: str):
        """Internal send with error handling."""
        try:
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode='HTML'
            )
        except TelegramError as e:
            logger.error(f"Failed to send Telegram message: {e}")

telegram = TelegramAlerter(
    bot_token=settings.telegram_bot_token,
    chat_id=settings.telegram_chat_id
)
```

**Alert Priorities:**
```python
# CRITICAL (Immediate attention required)
# - Kill switch activated
# - OPS limit exceeded (8 OPS reached)
# - WebSocket disconnected >10s
# - Daily loss limit approaching (2.5%)
# - Broker API failures (3 consecutive)
# - System crash/restart

# WARNING (Monitor closely)
# - OPS approaching limit (6+ orders in 1 second)
# - High API latency (>1000ms)
# - WebSocket reconnection
# - Partial profit not triggered (stuck position)
# - Configuration parameter changed

# INFO (Routine notifications)
# - Trade executed/skipped with reasoning
# - Daily P&L summary (3:30 PM)
# - Pre-market setup complete (9:00 AM)
# - Watchlist generated
# - Daily backup completed
```

**Rationale:** Telegram provides immediate actionable alerts to mobile device, application-level metrics sufficient for single-user system without Prometheus overhead, 8 OPS hard-stop with rolling 1-second window provides 2 OPS safety buffer below SEBI limit, detailed tracking enables post-analysis of system performance.

---

### 6.5 Backup & Disaster Recovery
**Decision:** Daily PostgreSQL Backups + Manual Recovery Testing

**Automated Backup Script:**
```bash
#!/bin/bash
# backup/daily_backup.sh

# Configuration
DB_NAME="stock_automation"
DB_USER="trading_user"
BACKUP_DIR="/opt/stock_automation/backups"
S3_BUCKET="s3://your-backup-bucket/stock-automation"
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="backup_${DATE}.sql"

echo "[$(date)] Starting database backup..."

# 1. Create backup directory if not exists
mkdir -p $BACKUP_DIR

# 2. PostgreSQL dump (using pg_dump)
pg_dump -U $DB_USER -h localhost -F c -b -v -f $BACKUP_DIR/$BACKUP_FILE $DB_NAME

if [ $? -eq 0 ]; then
    echo "[$(date)] Database backup successful: $BACKUP_FILE"
else
    echo "[$(date)] ERROR: Database backup failed!"
    # Send Telegram alert
    curl -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
         -d "chat_id=${TELEGRAM_CHAT_ID}" \
         -d "text=🔴 CRITICAL: Daily database backup FAILED!"
    exit 1
fi

# 3. Compress backup
gzip $BACKUP_DIR/$BACKUP_FILE
echo "[$(date)] Backup compressed: ${BACKUP_FILE}.gz"

# 4. Upload to S3 (encrypted)
aws s3 cp $BACKUP_DIR/${BACKUP_FILE}.gz $S3_BUCKET/backups/ \
    --storage-class STANDARD_IA \
    --sse AES256

if [ $? -eq 0 ]; then
    echo "[$(date)] Backup uploaded to S3"
else
    echo "[$(date)] WARNING: S3 upload failed, backup remains local"
fi

# 5. Delete local backups older than 7 days
find $BACKUP_DIR -name "backup_*.sql.gz" -mtime +7 -delete
echo "[$(date)] Removed local backups older than 7 days"

# 6. Verify backup integrity
gunzip -t $BACKUP_DIR/${BACKUP_FILE}.gz
if [ $? -eq 0 ]; then
    echo "[$(date)] Backup integrity verified"
else
    echo "[$(date)] ERROR: Backup integrity check failed!"
    # Send Telegram alert
    curl -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
         -d "chat_id=${TELEGRAM_CHAT_ID}" \
         -d "text=🔴 CRITICAL: Backup integrity check FAILED!"
fi

echo "[$(date)] Backup complete: ${BACKUP_FILE}.gz"
```

**Cron Job Setup:**
```bash
# Run daily backup at 11:00 PM IST (after market close + post-market analysis)
0 23 * * * /opt/stock_automation/backup/daily_backup.sh >> /opt/stock_automation/logs/backup.log 2>&1
```

**Disaster Recovery Procedure:**
```bash
#!/bin/bash
# backup/restore.sh

# Usage: ./restore.sh backup_20260306_230000.sql.gz

BACKUP_FILE=$1
DB_NAME="stock_automation"
DB_USER="trading_user"

if [ -z "$BACKUP_FILE" ]; then
    echo "Usage: ./restore.sh <backup_file.sql.gz>"
    exit 1
fi

echo "⚠️ WARNING: This will restore database from backup: $BACKUP_FILE"
echo "Current database will be dropped and recreated."
read -p "Continue? (yes/no): " confirm

if [ "$confirm" != "yes" ]; then
    echo "Restore cancelled."
    exit 0
fi

# 1. Stop trading system
echo "Stopping trading system..."
sudo systemctl stop stock-automation

# 2. Decompress backup
gunzip -c $BACKUP_FILE > /tmp/restore.sql

# 3. Drop existing database (DESTRUCTIVE)
echo "Dropping existing database..."
psql -U postgres -c "DROP DATABASE IF EXISTS $DB_NAME;"

# 4. Create fresh database
echo "Creating fresh database..."
psql -U postgres -c "CREATE DATABASE $DB_NAME;"
psql -U postgres -c "GRANT ALL PRIVILEGES ON DATABASE $DB_NAME TO $DB_USER;"

# 5. Restore from backup
echo "Restoring from backup..."
pg_restore -U $DB_USER -d $DB_NAME -v /tmp/restore.sql

if [ $? -eq 0 ]; then
    echo "✅ Database restored successfully"
else
    echo "🔴 ERROR: Database restore failed!"
    exit 1
fi

# 6. Verify restoration
TRADE_COUNT=$(psql -U $DB_USER -d $DB_NAME -tAc "SELECT COUNT(*) FROM trades;")
echo "Restored $TRADE_COUNT trades from backup"

# 7. Cleanup
rm /tmp/restore.sql

# 8. Start trading system
echo "Starting trading system..."
sudo systemctl start stock-automation

echo "✅ Disaster recovery complete"
```

**Quarterly Recovery Testing:**
```bash
#!/bin/bash
# backup/test_restore.sh
# Run quarterly to verify backup/restore works

TEST_DB="stock_automation_test_restore"

echo "🧪 Testing backup/restore procedure (non-destructive)..."

# 1. Get latest backup
LATEST_BACKUP=$(ls -t backups/*.sql.gz | head -1)
echo "Testing with backup: $LATEST_BACKUP"

# 2. Create test database
psql -U postgres -c "DROP DATABASE IF EXISTS $TEST_DB;"
psql -U postgres -c "CREATE DATABASE $TEST_DB;"

# 3. Restore to test database
gunzip -c $LATEST_BACKUP > /tmp/test_restore.sql
pg_restore -U trading_user -d $TEST_DB -v /tmp/test_restore.sql

# 4. Verify data integrity
TRADE_COUNT=$(psql -U trading_user -d $TEST_DB -tAc "SELECT COUNT(*) FROM trades;")
POSITION_COUNT=$(psql -U trading_user -d $TEST_DB -tAc "SELECT COUNT(*) FROM positions;")

echo "✅ Test restore successful:"
echo "  - Trades: $TRADE_COUNT"
echo "  - Positions: $POSITION_COUNT"

# 5. Cleanup
psql -U postgres -c "DROP DATABASE $TEST_DB;"
rm /tmp/test_restore.sql

echo "✅ Backup/restore test complete"
```

**Retention Policy:**
- **Local backups**: 7 days retention (daily rotation)
- **S3 backups**: 90 days retention (AWS Lifecycle policy)
- **Audit logs**: 5 years retention (2yr PostgreSQL + 3yr S3 archive)
- **Compliance requirement**: SEBI mandates 5-year audit trail, backups ensure recoverability

**Rationale:** SEBI requires 5-year audit trail; daily backups provide disaster recovery capability with RPO (Recovery Point Objective) of 24 hours, quarterly testing validates restore process works, S3 provides offsite backup for catastrophic VPS failure.

---

### 6.6 Security Implementations

**6.6.1 Credential Encryption:**
```python
from cryptography.fernet import Fernet
import base64
from typing import Optional

class CredentialManager:
    """Encrypt/decrypt broker credentials using Fernet symmetric encryption."""

    def __init__(self, encryption_key: str):
        """
        Initialize with encryption key from environment variable.
        Key must be Fernet-compatible (base64-encoded 32-byte key).
        """
        self.cipher = Fernet(encryption_key.encode())

    def encrypt_credential(self, plaintext: str) -> str:
        """Encrypt credential before storing in database."""
        encrypted = self.cipher.encrypt(plaintext.encode())
        return base64.b64encode(encrypted).decode()

    def decrypt_credential(self, encrypted: str) -> str:
        """Decrypt credential when loading from database."""
        decoded = base64.b64decode(encrypted.encode())
        decrypted = self.cipher.decrypt(decoded)
        return decrypted.decode()

# Generate encryption key (ONE-TIME SETUP)
def generate_encryption_key() -> str:
    """Generate new Fernet key. SAVE TO .env FILE."""
    return Fernet.generate_key().decode()

# Usage
credential_manager = CredentialManager(
    encryption_key=settings.encryption_key  # From .env
)

# Encrypt before storing
encrypted_api_key = credential_manager.encrypt_credential(fyers_api_key)
await db.execute(
    insert(Credentials).values(
        broker="FYERS",
        api_key=encrypted_api_key,  # Stored encrypted
        encrypted=True
    )
)

# Decrypt when loading
credentials = await db.query(Credentials).filter_by(broker="FYERS").first()
decrypted_api_key = credential_manager.decrypt_credential(credentials.api_key)

# Use decrypted credentials for broker API
fyers = fyersModel.FyersModel(client_id=decrypted_api_key, ...)
```

**6.6.2 Dashboard Authentication:**
```python
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from datetime import datetime, timedelta
from passlib.context import CryptContext

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# JWT configuration
SECRET_KEY = settings.jwt_secret_key  # From .env
ALGORITHM = "HS256"
EXPIRATION_HOURS = 24

def create_access_token(data: dict) -> str:
    """Generate JWT token for dashboard authentication."""
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(hours=EXPIRATION_HOURS)
    to_encode.update({"exp": expire})

    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    """Verify JWT token from Authorization header."""
    try:
        payload = jwt.decode(
            credentials.credentials,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )
        username: str = payload.get("sub")
        if username is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication credentials"
            )
        return username
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token"
        )

# Login endpoint (single user: Amit)
@app.post("/api/v1/auth/login")
async def login(credentials: LoginRequest):
    """Simple login for single-user system."""
    # Hard-coded user (or load from database)
    VALID_USERNAME = "amit"
    VALID_PASSWORD_HASH = "$2b$12$..."  # bcrypt hash of password

    if credentials.username != VALID_USERNAME:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password"
        )

    if not pwd_context.verify(credentials.password, VALID_PASSWORD_HASH):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password"
        )

    # Generate JWT token
    access_token = create_access_token(data={"sub": credentials.username})

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": EXPIRATION_HOURS * 3600  # seconds
    }

# Protected endpoint example
@app.get("/api/v1/positions")
async def get_positions(username: str = Depends(verify_token)):
    """Get positions (requires authentication)."""
    # username from token verification
    return await position_manager.get_all_positions()
```

**6.6.3 Rate Limiting (8 OPS Hard-Stop):**
```python
# Already covered in Decision 6.4 Monitoring & Alerting
# See OPSTracker class implementation above

# Key points:
# - Rolling 1-second window counter
# - Hard-stop at 8 OPS (2 OPS safety buffer below SEBI limit of 10)
# - Warning at 6 OPS (75% of limit)
# - Compliance incident logging on rejection
# - Immediate Telegram alert on limit reached
```

**Rationale:** Fernet encryption protects credentials at rest (SEBI compliance), simple JWT auth sufficient for single-user dashboard (no OAuth complexity needed), 8 OPS hard-stop with rolling window provides safety buffer below SEBI 10 OPS limit while preventing accidental violations.

---

### 6.7 Testing Strategy
**Decision:** Multi-Layer Testing (Unit + Integration + Frozen Backtesting)

**Unit Testing (pytest):**
```python
# tests/test_pattern_detection.py
import pytest
from decimal import Decimal
from datetime import datetime
from core.pattern_detection import PatternDetector

@pytest.fixture
def morning_star_candles():
    """Fixture: Textbook Morning Star pattern."""
    return [
        # Strong red candle
        {"open": Decimal("100"), "high": Decimal("102"), "low": Decimal("95"), "close": Decimal("96")},
        # Doji
        {"open": Decimal("95"), "high": Decimal("96"), "low": Decimal("94"), "close": Decimal("94.5")},
        # Strong green candle
        {"open": Decimal("95"), "high": Decimal("103"), "low": Decimal("95"), "close": Decimal("102")}
    ]

def test_morning_star_detection(morning_star_candles):
    """Test Morning Star pattern detection."""
    detector = PatternDetector()
    patterns = detector.detect_patterns(morning_star_candles, timeframe="15M")

    assert len(patterns) == 1
    assert patterns[0].name == "Morning Star"
    assert patterns[0].base_modifier == 12
    assert patterns[0].direction == "LONG"

def test_confidence_scoring():
    """Test 6-dimension confidence scoring."""
    from core.confidence import ConfidenceEngine

    engine = ConfidenceEngine()
    score = engine.calculate_confidence(
        order_flow_obi=0.35,  # Strong buyer dominance
        ema_alignment=True,   # Price > EMA_9 > EMA_20
        rsi_value=55,         # Optimal range
        macd_histogram=0.5,   # Positive and expanding
        sr_zone_distance=0.05,  # Near S/R zone
        fii_dii_bias="BULLISH"
    )

    assert score >= 70  # Should pass confidence threshold
    assert score <= 100

def test_risk_calculation():
    """Test position sizing calculation."""
    from core.risk_manager import RiskManager

    rm = RiskManager(capital=500000, risk_per_trade_pct=0.01)

    quantity = rm.calculate_position_size(
        entry_price=Decimal("100"),
        sl_price=Decimal("98"),
        symbol="RELIANCE"
    )

    # Risk = 500000 * 0.01 = 5000
    # SL distance = 100 - 98 = 2
    # Quantity = 5000 / 2 = 2500 shares
    assert quantity == 2500

@pytest.mark.asyncio
async def test_ops_rate_limiting():
    """Test OPS tracker hard-stop at 8 orders."""
    from core.ops_tracker import OPSTracker

    tracker = OPSTracker(limit=8)

    # Place 8 orders rapidly
    for i in range(8):
        can_place, count = tracker.can_place_order()
        assert can_place is True
        tracker.record_order()

    # 9th order should be rejected
    can_place, count = tracker.can_place_order()
    assert can_place is False
    assert count == 8
```

**Integration Testing (WebSocket mocking):**
```python
# tests/test_websocket_integration.py
import pytest
import asyncio
from unittest.mock import AsyncMock, patch

@pytest.mark.asyncio
async def test_websocket_reconnection():
    """Test WebSocket auto-reconnect on disconnection."""
    from websockets.ws_manager import WebSocketManager

    ws_manager = WebSocketManager()

    # Mock FYERS WebSocket
    with patch('fyers_apiv3.fyersModel.FyersDataSocket') as mock_ws:
        mock_ws_instance = mock_ws.return_value
        mock_ws_instance.is_connected.side_effect = [True, True, False]  # Disconnect after 2 iterations

        # Trigger reconnection
        reconnect_called = False
        async def mock_reconnect(*args):
            nonlocal reconnect_called
            reconnect_called = True

        ws_manager.handle_reconnect = mock_reconnect

        # Should trigger reconnection logic
        await ws_manager.connect_market_data(["NSE:RELIANCE-EQ"])

        assert reconnect_called is True

@pytest.mark.asyncio
async def test_position_sync_with_broker():
    """Test position reconciliation with broker API after crash."""
    from core.position_manager import PositionManager

    pm = PositionManager(db_session=mock_db)

    # Mock broker API response
    broker_positions = {
        "RELIANCE": {"ltp": 2500, "quantity": 100},
        "TCS": {"ltp": 3500, "quantity": 50}
    }

    with patch.object(pm, 'get_broker_positions', return_value=broker_positions):
        await pm.recover_positions_from_db()

        # Verify positions loaded
        assert "RELIANCE" in pm.positions
        assert pm.positions["RELIANCE"].current_price == Decimal("2500")
```

**Frozen Backtesting (Production Logic Validation):**
```python
# backtesting/frozen_backtest.py
class FrozenBacktestEngine:
    """
    Run production trading logic on historical data with zero lookahead bias.

    Key principle: Use EXACT same code path as production.
    """

    def __init__(self):
        # Use SAME pattern detector, confidence scorer, risk manager as production
        self.pattern_detector = PatternDetector()  # Production class
        self.confidence_engine = ConfidenceEngine()  # Production class
        self.risk_manager = RiskManager(capital=500000)  # Production class

    async def run_backtest(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
        timeframe: str
    ):
        """
        Run backtest with strict no-lookahead enforcement.
        """
        # Fetch historical data
        candles = await self.load_historical_candles(symbol, start_date, end_date, timeframe)

        trades = []
        for i in range(len(candles)):
            # CRITICAL: Only use data up to current candle (no peeking ahead)
            available_candles = candles[:i+1]

            # Run PRODUCTION pattern detection
            patterns = self.pattern_detector.detect_patterns(available_candles, timeframe)

            if patterns:
                # Run PRODUCTION confidence scoring
                confidence = self.confidence_engine.calculate_confidence(
                    # Use only available data at this point in time
                    order_flow_obi=self.mock_obi(available_candles),
                    ema_alignment=self.calculate_ema_alignment(available_candles),
                    rsi_value=self.calculate_rsi(available_candles),
                    macd_histogram=self.calculate_macd(available_candles),
                    sr_zone_distance=self.calculate_sr_distance(available_candles),
                    fii_dii_bias="NEUTRAL"  # Mock or fetch historical FII/DII
                )

                if confidence >= 70:
                    # Simulate trade with PRODUCTION risk management
                    trade = self.simulate_trade(
                        patterns[0],
                        available_candles,
                        confidence
                    )
                    trades.append(trade)

        # Calculate metrics
        return self.calculate_backtest_metrics(trades)
```

**Testing Philosophy:**
- **Unit tests**: Fast, isolated, test individual components (patterns, confidence, risk calculations)
- **Integration tests**: Test component interactions (WebSocket → pattern detection → order placement)
- **Frozen backtesting**: Validate full system logic on historical data (no lookahead bias)
- **Paper trading**: Final validation with real market data before live capital (2-3 months minimum)

**Rationale:** Multi-layer testing catches different types of issues (logic errors, integration bugs, strategy validation), frozen backtesting ensures no lookahead bias (critical for algorithmic trading validation), paper trading validates full system with real market conditions before risking capital.

---

## Decision Impact Summary

### Implementation Sequence (Priority Order):

1. **Foundation Layer (Week 1-2)**:
   - Database schema setup (PostgreSQL + SQLAlchemy)
   - Environment configuration (.env + Pydantic Settings)
   - Logging infrastructure (JSON logs + audit trail)
   - Basic authentication (JWT)

2. **Core Trading Engine (Week 3-8)**:
   - WebSocket architecture (3 concurrent connections)
   - Multi-timeframe coordination (thread-per-timeframe + lock)
   - Pattern detection integration (TA-Lib)
   - Confidence scoring (6 dimensions)
   - Position tracking (in-memory + write-through)

3. **Risk & Compliance (Week 9-10)**:
   - OPS rate limiting (8 OPS hard-stop with rolling window)
   - Risk management (position sizing, SL, trailing)
   - Session state machine (market hours enforcement)
   - Credential encryption (Fernet)

4. **Dashboard (Week 11-12)**:
   - FastAPI REST API
   - React frontend with shadcn/ui
   - Real-time WebSocket updates
   - Configuration management UI

5. **Operations (Week 13-14)**:
   - Backup automation (daily PostgreSQL dumps)
   - Monitoring & alerts (Telegram integration)
   - Testing infrastructure (pytest, frozen backtesting)
   - Deployment scripts (manual initially)

6. **Paper Trading Validation (2-3 months)**:
   - Run system with paper trading mode
   - Validate all 5 success criteria
   - Tune parameters based on real market conditions
   - Gradual capital deployment after validation

### Cross-Component Dependencies:

```
Database Schema (Foundation)
    ↓
Position Tracking + Config Management (depends on DB)
    ↓
WebSocket Architecture (depends on position tracking)
    ↓
Pattern Detection + Confidence Scoring (depends on WebSocket data)
    ↓
Order Execution (depends on confidence + OPS limiting)
    ↓
Dashboard (depends on API + position tracking)
    ↓
Testing + Validation (depends on full system)
```

### Technology Versions (Verified Current as of 2026-03-06):
- Python: 3.11+
- PostgreSQL: 15+
- SQLAlchemy: 2.0+
- FastAPI: 0.109+
- React: 18+
- shadcn/ui: Latest (Tailwind CSS 3.x + Radix UI)

All architectural decisions documented above are implementation-ready and aligned with the PRD requirements.

---

## Implementation Patterns & Consistency Rules

_This section defines concrete patterns to prevent conflicts when multiple AI agents implement the system. Each pattern includes examples and anti-patterns._

### 1. Database Naming Conventions

**Pattern:**
- Table names: `snake_case`, plural (e.g., `trades`, `confidence_scores`, `fii_dii_data`)
- Column names: `snake_case` (e.g., `entry_price`, `stop_loss`, `created_at`)
- Foreign keys: `{referenced_table_singular}_id` (e.g., `trade_id`, `user_id`)
- Timestamps: `created_at`, `updated_at` (not `createdAt`, `date_created`)
- Boolean columns: `is_{property}` or `has_{property}` (e.g., `is_active`, `has_stop_loss`)

**Example:**
```sql
CREATE TABLE trades (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    symbol VARCHAR(20) NOT NULL,
    entry_price DECIMAL(10, 2) NOT NULL,
    stop_loss DECIMAL(10, 2) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE TABLE confidence_scores (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    trade_id UUID REFERENCES trades(id) ON DELETE CASCADE,
    order_flow_score INTEGER NOT NULL,
    ema_score INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```

**Anti-patterns to avoid:**
```sql
-- ❌ Wrong: singular table name, camelCase
CREATE TABLE Trade (
    entryPrice DECIMAL(10, 2)
);

-- ❌ Wrong: inconsistent timestamp naming
CREATE TABLE trades (
    date_created TIMESTAMP,
    modifiedAt TIMESTAMP
);
```

---

### 2. API Naming Conventions

**Pattern:**
- Endpoints: `/api/v1/{resource}` (plural, kebab-case if multi-word)
- RESTful verbs: GET (list/retrieve), POST (create), PUT/PATCH (update), DELETE (delete)
- Query params: `snake_case` (e.g., `?start_date=2024-01-01&symbol=RELIANCE`)
- JSON fields: `snake_case` (matching database columns)

**Example:**
```python
# FastAPI routes
@router.get("/api/v1/trades")
async def list_trades(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    symbol: Optional[str] = None
) -> List[TradeResponse]:
    """List trades with optional filters."""
    pass

@router.post("/api/v1/trades")
async def create_trade(trade: TradeCreate) -> TradeResponse:
    """Create a new trade."""
    pass

@router.get("/api/v1/trades/{trade_id}")
async def get_trade(trade_id: UUID) -> TradeResponse:
    """Retrieve a single trade."""
    pass

# Pydantic schemas (snake_case fields)
class TradeResponse(BaseModel):
    id: UUID
    symbol: str
    entry_price: Decimal
    stop_loss: Decimal
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True
```

**Anti-patterns to avoid:**
```python
# ❌ Wrong: camelCase endpoints, inconsistent naming
@router.get("/api/v1/getTrades")  # Should be GET /api/v1/trades
@router.post("/api/v1/trade/create")  # Should be POST /api/v1/trades

# ❌ Wrong: camelCase JSON fields
class TradeResponse(BaseModel):
    entryPrice: Decimal  # Should be entry_price
    stopLoss: Decimal    # Should be stop_loss
```

---

### 3. Python Code Naming Conventions

**Pattern (PEP 8 compliance):**
- Functions/methods: `snake_case` (e.g., `calculate_confidence_score`)
- Classes: `PascalCase` (e.g., `TradeManager`, `OPSTracker`)
- Constants: `UPPER_SNAKE_CASE` (e.g., `MAX_OPEN_POSITIONS`, `DEFAULT_RISK_PCT`)
- Private methods: `_snake_case` (e.g., `_validate_trade`)
- Modules: `snake_case` (e.g., `trade_manager.py`, `confidence_engine.py`)

**Example:**
```python
# Constants
MAX_OPEN_POSITIONS = 3
DEFAULT_RISK_PCT = 0.01
SEBI_OPS_LIMIT = 10

# Class
class TradeManager:
    """Manages trade lifecycle and position tracking."""

    def __init__(self, db_session: Session):
        self.db = db_session
        self._position_cache = {}

    def calculate_position_size(self, risk_amount: float, sl_distance: float) -> int:
        """Calculate position size based on risk and SL distance."""
        if sl_distance <= 0:
            raise ValueError("SL distance must be positive")
        return int(risk_amount / sl_distance)

    def _validate_trade(self, trade: Trade) -> bool:
        """Private method to validate trade constraints."""
        return trade.stop_loss is not None and trade.entry_price > 0
```

**Anti-patterns to avoid:**
```python
# ❌ Wrong: camelCase functions, lowercase class
def calculatePositionSize():  # Should be calculate_position_size
    pass

class tradeManager:  # Should be TradeManager
    pass

# ❌ Wrong: lowercase constants
max_open_positions = 3  # Should be MAX_OPEN_POSITIONS
```

---

### 4. TypeScript/React Naming Conventions

**Pattern:**
- React components: `PascalCase` (e.g., `TradeList`, `ConfidenceScoreCard`)
- Component files: `PascalCase.tsx` (e.g., `TradeList.tsx`, `ConfidenceScoreCard.tsx`)
- Hooks: `use{Name}` (e.g., `useTradeData`, `useWebSocket`)
- Variables/functions: `camelCase` (e.g., `tradeData`, `fetchTrades`)
- Constants: `UPPER_SNAKE_CASE` (e.g., `API_BASE_URL`, `WS_RECONNECT_DELAY`)
- Types/interfaces: `PascalCase` (e.g., `Trade`, `ConfidenceScore`)

**Example:**
```typescript
// src/types/trade.ts
export interface Trade {
  id: string;
  symbol: string;
  entryPrice: number;
  stopLoss: number;
  isActive: boolean;
  createdAt: string;
}

// src/hooks/useTradeData.ts
export const useTradeData = (filters?: TradeFilters) => {
  const [tradeData, setTradeData] = useState<Trade[]>([]);
  const [isLoading, setIsLoading] = useState(false);

  const fetchTrades = async () => {
    setIsLoading(true);
    const response = await fetch(`${API_BASE_URL}/trades`);
    const data = await response.json();
    setTradeData(data);
    setIsLoading(false);
  };

  return { tradeData, isLoading, fetchTrades };
};

// src/components/TradeList.tsx
export const TradeList: React.FC = () => {
  const { tradeData, isLoading, fetchTrades } = useTradeData();

  if (isLoading) {
    return <LoadingSpinner />;
  }

  return (
    <div className="trade-list">
      {tradeData.map(trade => (
        <TradeCard key={trade.id} trade={trade} />
      ))}
    </div>
  );
};
```

**Anti-patterns to avoid:**
```typescript
// ❌ Wrong: snake_case components, lowercase filenames
export const trade_list = () => {};  // Should be TradeList
// File: trade_list.tsx  // Should be TradeList.tsx

// ❌ Wrong: snake_case variables in TypeScript
const trade_data = [];  // Should be tradeData
const is_loading = false;  // Should be isLoading
```

---

### 5. Backend Project Structure

**Pattern:**
```
backend/
├── api/
│   ├── routes/
│   │   ├── trades.py          # Trade endpoints
│   │   ├── config.py          # Configuration endpoints
│   │   └── positions.py       # Position endpoints
│   └── dependencies.py        # FastAPI dependencies
├── core/
│   ├── trade_manager.py       # Business logic
│   ├── confidence_engine.py   # Confidence scoring
│   ├── pattern_detector.py    # Pattern detection
│   └── risk_manager.py        # Risk management
├── models/
│   ├── trade.py               # SQLAlchemy Trade model
│   ├── position.py            # SQLAlchemy Position model
│   └── config.py              # SQLAlchemy Config model
├── schemas/
│   ├── trade.py               # Pydantic TradeCreate/TradeResponse
│   ├── position.py            # Pydantic position schemas
│   └── config.py              # Pydantic config schemas
├── services/
│   ├── broker_api.py          # FYERS integration (per-account)
│   ├── websocket_manager.py   # WebSocket connections
│   └── notification.py        # Telegram/Discord alerts
├── utils/
│   ├── logging.py             # Logging configuration
│   ├── encryption.py          # Credential encryption
│   └── validators.py          # Input validation
├── config.py                  # Settings (Pydantic Settings)
├── database.py                # Database connection
└── main.py                    # FastAPI app entry point
```

**Anti-patterns to avoid:**
```
# ❌ Wrong: mixing concerns, unclear separation
backend/
├── all_models.py              # Should be split into models/ folder
├── routes_and_logic.py        # Should separate routes and business logic
└── utils_and_services.py      # Should separate utils and services
```

---

### 6. Frontend Project Structure

**Pattern:**
```
frontend/
├── src/
│   ├── components/
│   │   ├── trades/
│   │   │   ├── TradeList.tsx
│   │   │   ├── TradeCard.tsx
│   │   │   └── TradeForm.tsx
│   │   ├── positions/
│   │   │   ├── PositionTable.tsx
│   │   │   └── PositionCard.tsx
│   │   ├── config/
│   │   │   └── ConfigPanel.tsx
│   │   └── common/
│   │       ├── LoadingSpinner.tsx
│   │       └── ErrorBoundary.tsx
│   ├── pages/
│   │   ├── Dashboard.tsx
│   │   ├── TradeHistory.tsx
│   │   └── Configuration.tsx
│   ├── contexts/
│   │   ├── AuthContext.tsx
│   │   ├── TradeContext.tsx
│   │   └── WebSocketContext.tsx
│   ├── hooks/
│   │   ├── useTradeData.ts
│   │   ├── useWebSocket.ts
│   │   └── useAuth.ts
│   ├── services/
│   │   ├── api.ts             # Axios instance + API calls
│   │   └── websocket.ts       # WebSocket client
│   ├── types/
│   │   ├── trade.ts
│   │   ├── position.ts
│   │   └── config.ts
│   ├── utils/
│   │   ├── formatters.ts      # Date/number formatting
│   │   └── validators.ts      # Form validation
│   ├── App.tsx
│   └── main.tsx
```

**Anti-patterns to avoid:**
```
# ❌ Wrong: flat structure, no feature grouping
src/
├── TradeList.tsx
├── TradeCard.tsx
├── PositionTable.tsx
├── useTradeData.ts
└── usePositionData.ts         # Should be organized by feature
```

---

### 7. API Response Format Patterns

**Pattern (Direct data responses):**
```python
# Success responses - return data directly
@router.get("/api/v1/trades")
async def list_trades() -> List[TradeResponse]:
    """Return list of trades directly (no wrapper)."""
    trades = db.query(Trade).all()
    return trades  # FastAPI auto-serializes to JSON

# Single resource
@router.get("/api/v1/trades/{trade_id}")
async def get_trade(trade_id: UUID) -> TradeResponse:
    """Return single trade directly."""
    trade = db.query(Trade).filter(Trade.id == trade_id).first()
    if not trade:
        raise HTTPException(status_code=404, detail="Trade not found")
    return trade

# Error responses - structured format
@router.post("/api/v1/trades")
async def create_trade(trade: TradeCreate) -> TradeResponse:
    """Create trade with error handling."""
    try:
        new_trade = Trade(**trade.dict())
        db.add(new_trade)
        db.commit()
        return new_trade
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "INVALID_TRADE_DATA",
                    "message": str(e),
                    "details": {"field": "stop_loss"}
                }
            }
        )
```

**Anti-patterns to avoid:**
```python
# ❌ Wrong: unnecessary wrapper for success
@router.get("/api/v1/trades")
async def list_trades():
    trades = db.query(Trade).all()
    return {"success": True, "data": trades}  # Don't wrap in success object

# ❌ Wrong: unstructured error messages
@router.post("/api/v1/trades")
async def create_trade(trade: TradeCreate):
    raise HTTPException(status_code=400, detail="Something went wrong")  # Too vague
```

---

### 8. JSON Field Conventions

**Pattern:**
- Field names: `snake_case` (matching database columns)
- Timestamps: ISO 8601 format with timezone (e.g., `"2024-03-06T15:30:00+05:30"`)
- Decimals: String representation for precision (e.g., `"125.50"` not `125.5`)
- Booleans: `true`/`false` (lowercase)
- Null values: `null` (not missing key)
- Arrays: Always present, empty `[]` if no data

**Example:**
```json
{
  "id": "123e4567-e89b-12d3-a456-426614174000",
  "symbol": "RELIANCE",
  "entry_price": "2450.75",
  "stop_loss": "2400.00",
  "quantity": 10,
  "is_active": true,
  "exit_price": null,
  "created_at": "2024-03-06T09:30:00+05:30",
  "updated_at": "2024-03-06T09:30:00+05:30",
  "tags": []
}
```

**Anti-patterns to avoid:**
```json
{
  "entryPrice": 2450.75,          // ❌ camelCase, imprecise decimal
  "stopLoss": "2400",             // ✓ snake_case would be correct
  "IsActive": "true",             // ❌ PascalCase, string boolean
  "createdAt": "2024-03-06"       // ❌ camelCase, missing timezone
}
```

---

### 9. Logging Format Patterns

**Pattern (Structured JSON logging):**
```python
import logging
from pythonjsonlogger import jsonlogger

# Configure structured logger
logger = logging.getLogger(__name__)
handler = logging.StreamHandler()
formatter = jsonlogger.JsonFormatter(
    '%(timestamp)s %(level)s %(name)s %(message)s'
)
handler.setFormatter(formatter)
logger.addHandler(handler)

# Usage - include extra fields
logger.info(
    "Trade executed",
    extra={
        "trade_id": str(trade.id),
        "symbol": trade.symbol,
        "entry_price": float(trade.entry_price),
        "confidence_score": confidence_score,
        "action": "BUY"
    }
)

# Error logging with context
try:
    execute_trade(trade)
except Exception as e:
    logger.error(
        "Trade execution failed",
        extra={
            "trade_id": str(trade.id),
            "symbol": trade.symbol,
            "error_type": type(e).__name__,
            "error_message": str(e)
        },
        exc_info=True
    )
```

**Log Levels:**
- `DEBUG`: Detailed diagnostic info (e.g., "Pattern detection started for RELIANCE")
- `INFO`: Normal operations (e.g., "Trade executed", "WebSocket connected")
- `WARNING`: Recoverable issues (e.g., "OPS approaching limit: 6/8")
- `ERROR`: Failures requiring attention (e.g., "Order placement failed")
- `CRITICAL`: System-threatening issues (e.g., "All WebSocket connections lost")

**Anti-patterns to avoid:**
```python
# ❌ Wrong: unstructured logging
logger.info(f"Trade executed: {trade.symbol} at {trade.entry_price}")

# ❌ Wrong: wrong log level
logger.error("Trade executed successfully")  # Should be INFO
logger.info("Database connection failed")    # Should be ERROR
```

---

### 10. React State Management Patterns

**Pattern (React Context API):**
```typescript
// src/contexts/TradeContext.tsx
interface TradeContextType {
  trades: Trade[];
  isLoading: boolean;
  error: string | null;
  fetchTrades: () => Promise<void>;
  createTrade: (trade: TradeCreate) => Promise<void>;
}

export const TradeContext = createContext<TradeContextType | undefined>(undefined);

export const TradeProvider: React.FC<{children: React.ReactNode}> = ({ children }) => {
  const [trades, setTrades] = useState<Trade[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchTrades = async () => {
    setIsLoading(true);
    setError(null);
    try {
      const response = await api.get<Trade[]>('/trades');
      setTrades(response.data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
    } finally {
      setIsLoading(false);
    }
  };

  const createTrade = async (trade: TradeCreate) => {
    try {
      const response = await api.post<Trade>('/trades', trade);
      setTrades(prev => [...prev, response.data]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
      throw err;
    }
  };

  return (
    <TradeContext.Provider value={{ trades, isLoading, error, fetchTrades, createTrade }}>
      {children}
    </TradeContext.Provider>
  );
};

export const useTradeContext = () => {
  const context = useContext(TradeContext);
  if (!context) {
    throw new Error('useTradeContext must be used within TradeProvider');
  }
  return context;
};
```

**State Update Pattern (Immutability):**
```typescript
// ✓ Correct: immutable updates
setTrades(prev => [...prev, newTrade]);
setTrades(prev => prev.filter(t => t.id !== deletedId));
setTrades(prev => prev.map(t => t.id === updatedId ? updated : t));

// ❌ Wrong: mutating state
trades.push(newTrade);
setTrades(trades);
```

---

### 11. Error Handling Patterns

**Backend Pattern:**
```python
# Custom exceptions
class TradeValidationError(Exception):
    """Raised when trade validation fails."""
    pass

class InsufficientCapitalError(Exception):
    """Raised when capital is insufficient for trade."""
    pass

# Structured exception handling
@router.post("/api/v1/trades")
async def create_trade(trade: TradeCreate) -> TradeResponse:
    try:
        # Validate trade
        if trade.stop_loss is None:
            raise TradeValidationError("Stop loss is required")

        # Check capital
        if not has_sufficient_capital(trade):
            raise InsufficientCapitalError(
                f"Insufficient capital for {trade.symbol}"
            )

        # Execute trade
        new_trade = execute_trade(trade)
        return new_trade

    except TradeValidationError as e:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "TRADE_VALIDATION_FAILED",
                    "message": str(e),
                    "details": {"field": "stop_loss"}
                }
            }
        )
    except InsufficientCapitalError as e:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "INSUFFICIENT_CAPITAL",
                    "message": str(e),
                    "details": {"symbol": trade.symbol}
                }
            }
        )
    except Exception as e:
        logger.error("Unexpected error creating trade", extra={"error": str(e)}, exc_info=True)
        raise HTTPException(
            status_code=500,
            detail={
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected error occurred"
                }
            }
        )
```

**Anti-patterns to avoid:**
```python
# ❌ Wrong: catching all exceptions silently
try:
    execute_trade(trade)
except:
    pass

# ❌ Wrong: bare exception messages
except Exception as e:
    raise HTTPException(status_code=500, detail="Error")
```

---

### 12. Loading State Patterns

**Frontend Pattern:**
```typescript
// Component with loading state
export const TradeList: React.FC = () => {
  const { trades, isLoading, error, fetchTrades } = useTradeContext();

  useEffect(() => {
    fetchTrades();
  }, []);

  // Early return pattern
  if (isLoading) {
    return (
      <div className="flex justify-center items-center h-64">
        <LoadingSpinner />
      </div>
    );
  }

  if (error) {
    return (
      <div className="text-red-500 p-4">
        <p>Error loading trades: {error}</p>
        <button onClick={fetchTrades} className="mt-2 btn-primary">
          Retry
        </button>
      </div>
    );
  }

  if (trades.length === 0) {
    return (
      <div className="text-gray-500 p-4">
        No trades found. Create your first trade to get started.
      </div>
    );
  }

  return (
    <div className="trade-list">
      {trades.map(trade => (
        <TradeCard key={trade.id} trade={trade} />
      ))}
    </div>
  );
};
```

**Anti-patterns to avoid:**
```typescript
// ❌ Wrong: nested conditional rendering
return (
  <div>
    {isLoading ? (
      <LoadingSpinner />
    ) : error ? (
      <ErrorMessage />
    ) : trades.length === 0 ? (
      <EmptyState />
    ) : (
      <TradeList trades={trades} />
    )}
  </div>
);  // Hard to read, prefer early returns
```

---

### Pattern Compliance Checklist

When implementing any component:

1. **Naming**: ✓ All names follow language-specific conventions (snake_case/camelCase/PascalCase)
2. **Structure**: ✓ Files organized in correct folders (api/, core/, models/, components/, etc.)
3. **API**: ✓ RESTful endpoints with proper HTTP verbs, direct data responses
4. **JSON**: ✓ snake_case fields, ISO 8601 timestamps, proper null handling
5. **Logging**: ✓ Structured JSON logs with appropriate levels and extra context
6. **State**: ✓ Immutable updates, proper Context API usage
7. **Errors**: ✓ Structured error handling with specific exceptions and logging
8. **Loading**: ✓ Early return patterns for loading/error/empty states

---

**Implementation Note**: All patterns above are mandatory for consistency across the codebase. AI agents implementing different components MUST follow these conventions to ensure seamless integration.

---

## Project Structure & Boundaries

### Complete Project Directory Structure

```
stock_Automation/
├── README.md
├── .gitignore
├── .env
├── .env.example
├── docker-compose.yml (PostgreSQL for development)
├── requirements.txt
├── setup.py
│
├── backend/
│   ├── __init__.py
│   ├── main.py                          # FastAPI application entry point
│   ├── config.py                        # Pydantic Settings (150+ parameters)
│   ├── database.py                      # PostgreSQL connection pool
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── dependencies.py              # FastAPI dependency injection
│   │   └── routes/
│   │       ├── __init__.py
│   │       ├── auth.py                  # JWT authentication endpoints
│   │       ├── trades.py                # Trade CRUD endpoints
│   │       ├── positions.py             # Position monitoring endpoints
│   │       ├── config.py                # Configuration hot-reload endpoints
│   │       ├── system.py                # Kill switch, system status endpoints
│   │       ├── backtest.py              # Backtesting job endpoints
│   │       ├── watchlist.py             # Daily watchlist endpoints
│   │       └── analytics.py             # Trade history & analytics endpoints
│   │
│   ├── models/                          # SQLAlchemy ORM models
│   │   ├── __init__.py
│   │   ├── trade.py                     # trades table
│   │   ├── order.py                     # orders table
│   │   ├── position.py                  # positions table
│   │   ├── confidence_score.py          # confidence_scores table
│   │   ├── pattern_detection.py         # pattern_detections table
│   │   ├── candle.py                    # candles_5m, candles_15m, candles_1h
│   │   ├── market_regime.py             # market_regime_log table
│   │   ├── fii_dii_data.py              # fii_dii_data table
│   │   ├── system_config.py             # system_config table
│   │   ├── event_calendar.py            # event_calendar table
│   │   ├── watchlist.py                 # daily_watchlist table
│   │   ├── audit_log.py                 # audit_log table
│   │   ├── compliance_incident.py       # compliance_incidents table
│   │   ├── order_flow_log.py            # order_flow_log table
│   │   └── backtest_job.py              # backtest_jobs table
│   │
│   ├── schemas/                         # Pydantic request/response schemas
│   │   ├── __init__.py
│   │   ├── trade.py                     # TradeCreate, TradeResponse, TradeUpdate
│   │   ├── position.py                  # PositionResponse
│   │   ├── config.py                    # ConfigUpdate, ConfigResponse
│   │   ├── system.py                    # SystemStatus, KillSwitchRequest
│   │   ├── backtest.py                  # BacktestJobCreate, BacktestJobResponse
│   │   ├── watchlist.py                 # WatchlistResponse
│   │   └── analytics.py                 # TradeHistoryFilter, TradeStatistics
│   │
│   ├── core/                            # Business logic (execution engine)
│   │   ├── __init__.py
│   │   ├── trade_manager.py             # Trade lifecycle management
│   │   ├── position_tracker.py          # In-memory position tracking
│   │   ├── confidence_engine.py         # 6-dimension confidence scoring
│   │   ├── pattern_detector.py          # 38+ candlestick/chart patterns (TA-Lib)
│   │   ├── exit_manager.py              # 6-priority dynamic exit system
│   │   ├── risk_manager.py              # Position sizing, SL, daily limits
│   │   ├── order_flow_analyzer.py       # OBI, Volume Delta, large order detection
│   │   ├── market_regime.py             # ADX-based regime classification
│   │   ├── support_resistance.py        # Volume Profile + S/R zone detection
│   │   ├── paper_trading_mode.py        # Paper trading simulator
│   │   │
│   │   ├── indicators/                  # Technical indicator engines
│   │   │   ├── __init__.py
│   │   │   ├── ema_engine.py            # EMA gradient scoring
│   │   │   ├── rsi_engine.py            # RSI momentum scoring
│   │   │   ├── macd_engine.py           # MACD trend scoring
│   │   │   └── vwap_engine.py           # VWAP with SD bands
│   │   │
│   │   ├── strategies/                  # Strategy implementations
│   │   │   ├── __init__.py
│   │   │   └── orb_strategy.py          # Opening Range Breakout
│   │   │
│   │   ├── compliance/                  # SEBI compliance enforcement
│   │   │   ├── __init__.py
│   │   │   ├── ops_tracker.py           # 8 OPS hard-stop with rolling window
│   │   │   └── audit_trail.py           # Immutable audit logging
│   │   │
│   │   └── execution/                   # Multi-timeframe coordination
│   │       ├── __init__.py
│   │       ├── timeframe_coordinator.py # Thread-per-timeframe + lock
│   │       ├── signal_processor_5m.py   # 5-minute signal processor
│   │       ├── signal_processor_15m.py  # 15-minute signal processor
│   │       └── signal_processor_1h.py   # 1-hour signal processor
│   │
│   ├── services/                        # External integrations
│   │   ├── __init__.py
│   │   ├── broker_api.py                # FYERS API abstraction (per-account)
│   │   ├── fyers_client.py              # FYERS API v3 client (multi-account)
│   │   ├── account_manager.py           # Multi-account orchestration (auth, lifecycle, isolation)
│   │   ├── websocket_manager.py         # Shared data WS + per-account order WS connections
│   │   ├── notification.py              # Telegram + Discord alerts
│   │   ├── fii_dii_scraper.py           # NSE FII/DII data scraper
│   │   ├── watchlist_builder.py         # Daily stock selection engine
│   │   └── market_session.py            # Session state machine (APScheduler)
│   │
│   ├── backtesting/                     # Frozen backtesting engine
│   │   ├── __init__.py
│   │   ├── backtest_engine.py           # Main backtesting orchestrator
│   │   ├── historical_data_loader.py    # Fetch historical candles
│   │   ├── frozen_logic_executor.py     # Run production logic on history
│   │   └── performance_metrics.py       # Win rate, drawdown, profit factor
│   │
│   ├── utils/                           # Shared utilities
│   │   ├── __init__.py
│   │   ├── logging.py                   # Structured JSON logging setup
│   │   ├── encryption.py                # Fernet credential encryption
│   │   ├── validators.py                # Input validation helpers
│   │   ├── formatters.py                # Date/time/number formatters
│   │   └── audit.py                     # Audit log writing utilities
│   │
│   └── migrations/                      # Alembic database migrations
│       ├── env.py
│       ├── script.py.mako
│       └── versions/
│           └── (auto-generated migration files)
│
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── tailwind.config.js
│   ├── postcss.config.js
│   ├── index.html
│   ├── .env
│   ├── .env.example
│   │
│   └── src/
│       ├── main.tsx                     # React entry point
│       ├── App.tsx                      # Root component with routing
│       ├── index.css                    # Global Tailwind styles
│       │
│       ├── pages/                       # Route components
│       │   ├── Dashboard.tsx            # Real-time position monitoring
│       │   ├── TradeHistory.tsx         # Paginated trade history + filters
│       │   ├── Configuration.tsx        # 150+ parameter configuration panel
│       │   ├── Backtesting.tsx          # Backtesting UI
│       │   ├── SystemStatus.tsx         # WebSocket health, API latency
│       │   └── Login.tsx                # JWT authentication
│       │
│       ├── components/                  # Feature components
│       │   ├── trades/
│       │   │   ├── TradeList.tsx
│       │   │   ├── TradeCard.tsx
│       │   │   └── TradeDetailsModal.tsx
│       │   ├── positions/
│       │   │   ├── PositionTable.tsx
│       │   │   ├── PositionCard.tsx
│       │   │   └── PositionActionButtons.tsx
│       │   ├── config/
│       │   │   ├── ConfigPanel.tsx
│       │   │   ├── ConfigCategoryCard.tsx
│       │   │   └── ConfigParameterInput.tsx
│       │   ├── system/
│       │   │   ├── KillSwitchButton.tsx
│       │   │   ├── SystemMetrics.tsx
│       │   │   └── WebSocketStatus.tsx
│       │   ├── backtest/
│       │   │   ├── BacktestForm.tsx
│       │   │   ├── BacktestResultsTable.tsx
│       │   │   └── EquityCurveChart.tsx
│       │   └── common/
│       │       ├── LoadingSpinner.tsx
│       │       ├── ErrorBoundary.tsx
│       │       └── Navbar.tsx
│       │
│       ├── contexts/                    # React Context providers
│       │   ├── AuthContext.tsx          # JWT token management
│       │   ├── TradeContext.tsx         # Trade data state
│       │   ├── PositionContext.tsx      # Position data state
│       │   ├── WebSocketContext.tsx     # Real-time updates
│       │   └── ConfigContext.tsx        # Configuration state
│       │
│       ├── hooks/                       # Custom React hooks
│       │   ├── useTradeData.ts
│       │   ├── usePositionData.ts
│       │   ├── useWebSocket.ts
│       │   ├── useAuth.ts
│       │   └── useConfigData.ts
│       │
│       ├── services/                    # API client
│       │   ├── api.ts                   # Axios instance with interceptors
│       │   ├── tradeService.ts          # Trade API calls
│       │   ├── positionService.ts       # Position API calls
│       │   ├── configService.ts         # Config API calls
│       │   ├── backtestService.ts       # Backtest API calls
│       │   └── websocket.ts             # WebSocket client
│       │
│       ├── types/                       # TypeScript type definitions
│       │   ├── trade.ts
│       │   ├── position.ts
│       │   ├── config.ts
│       │   ├── backtest.ts
│       │   ├── system.ts
│       │   └── api.ts
│       │
│       └── utils/                       # Frontend utilities
│           ├── formatters.ts            # Date/number formatting
│           ├── validators.ts            # Form validation
│           └── constants.ts             # Frontend constants
│
├── tests/
│   ├── __init__.py
│   ├── conftest.py                      # pytest fixtures
│   │
│   ├── unit/                            # Unit tests
│   │   ├── test_confidence_engine.py
│   │   ├── test_pattern_detector.py
│   │   ├── test_risk_manager.py
│   │   ├── test_ops_tracker.py
│   │   ├── test_order_flow_analyzer.py
│   │   └── test_indicators/
│   │       ├── test_ema_engine.py
│   │       ├── test_rsi_engine.py
│   │       ├── test_macd_engine.py
│   │       └── test_vwap_engine.py
│   │
│   ├── integration/                     # Integration tests
│   │   ├── test_websocket_manager.py    # Mock WebSocket connections
│   │   ├── test_trade_lifecycle.py      # End-to-end trade flow
│   │   └── test_api_endpoints.py        # FastAPI route testing
│   │
│   └── mocks/                           # Test mocks
│       ├── mock_broker_api.py
│       ├── mock_websocket.py
│       └── mock_database.py
│
├── scripts/                             # Operational scripts
│   ├── deploy.sh                        # Manual deployment script
│   ├── backup.sh                        # Daily PostgreSQL backup
│   ├── restore.sh                       # Database restore script
│   ├── init_db.py                       # Initialize database schema
│   └── seed_config.py                   # Seed default 150+ parameters
│
├── docs/                                # Documentation
│   ├── Algo_Trading_Final_Product_Plan.md
│   ├── Algo_Trading_System_Complete_Specification.md
│   ├── Algo_Trading_System_Detailed_Specification.md
│   ├── Algo_Trading_System_Full_Discussion_Document.md
│   └── api_reference.md                 # Auto-generated API docs
│
└── _bmad-output/                        # BMAD workflow outputs
    └── planning-artifacts/
        ├── product-brief-stock_Automation-2026-03-05.md
        ├── prd.md
        ├── prd_continuation.md
        └── architecture.md              # This document
```

---

### Architectural Boundaries

#### API Boundaries

**External API Endpoints (FastAPI):**
- `/api/v1/auth/login` - JWT token generation
- `/api/v1/trades` - Trade CRUD operations (GET, POST, PATCH, DELETE)
- `/api/v1/positions` - Real-time position monitoring (GET)
- `/api/v1/config` - Configuration hot-reload (GET, PUT)
- `/api/v1/system/status` - System health check (GET)
- `/api/v1/system/kill-switch` - Emergency stop (POST)
- `/api/v1/backtest` - Backtesting jobs (POST, GET)
- `/api/v1/watchlist` - Daily watchlist (GET)
- `/api/v1/analytics/history` - Trade history with filters (GET)
- `/api/v1/analytics/statistics` - Performance metrics (GET)

**WebSocket Endpoints:**
- `/ws/positions` - Real-time position updates
- `/ws/system` - System status updates

**Authentication Boundary:**
- All `/api/v1/` endpoints require JWT token (except `/auth/login`)
- JWT expiry: 24 hours
- Refresh token not implemented initially (manual re-login)

**Broker API Abstraction:**
- `services/broker_api.py` provides unified interface
- `services/fyers_client.py` implements FYERS API v3
- `services/zerodha_client.py` implements Kite failover
- Broker clients not directly called from core logic

---

#### Component Boundaries

**Frontend Component Hierarchy:**
```
App.tsx
├── AuthContext.Provider
├── WebSocketContext.Provider
├── TradeContext.Provider
├── PositionContext.Provider
└── ConfigContext.Provider
    ├── Navbar (persistent)
    └── Routes
        ├── Dashboard → PositionTable, SystemMetrics
        ├── TradeHistory → TradeList, TradeDetailsModal
        ├── Configuration → ConfigPanel, ConfigParameterInput
        ├── Backtesting → BacktestForm, BacktestResultsTable
        └── SystemStatus → WebSocketStatus, KillSwitchButton
```

**Component Communication:**
- **Context API**: Shared state across components (no prop drilling)
- **Custom Hooks**: Data fetching logic (`useTradeData`, `usePositionData`)
- **Service Layer**: All API calls centralized in `services/` (not in components)
- **WebSocket**: Real-time updates pushed via `WebSocketContext`, components subscribe

**Backend Component Hierarchy:**
```
main.py (FastAPI app)
├── api/routes/ (HTTP endpoints)
│   └── dependencies.py (auth, DB session injection)
├── core/ (business logic - called by routes)
│   ├── trade_manager.py (orchestrates trade lifecycle)
│   │   ├── confidence_engine.py (scoring)
│   │   ├── pattern_detector.py (signal detection)
│   │   ├── risk_manager.py (position sizing)
│   │   └── exit_manager.py (exit logic)
│   └── execution/ (multi-timeframe coordination)
│       └── timeframe_coordinator.py (thread-per-timeframe)
└── services/ (external integrations)
    ├── broker_api.py (order execution)
    ├── websocket_manager.py (market data)
    └── notification.py (Telegram alerts)
```

**Service Communication:**
- **Synchronous**: REST API calls between frontend and backend (Axios)
- **Asynchronous**: WebSocket for real-time updates (positions, system status)
- **Internal**: Direct Python imports (no HTTP within backend)
- **External**: HTTP/WebSocket to FYERS API (per-account connections for orders, shared for market data)

---

#### Data Boundaries

**Database Access Pattern:**
- **ORM Layer**: SQLAlchemy models (`models/`) define schema
- **Repository Pattern**: Direct model queries in business logic (no separate repo layer)
- **Session Management**: FastAPI dependency injection provides DB session
- **Transaction Boundaries**: Explicit `db.commit()` in business logic (trade_manager, position_tracker)
- **Read vs Write**: All writes go through business logic; reads can be direct from routes

**In-Memory State Management:**
- **Position Tracker**: `core/position_tracker.py` maintains in-memory cache
  - Write-through: Every position change writes to PostgreSQL
  - Crash recovery: On startup, load all active positions from DB
  - Synchronization: Lock-protected updates to prevent race conditions

**Caching Strategy:**
- **Configuration**: Loaded at startup from `system_config` table into memory
  - Hot-reload: Dashboard can trigger re-load via `/api/v1/config` PUT endpoint
  - Validation: Pydantic validates all parameters before applying
- **No other caching**: Real-time data not cached (candles, positions, order flow)

**External Data Integration:**
- **FYERS WebSocket**: Real-time tick data → `services/websocket_manager.py` → business logic
- **NSE Scraping**: Daily FII/DII data → `services/fii_dii_scraper.py` → `fii_dii_data` table
- **Historical Candles**: Fetched on demand for backtesting → `backtesting/historical_data_loader.py`

---

### Requirements to Structure Mapping

#### Phase 0.0-0.4: Foundation
**Location**: `backend/` root + `backend/models/` + `scripts/`
- **Database Schema**: `models/*.py` (20+ SQLAlchemy models)
- **Broker API Integration**: `services/broker_api.py`, `services/fyers_client.py`
- **Account Management**: `services/account_manager.py` (multi-account orchestration)
- **Configuration System**: `config.py` (Pydantic Settings), `models/system_config.py`, `scripts/seed_config.py`
- **Logging**: `utils/logging.py` (structured JSON logging)
- **Session Management**: `services/market_session.py` (APScheduler state machine)

#### Phase 1: EMA + RSI Confidence
**Location**: `backend/core/indicators/`
- **EMA Gradient Scoring**: `indicators/ema_engine.py`
- **RSI Momentum Scoring**: `indicators/rsi_engine.py`
- **Confidence Integration**: `core/confidence_engine.py` (integrates all dimensions)

#### Phase 2: S/R + Volume Profile
**Location**: `backend/core/`
- **Support/Resistance Detection**: `core/support_resistance.py`
- **Volume Profile**: Integrated in `core/support_resistance.py`
- **Pattern Detection**: `core/pattern_detector.py` (38+ patterns via TA-Lib)

#### Phase 3: MACD
**Location**: `backend/core/indicators/`
- **MACD Trend Scoring**: `indicators/macd_engine.py`
- **Confidence Integration**: `core/confidence_engine.py`

#### Phase 4: Market Regime Detection
**Location**: `backend/core/`
- **Regime Classification**: `core/market_regime.py` (ADX-based)
- **Database**: `models/market_regime.py` (market_regime_log table)

#### Phase 5: FII/DII Institutional Flow
**Location**: `backend/services/` + `backend/models/`
- **NSE Scraper**: `services/fii_dii_scraper.py`
- **Database**: `models/fii_dii_data.py`
- **Bias Classification**: Logic in `services/fii_dii_scraper.py`

#### Phase 6: Enhanced EMA + VWAP Bands
**Location**: `backend/core/indicators/`
- **VWAP with SD Bands**: `indicators/vwap_engine.py`
- **EMA Gradient Upgrade**: `indicators/ema_engine.py` (enhanced)

#### Phase 7: Dynamic Exit System
**Location**: `backend/core/`
- **6-Priority Exit Framework**: `core/exit_manager.py`
- **Integration**: Called by `core/trade_manager.py` on every candle close

#### Phase 8: ORB Strategy
**Location**: `backend/core/strategies/`
- **ORB Implementation**: `strategies/orb_strategy.py`
- **Integration**: Called by `core/execution/signal_processor_5m.py`

#### Phase 9: Order Flow Integration
**Location**: `backend/core/`
- **OBI Calculation**: `core/order_flow_analyzer.py`
- **Volume Delta**: Integrated in `core/order_flow_analyzer.py`
- **Database**: `models/order_flow_log.py`

#### Phase 10: 6-Dimension Confidence Engine
**Location**: `backend/core/`
- **Unified Scoring**: `core/confidence_engine.py` (Order Flow 30%, EMA 20%, RSI 15%, MACD 15%, S/R+VWAP 10%, FII/DII 10%)
- **Database**: `models/confidence_score.py`

#### Phase 11: Dashboard & UI
**Location**: `frontend/` + `backend/api/routes/`
- **Frontend**: `frontend/src/pages/*.tsx`, `frontend/src/components/`
- **Backend API**: `api/routes/trades.py`, `api/routes/positions.py`, `api/routes/config.py`, `api/routes/system.py`
- **WebSocket**: Real-time updates via `/ws/positions`

#### Phase 12: Frozen Backtesting Engine
**Location**: `backend/backtesting/`
- **Backtest Orchestrator**: `backtesting/backtest_engine.py`
- **Historical Data**: `backtesting/historical_data_loader.py`
- **Frozen Logic**: `backtesting/frozen_logic_executor.py` (reuses production logic)
- **Metrics**: `backtesting/performance_metrics.py`
- **Database**: `models/backtest_job.py`

#### Phase 13: SEBI Compliance & Production
**Location**: `backend/core/compliance/` + `backend/utils/` + `scripts/`
- **OPS Tracking**: `core/compliance/ops_tracker.py` (8 OPS hard-stop)
- **Audit Trail**: `core/compliance/audit_trail.py`, `models/audit_log.py`
- **Error Handling**: Crash recovery in `main.py` startup
- **Security**: `utils/encryption.py` (Fernet), JWT in `api/routes/auth.py`
- **Deployment**: `scripts/deploy.sh`, `scripts/backup.sh`

#### Phase 14: Paper Trading Validation
**Location**: `backend/core/`
- **Paper Trading Mode**: `core/paper_trading_mode.py`
- **Integration**: Conditional execution in `core/trade_manager.py`

---

### Cross-Cutting Concerns Mapping

#### Authentication System
- **Backend**: `api/routes/auth.py` (JWT generation), `api/dependencies.py` (token validation)
- **Frontend**: `contexts/AuthContext.tsx`, `hooks/useAuth.ts`, `pages/Login.tsx`
- **Storage**: JWT stored in `localStorage` (frontend), no refresh token initially

#### Error Handling
- **Backend**: Structured HTTP exceptions in all routes, logged via `utils/logging.py`
- **Frontend**: `ErrorBoundary.tsx` catches React errors, API errors handled in service layer

#### Real-Time Updates
- **Backend**: WebSocket endpoint `/ws/positions` in `api/routes/positions.py`
- **Frontend**: `contexts/WebSocketContext.tsx` subscribes and pushes to `PositionContext`

#### Logging & Audit
- **Application Logs**: Structured JSON via `utils/logging.py` (all modules)
- **Audit Logs**: Immutable trail via `utils/audit.py` written to `audit_log` table
- **Compliance**: All order placements, rejections, errors logged

#### Configuration Management
- **Backend**: `config.py` loads from `system_config` table, hot-reload via `api/routes/config.py`
- **Frontend**: `contexts/ConfigContext.tsx` fetches via `services/configService.ts`
- **Validation**: Pydantic validates all 150+ parameters before applying

---

### Integration Points

#### Internal Communication (Backend)

**Multi-Timeframe Coordination:**
```python
# core/execution/timeframe_coordinator.py
class TimeframeCoordinator:
    def __init__(self):
        self.execution_lock = Lock()  # Shared lock
        self.threads = {
            "1h": Thread(target=signal_processor_1h.run),
            "15m": Thread(target=signal_processor_15m.run),
            "5m": Thread(target=signal_processor_5m.run),
        }

    # Each signal processor:
    # 1. Detects patterns independently (no lock)
    # 2. Acquires execution_lock to check/place order
    # 3. Enforces priority: 1H > 15M > 5M
```

**Trade Lifecycle Flow:**
```
api/routes/trades.py (manual trade)
    ↓
core/trade_manager.py (orchestrator)
    ↓
[Parallel calls]:
├── core/confidence_engine.py (calculate score)
│   ├── indicators/ema_engine.py
│   ├── indicators/rsi_engine.py
│   ├── indicators/macd_engine.py
│   ├── core/order_flow_analyzer.py
│   └── core/support_resistance.py
├── core/risk_manager.py (position size, validate limits)
└── core/compliance/ops_tracker.py (check OPS limit)
    ↓
[If approved]:
services/broker_api.py (place order)
    ↓
models/trade.py (write to DB)
    ↓
core/position_tracker.py (add to in-memory cache)
    ↓
services/notification.py (Telegram alert)
```

#### External Integrations

**FYERS WebSocket (Real-Time Market Data):**
- **Connection**: `services/websocket_manager.py` maintains 3 concurrent connections
  1. Market data (tick updates)
  2. Depth updates (5-level order book for OBI)
  3. Order updates (execution confirmations)
- **Auto-Reconnect**: Exponential backoff (1s → 2s → 4s → max 60s)
- **Data Flow**: WebSocket → `websocket_manager.py` → business logic (pattern_detector, order_flow_analyzer)

**NSE Data Scraping (Daily FII/DII):**
- **Schedule**: APScheduler runs `services/fii_dii_scraper.py` at 7 PM IST daily
- **Source**: `nseindia.com/api/fiidiiTradeReact` or CDSL
- **Storage**: `fii_dii_data` table in PostgreSQL
- **Usage**: `core/confidence_engine.py` reads latest 5-day data for bias classification

**Telegram/Discord Notifications:**
- **Trigger Points**: Trade execution, errors, daily summary, system alerts
- **Implementation**: `services/notification.py` sends async messages
- **Configuration**: Bot token + chat ID in `config.py`

---

### Data Flow Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│ EXTERNAL DATA SOURCES                                           │
├─────────────────────────────────────────────────────────────────┤
│ • FYERS WebSocket (tick data, depth, order updates)            │
│ • NSE Website (FII/DII data, market cap)                        │
└───────────────────────┬─────────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│ SERVICES LAYER (backend/services/)                             │
├─────────────────────────────────────────────────────────────────┤
│ • websocket_manager.py → Real-time tick data ingestion         │
│ • fii_dii_scraper.py → Daily institutional flow scraping        │
│ • broker_api.py → Order execution abstraction                   │
└───────────────────────┬─────────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│ CORE BUSINESS LOGIC (backend/core/)                            │
├─────────────────────────────────────────────────────────────────┤
│ • pattern_detector.py → Detect 38+ patterns (TA-Lib)           │
│ • confidence_engine.py → 6-dimension scoring                    │
│ • order_flow_analyzer.py → OBI + Volume Delta                   │
│ • risk_manager.py → Position sizing + limits                    │
│ • trade_manager.py → Orchestrate trade lifecycle               │
│ • execution/timeframe_coordinator.py → Multi-TF coordination    │
└───────────────────────┬─────────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│ DATA PERSISTENCE (PostgreSQL)                                  │
├─────────────────────────────────────────────────────────────────┤
│ • trades, orders, positions (trade data)                        │
│ • confidence_scores, pattern_detections (scoring)               │
│ • candles_5m/15m/1h (historical OHLCV)                          │
│ • audit_log (compliance trail)                                  │
└───────────────────────┬─────────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│ API LAYER (backend/api/routes/)                                │
├─────────────────────────────────────────────────────────────────┤
│ • GET /api/v1/trades → Read trade history                      │
│ • POST /api/v1/trades → Manual trade creation                  │
│ • GET /api/v1/positions → Real-time position monitoring        │
│ • PUT /api/v1/config → Hot-reload configuration                │
│ • WebSocket /ws/positions → Push real-time updates             │
└───────────────────────┬─────────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│ FRONTEND (React + TypeScript)                                  │
├─────────────────────────────────────────────────────────────────┤
│ • Dashboard → PositionTable (real-time via WebSocket)          │
│ • TradeHistory → TradeList (paginated API calls)               │
│ • Configuration → ConfigPanel (edit 150+ parameters)           │
│ • Backtesting → BacktestForm (trigger backtest jobs)           │
└─────────────────────────────────────────────────────────────────┘
```

---

### Development Workflow Integration

#### Development Server Setup

**Backend:**
```bash
# Terminal 1: Start PostgreSQL (Docker)
docker-compose up -d postgres

# Terminal 2: Run migrations
alembic upgrade head

# Terminal 3: Seed configuration
python scripts/seed_config.py

# Terminal 4: Start FastAPI dev server
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

**Frontend:**
```bash
# Terminal 5: Start Vite dev server
cd frontend
npm install
npm run dev  # Runs on http://localhost:5173
```

**Environment Variables:**
- Backend: `.env` (PostgreSQL URL, FYERS credentials, JWT secret)
- Frontend: `.env` (API base URL: `VITE_API_BASE_URL=http://localhost:8000`)

#### Build Process

**Backend:**
- No build step (Python interpreted)
- Production: Run with `gunicorn` or `uvicorn` workers

**Frontend:**
```bash
cd frontend
npm run build  # Outputs to frontend/dist/
```

**Deployment:**
- Nginx serves `frontend/dist/` static files
- Nginx reverse proxy `/api/` → `http://localhost:8000`

#### Testing Workflow

**Unit Tests:**
```bash
pytest tests/unit/ -v --cov=backend/core
```

**Integration Tests:**
```bash
pytest tests/integration/ -v
```

**Frontend Tests (future):**
```bash
cd frontend
npm run test
```

---

### Deployment Structure

**Single-Server Monolithic Deployment (Ubuntu 22.04 LTS):**

```
/opt/stock_Automation/
├── backend/                    # Python application
├── frontend/dist/              # Built React app (static files)
├── .env                        # Production credentials
├── logs/                       # Application logs
└── backups/                    # Daily PostgreSQL dumps

/etc/systemd/system/
├── stock_automation.service    # Backend systemd service
└── postgres.service            # PostgreSQL systemd service

/etc/nginx/sites-available/
└── stock_automation.conf       # Nginx reverse proxy config

/var/log/
├── stock_automation/           # Application logs
└── nginx/                      # Nginx access/error logs
```

**Systemd Service Configuration:**
```ini
[Unit]
Description=Stock Automation Trading System
After=network.target postgresql.service

[Service]
Type=simple
User=stock_automation
WorkingDirectory=/opt/stock_Automation
ExecStart=/opt/stock_Automation/venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

**Nginx Configuration:**
```nginx
server {
    listen 443 ssl;
    server_name trading.yourdomain.com;

    ssl_certificate /etc/letsencrypt/live/trading.yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/trading.yourdomain.com/privkey.pem;

    # Serve frontend static files
    location / {
        root /opt/stock_Automation/frontend/dist;
        try_files $uri $uri/ /index.html;
    }

    # Reverse proxy to FastAPI backend
    location /api/ {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    # WebSocket proxy
    location /ws/ {
        proxy_pass http://localhost:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

**Backup Automation (Cron):**
```bash
# /etc/cron.d/stock_automation_backup
0 1 * * * stock_automation /opt/stock_Automation/scripts/backup.sh
```

---

**Project Structure Mapping Complete**: All 14 PRD phases mapped to specific files and directories. Architecture is implementation-ready.

---

## Architecture Validation Results

### Coherence Validation ✅

**Decision Compatibility:**
All architectural decisions are mutually compatible and work together seamlessly:
- **Technology Stack**: Python 3.11+ + FastAPI + PostgreSQL 15+ + SQLAlchemy 2.0+ form a proven backend stack with excellent async support
- **Frontend Stack**: React 18 + TypeScript + Vite + shadcn/ui provides modern, type-safe development with optimal build performance
- **Concurrency Model**: Hybrid asyncio (WebSocket, API) + threading (TA-Lib pattern detection) maximizes both I/O and CPU utilization
- **State Management**: In-memory position cache + write-through PostgreSQL enables both performance and crash recovery
- **Deployment**: Monolithic single-server architecture simplifies operations while meeting current scale (20 symbols, 3 positions)

**Pattern Consistency:**
Implementation patterns fully support architectural decisions:
- **Naming Conventions**: Consistently applied across all layers (snake_case backend/DB, camelCase frontend variables, PascalCase classes/components)
- **API Design**: RESTful FastAPI with direct data responses aligns with modern frontend expectations
- **Error Handling**: Structured exceptions with specific codes enable both logging and user-friendly error display
- **State Management**: React Context API with immutable updates matches React 18 best practices
- **Database Access**: SQLAlchemy ORM models + direct queries (no repository layer) balances abstraction and simplicity

**Structure Alignment:**
Project structure directly supports all architectural decisions:
- **Backend**: Feature-based organization (api/, core/, models/, schemas/, services/) enables clear separation of concerns
- **Frontend**: Component-based structure with contexts/, hooks/, services/ follows React community standards
- **Indicators**: Dedicated backend/core/indicators/ folder isolates TA-Lib dependencies for technical analysis
- **Compliance**: Isolated backend/core/compliance/ folder enforces SEBI regulatory requirements
- **Testing**: Parallel tests/ structure mirrors backend/ for easy test-to-code mapping

---

### Requirements Coverage Validation ✅

**Phase Coverage (14 Phases):**

| Phase | Component | Location | Status |
|-------|-----------|----------|--------|
| 0.0-0.4 Foundation | Database + Broker + Config | backend/models/, services/, config.py | ✅ |
| 1 EMA + RSI | Indicators | backend/core/indicators/ | ✅ |
| 2 S/R + Volume | Pattern Detection | backend/core/pattern_detector.py, support_resistance.py | ✅ |
| 3 MACD | Indicators | backend/core/indicators/macd_engine.py | ✅ |
| 4 Market Regime | Regime Classification | backend/core/market_regime.py | ✅ |
| 5 FII/DII | Institutional Flow | backend/services/fii_dii_scraper.py | ✅ |
| 6 VWAP | Indicators | backend/core/indicators/vwap_engine.py | ✅ |
| 7 Dynamic Exits | Exit Management | backend/core/exit_manager.py | ✅ |
| 8 ORB | Strategy | backend/core/strategies/orb_strategy.py | ✅ |
| 9 Order Flow | OBI + Volume Delta | backend/core/order_flow_analyzer.py | ✅ |
| 10 Confidence Engine | 6-Dimension Scoring | backend/core/confidence_engine.py | ✅ |
| 11 Dashboard | Full-Stack UI | frontend/ + backend/api/routes/ | ✅ |
| 12 Backtesting | Frozen Engine | backend/backtesting/ | ✅ |
| 13 Compliance | SEBI + Security | backend/core/compliance/, utils/encryption.py | ✅ |
| 14 Paper Trading | Simulation Mode | backend/core/paper_trading_mode.py | ✅ |

**Functional Requirements Coverage:**
- ✅ **Pattern Detection (38+ patterns)**: backend/core/pattern_detector.py with TA-Lib integration
- ✅ **Multi-Timeframe Engine**: backend/core/execution/ with thread-per-timeframe + shared lock
- ✅ **6-Dimension Confidence**: backend/core/confidence_engine.py integrates all scoring engines
- ✅ **Risk Management**: backend/core/risk_manager.py handles position sizing, limits, trailing SL
- ✅ **Order Flow Analysis**: backend/core/order_flow_analyzer.py calculates OBI + Volume Delta
- ✅ **Dynamic Exits**: backend/core/exit_manager.py implements 6-priority framework
- ✅ **Stock Selection**: backend/services/watchlist_builder.py generates daily watchlist
- ✅ **Event Calendar**: backend/models/event_calendar.py stores high-impact events
- ✅ **FII/DII Integration**: backend/services/fii_dii_scraper.py scrapes NSE daily
- ✅ **Dashboard UI**: frontend/src/ provides real-time monitoring, config panel, trade history
- ✅ **Frozen Backtesting**: backend/backtesting/ with zero lookahead bias
- ✅ **SEBI Compliance**: backend/core/compliance/ops_tracker.py enforces 8 OPS hard-stop

**Non-Functional Requirements Coverage:**

**Performance (PR-1 to PR-4):**
- ✅ **<500ms Order Latency**: Asyncio WebSocket + direct broker API calls minimize overhead
- ✅ **20 Symbols Without Lag**: 3 concurrent WebSocket connections with auto-reconnect
- ✅ **<2s Database Queries**: PostgreSQL with proper indexing on trades, positions, candles tables
- ✅ **<2min Startup**: In-memory config loading + active position sync from DB

**Security (SR-1 to SR-2):**
- ✅ **Encrypted Credentials**: backend/utils/encryption.py uses Fernet (symmetric encryption)
- ✅ **SSH Key-Only**: Deployment config enforces SSH key auth, UFW firewall, fail2ban

**Reliability (RR-1 to RR-3):**
- ✅ **99.5% Uptime**: Systemd auto-restart, WebSocket exponential backoff reconnect
- ✅ **Zero Data Loss**: Write-through caching (in-memory + PostgreSQL) on every position change
- ✅ **30s Error Recovery**: Crash recovery loads active positions from DB on startup

**Scalability (SC-1 to SC-2):**
- ✅ **20-50 Symbols**: Architecture supports expansion by increasing WebSocket subscriptions
- ✅ **5-Year Audit Logs**: PostgreSQL audit_log table with proper partitioning strategy
- ✅ **1-Year Historical Candles**: candles_5m/15m/1h tables with date-based indexing

---

### Implementation Readiness Validation ✅

**Decision Completeness:**
- ✅ **20 Core Decisions**: Documented in Step 4 with specific versions and rationales
- ✅ **Technology Versions**: Python 3.11+, PostgreSQL 15+, SQLAlchemy 2.0+, FastAPI 0.109+, React 18+ (verified current)
- ✅ **Concurrency Model**: Hybrid asyncio + threading with clear usage guidelines
- ✅ **State Management**: In-memory position tracker + write-through PostgreSQL with lock protection
- ✅ **OPS Tracking**: 8 OPS hard-stop with rolling 1-second window (2 OPS safety buffer)

**Structure Completeness:**
- ✅ **Complete Directory Tree**: 200+ specific files/directories defined (not generic placeholders)
- ✅ **All 14 Phases Mapped**: Every PRD phase has explicit file/directory mapping
- ✅ **Integration Points**: WebSocket architecture, broker API abstraction, NSE scraping scheduled
- ✅ **Deployment Structure**: /opt/stock_Automation/, systemd service, Nginx config, cron backups

**Pattern Completeness:**
- ✅ **12 Pattern Categories**: Naming, structure, format, communication, process patterns
- ✅ **Code Examples**: Every pattern includes working code snippets
- ✅ **Anti-Patterns**: Each pattern shows what NOT to do with explanations
- ✅ **Checklist Provided**: 8-point compliance checklist for all components

---

### Gap Analysis Results

**Critical Gaps:** None identified

**Important Gaps:** None identified

**Nice-to-Have Enhancements (Future Iterations):**
1. **CI/CD Pipeline Details**: Basic structure exists (`.github/workflows/ci.yml`), but could add:
   - Automated pytest runs on pull requests
   - Frontend build verification
   - Database migration validation
   - *Not blocking implementation - can add in Phase 13 (SEBI Compliance & Production)*

2. **Monitoring Dashboard**: Telegram alerts specified, Prometheus/Grafana mentioned in tech stack, but could add:
   - Specific Prometheus metrics to collect
   - Grafana dashboard JSON exports
   - Alert thresholds and escalation rules
   - *Not blocking implementation - can refine during paper trading (Phase 14)*

3. **Load Testing Strategy**: Performance requirements defined (<500ms latency), but could add:
   - Locust or k6 load testing scripts
   - Stress test scenarios (market open surge, news event volatility)
   - *Not blocking implementation - can add during validation phase*

**Assessment**: No gaps block implementation. All enhancements can be added during later phases.

---

### Validation Issues Addressed

**No Critical or Important Issues Found**

All architectural elements are coherent, complete, and implementation-ready. The architecture successfully:
- Integrates 14 phases of functional requirements into a unified system
- Provides concrete file/directory mappings for every component
- Defines comprehensive patterns to prevent AI agent conflicts
- Establishes clear boundaries for multi-agent implementation
- Addresses all non-functional requirements (performance, security, reliability, scalability)

---

### Architecture Completeness Checklist

**✅ Requirements Analysis**
- [x] Project context thoroughly analyzed (100+ FRs across 14 phases)
- [x] Scale and complexity assessed (20 symbols, 3 positions, <10 OPS compliance)
- [x] Technical constraints identified (FinTech domain, SEBI regulations, broker API limits)
- [x] Cross-cutting concerns mapped (auth, logging, audit, error handling, real-time updates)

**✅ Architectural Decisions**
- [x] Critical decisions documented with versions (20 decisions across 6 categories)
- [x] Technology stack fully specified (Python 3.11+, FastAPI, PostgreSQL 15+, React 18+)
- [x] Integration patterns defined (WebSocket architecture, broker API abstraction, NSE scraping)
- [x] Performance considerations addressed (hybrid asyncio+threading, in-memory caching)

**✅ Implementation Patterns**
- [x] Naming conventions established (snake_case/camelCase/PascalCase per language)
- [x] Structure patterns defined (backend: api/core/models/schemas, frontend: pages/components/contexts)
- [x] Communication patterns specified (REST API, WebSocket, Context API)
- [x] Process patterns documented (error handling, logging, state management, loading states)

**✅ Project Structure**
- [x] Complete directory structure defined (200+ specific files/directories)
- [x] Component boundaries established (API, component, data, service boundaries)
- [x] Integration points mapped (3 WebSocket connections, broker APIs, NSE scraping)
- [x] Requirements to structure mapping complete (14 phases → specific files/directories)

---

### Architecture Readiness Assessment

**Overall Status:** ✅ **READY FOR IMPLEMENTATION**

**Confidence Level:** **HIGH**

All architectural elements are complete, coherent, and validated. The architecture provides:
- Comprehensive coverage of 100+ functional requirements across 14 phases
- Concrete implementation guidance with 200+ specific file/directory mappings
- 12 pattern categories with code examples to prevent AI agent conflicts
- Clear boundaries and integration points for multi-agent collaboration
- Full NFR coverage (performance, security, reliability, scalability, compliance)

**Key Strengths:**
1. **Complete Phase Mapping**: Every PRD phase has explicit architectural support with file-level granularity
2. **Comprehensive Patterns**: 12 pattern categories with code examples and anti-patterns prevent implementation conflicts
3. **Concrete Structure**: 200+ specific files/directories (not generic placeholders) enable immediate implementation
4. **Clear Boundaries**: API, component, data, and service boundaries explicitly defined
5. **SEBI Compliance**: 8 OPS hard-stop with rolling window ensures regulatory safety
6. **Crash Recovery**: Write-through caching + startup sync ensures zero data loss
7. **Multi-Timeframe Coordination**: Thread-per-timeframe + shared lock enables concurrent pattern detection with priority enforcement

**Areas for Future Enhancement:**
1. **CI/CD Pipeline**: Add automated testing, build verification, migration validation (Phase 13)
2. **Monitoring Dashboard**: Refine Prometheus metrics, create Grafana dashboards (Phase 14)
3. **Load Testing**: Add Locust/k6 scripts for stress testing (Phase 14)
4. **API Documentation**: Auto-generate OpenAPI docs with FastAPI (Phase 11)
5. **Frontend Testing**: Add Vitest unit tests and Playwright E2E tests (Phase 11)

*Note: All enhancements are non-blocking and can be added during later phases of implementation.*

---

### Implementation Handoff

**AI Agent Guidelines:**

1. **Follow Architectural Decisions**: All 20 decisions in Step 4 are mandatory - do not deviate without explicit approval
2. **Use Implementation Patterns**: Apply all 12 pattern categories consistently across components
3. **Respect Project Structure**: Place all code in designated directories per Step 6 mappings
4. **Maintain Boundaries**: Never cross architectural boundaries (e.g., don't call broker APIs directly from core logic)
5. **Refer to This Document**: Use architecture.md as the single source of truth for all implementation questions

**First Implementation Priority:**

```bash
# Step 1: Initialize Project Structure
mkdir -p stock_Automation/{backend,frontend,tests,scripts,docs}
cd stock_Automation

# Step 2: Set up Backend
mkdir -p backend/{api/routes,models,schemas,core/{indicators,strategies,compliance,execution},services,backtesting,utils,migrations/versions}
touch backend/{__init__.py,main.py,config.py,database.py}

# Step 3: Set up Frontend
mkdir -p frontend/src/{pages,components/{trades,positions,config,system,backtest,common},contexts,hooks,services,types,utils}
cd frontend
npm create vite@latest . -- --template react-ts
npm install axios @radix-ui/react-icons class-variance-authority clsx tailwind-merge
npx shadcn-ui@latest init

# Step 4: Set up Database
cd ../
docker-compose up -d postgres
pip install alembic psycopg2-binary sqlalchemy fastapi uvicorn pydantic-settings

# Step 5: Initialize Alembic
cd backend
alembic init migrations
# Edit migrations/env.py to import models and set target_metadata

# Step 6: Install Python Dependencies
pip install fyers-apiv3 TA-Lib pandas numpy python-telegram-bot discord.py APScheduler cryptography
```

**First Epic to Implement**: Phase 0.0-0.4 (Foundation)
- Start with database schema (backend/models/)
- Then implement broker API integration (backend/services/)
- Then create configuration system (config.py, seed_config.py)
- Finally add logging and session management

**Reference Documents:**
- PRD: `_bmad-output/planning-artifacts/prd.md` (requirements source of truth)
- This Document: `_bmad-output/planning-artifacts/architecture.md` (architecture source of truth)
- Product Brief: `_bmad-output/planning-artifacts/product-brief-stock_Automation-2026-03-05.md` (business context)

---

**Architecture Document Complete** ✅

All 7 validation steps passed. The architecture is coherent, complete, and ready to guide AI agents through consistent implementation of the stock_Automation algorithmic trading system.

