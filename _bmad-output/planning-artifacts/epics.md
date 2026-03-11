---
stepsCompleted: [1, 2, 3]
inputDocuments:
  - _bmad-output/planning-artifacts/prd.md
  - _bmad-output/planning-artifacts/architecture.md
  - _bmad-output/planning-artifacts/ux-design-specification.md
---

# stock_Automation - Epic Breakdown

## Overview

This document provides the complete epic and story breakdown for stock_Automation, decomposing the requirements from the PRD, UX Design, and Architecture into implementable stories.

## Requirements Inventory

### Functional Requirements

**PHASE 0.0: Infrastructure & Authentication Setup**
- FR-0.0.1: VPS Environment Setup
- FR-0.0.2: PostgreSQL Database Installation
- FR-0.0.3: FYERS API Authentication & Session Management
- FR-0.0.4: Zerodha Kite Connect Failover Authentication
- FR-0.0.5: WebSocket Connection Manager (Market Data)
- FR-0.0.6: WebSocket Connection Manager (Market Depth for Order Flow)
- FR-0.0.7: WebSocket Connection Manager (Order Updates)
- FR-0.0.8: System Logging & Audit Trail
- FR-0.0.9: Telegram & Discord Alert Integration
- FR-0.0.10: Dashboard Backend (FastAPI) Setup

**PHASE 0.1: Core Pattern Detection System**
- FR-0.1.1: Candlestick Pattern Detection (Single, Dual, Triple)
- FR-0.1.2: Chart Pattern Detection (Reversal, Continuation, Breakout)
- FR-0.1.3: Special Setup Detection (Fake Breakout Reversal, ORB Setup Preparation)
- FR-0.1.4: Pattern Priority & Conflict Resolution

**PHASE 0.2: Multi-Timeframe Engine**
- FR-0.2.1: Timeframe Scanning Loops (Independent per Timeframe)
- FR-0.2.2: Timeframe Priority Hierarchy (1H > 15M > 5M)
- FR-0.2.3: Timeframe-Specific Exit Windows & Candle Count Limits
- FR-0.2.4: EMA Period Configuration per Timeframe

**PHASE 0.3: Base Confidence Scoring**
- FR-0.3.1: Base Confidence Score Calculation (Pattern + EMA + Volume)
- FR-0.3.2: RSI & MACD Basic Scoring
- FR-0.3.3: Confidence Score Threshold Enforcement & Trade Blocking

**PHASE 0.4: Risk Management & Position Sizing**
- FR-0.4.1: Position Sizing Calculation (1% Risk Per Trade)
- FR-0.4.2: Daily Loss Limit Enforcement (3% Max Loss)
- FR-0.4.3: Per-Stock Allocation Limit (20% Max Capital Per Symbol)
- FR-0.4.4: Max Open Positions Limit (3 Concurrent Trades)
- FR-0.4.5: Stop-Loss Calculation & Order Placement
- FR-0.4.6: Trailing Stop-Loss Mechanism (80% of Peak Profit)
- FR-0.4.7: Time-Based Exit & Auto Square-Off (3:20 PM IST)
- FR-0.4.8: Emergency Kill Switch (Dashboard & Telegram)

**PHASE 1: Event Calendar Integration**
- FR-1.1: Event Calendar Database & Management
- FR-1.2: Event-Based Confidence Threshold Adjustments
- FR-1.3: Event-Based Position Sizing Reduction
- FR-1.4: US Fed Decision Time-Based Trading Block (First 30 Minutes)
- FR-1.5: Event Calendar Dashboard UI

**PHASE 2: Market Regime Detection**
- FR-2.1: ADX (Average Directional Index) Calculation for Trend Strength
- FR-2.2: VWAP Consistency Analysis for Range Detection
- FR-2.3: ATR (Average True Range) Volatility Classification
- FR-2.4: Market Regime Classification & Behavior Adjustment
- FR-2.5: Regime-Based Pattern Filtering

**PHASE 3: Stock Selection & Watchlist Builder**
- FR-3.1: Relative Strength Calculation vs Nifty 50
- FR-3.2: Liquidity Filter (Minimum Average Daily Volume)
- FR-3.3: ATR% Volatility Filter (Minimum 0.5% Daily Range)
- FR-3.4: Market Cap Classification & Filter
- FR-3.5: Final Watchlist Scoring & Selection

**PHASE 4: Dynamic Exit System**
- FR-4.1: 1R Profit Detection & Partial Exit Trigger
- FR-4.2: Stop-Loss to Breakeven After Partial Exit
- FR-4.3: Remaining Position Management with Enhanced Trailing

**PHASE 5: FII/DII Institutional Flow**
- FR-5.1: NSE FII/DII Data Scraper
- FR-5.2: FII/DII Bias Classification (Consecutive Days Analysis)
- FR-5.3: FII/DII Confidence Score Adjustment

**PHASE 6: Enhanced EMA + VWAP Bands**
- FR-6.1: EMA Gradient Scoring (25 pts max, alignment quality + slope)
- FR-6.2: VWAP with ±1SD/±2SD Bands
- FR-6.3: VWAP Pullback Detection (+10 bonus, confluence with S/R +5)

**PHASE 7: Dynamic Exit System (6 Priority Levels)**
- FR-7.1: Exit Priority Framework (SL>ATR>S/R>Momentum>Dead>MaxTime)
- FR-7.2: ATR Target Exit (1.5×/2×/2.5× by timeframe)
- FR-7.3: S/R Zone Exit (0.3% tolerance)
- FR-7.4: Momentum Death (RSI extreme + volume delta flip)
- FR-7.5: Dead Trade Exit (<40% at halfway)
- FR-7.6: Max Time Exit (candles + 2 buffer)

**PHASE 8: ORB Strategy**
- FR-8.1: ORB Range Capture (9:15-9:45 AM, min 0.5% range)
- FR-8.2: Breakout Detection (volume >120%, Nifty alignment)
- FR-8.3: ORB Risk Management (SL at opposite end, target = range projected)

**PHASE 9: Order Flow Integration (30% Weight - Highest)**
- FR-9.1: OBI Calculation (5-level depth, -1 to +1 range)
- FR-9.2: Volume Delta (aggressive buy vs sell, 60s window)
- FR-9.3: OBI Gradient Scoring (>0.3 = +15pts, up to 30pts total)
- FR-9.4: Large Order Detection (>5× avg size, +5pts bonus)

**PHASE 10: Enhanced 6-Dimension Confidence Engine**
- FR-10.1: 6-D Integration (OrderFlow 30%, EMA 20%, RSI 15%, MACD 15%, SR+VWAP 10%, FII/DII 10%)
- FR-10.2: RSI Gradient (50-60 optimal = 15pts)
- FR-10.3: MACD Histogram Acceleration (increasing = 15pts)
- FR-10.4: S/R + VWAP Combined (max 15pts, confluence +5)
- FR-10.5: Enhanced Volume Profile (recency weighting, dynamic lookback)

**PHASE 11: Dashboard & UI (React + shadcn/ui)**
- FR-11.1: Authentication (JWT, 24hr sessions)
- FR-11.2: Real-Time Positions (WebSocket updates, live P&L)
- FR-11.3: Config Panel (150+ parameters, validation)
- FR-11.4: Trade History (paginated, filters, CSV export)
- FR-11.5: System Status (WS health, API latency, metrics)
- FR-11.6: Kill Switch (emergency stop, pause/resume)
- FR-11.7: Backtesting UI (job config, results, comparison)
- FR-11.8: Event Calendar UI (add/edit/delete events)

**PHASE 12: Frozen Backtesting Engine**
- FR-12.1: Historical Data Loader (FYERS API, candle reconstruction)
- FR-12.2: Frozen Logic Engine (zero lookahead, exact production logic)
- FR-12.3: Performance Metrics (win rate, P&L, Sharpe, per-pattern stats)

**PHASE 13: SEBI Compliance & Production**
- FR-13.1: Audit Trail (5-year retention, immutable logs, compliance reports)
- FR-13.2: Production Error Handling (auto-recovery, graceful degradation)
- FR-13.3: Security Hardening (encryption, SSH, firewall, SSL)
- FR-13.4: Deployment Automation (scripts, runbooks, disaster recovery)

**PHASE 14: Paper Trading Validation**
- FR-14.1: Paper Mode (simulated positions, realistic fills + slippage)
- FR-14.2: Performance Tracking (5 success criteria over 3 months)
- FR-14.3: Gradual Deployment (20%→40%→70%→100% capital phasing)

### Non-Functional Requirements

**Performance Requirements**
- NFR-P1: Order Execution Latency - Signal to order placement <500ms, pattern detection <2s per symbol, confidence scoring <1s all dimensions, total end-to-end <5s (target 2-3s)
- NFR-P2: WebSocket Throughput - Market data 20 symbols @ 1 tick/sec, depth data 100 updates/sec, order updates 10/sec, memory usage <1GB peak
- NFR-P3: Database Performance - Position queries <100ms, trade history (1000 trades) <1s, audit trail (1 month) <2s, backtest data load <10s (1 year cached)
- NFR-P4: System Startup - Watchlist load <10s, WebSocket connections <20s, historical data fetch <60s, total ready time <2 minutes at 9:10 AM

**Security Requirements**
- NFR-S1: Credential Protection - Fernet encryption for all credentials in PostgreSQL, HTTPS (TLS 1.2+) for all API communication, no credential logging (masked in logs), environment variables never hardcoded, quarterly API key rotation policy
- NFR-S2: Access Control - SSH key-only authentication, UFW firewall (ports 22, 443, 5432 internal only), Dashboard JWT session auth (24hr expiry), API rate limiting (100 req/min), fail2ban intrusion detection (5 attempts = block)

**Reliability Requirements**
- NFR-R1: System Uptime - 99.5% uptime during market hours (9:15-3:30 IST), max 2 minutes downtime per day allowed, systemd watchdog auto-restarts crashed processes, graceful degradation if Order Flow unavailable, manual recovery runbook for critical failures
- NFR-R2: Data Integrity - PostgreSQL ACID transactions, position reconciliation with broker on startup

**Scalability Requirements**
- NFR-SC1: Symbol Capacity - Current 20 active symbols, performance <5s per candle close to process all, expansion capable of 50 symbols with optimization, resource limits alert if CPU >80% or memory >1.5GB sustained
- NFR-SC2: Data Retention - Audit logs 5 years (2yr hot PostgreSQL + 3yr cold archive), historical candles 1 year in database (older on-demand from FYERS), trade history unlimited partitioned by year, backup archive S3/equivalent 90-day retention

### Additional Requirements

**From Architecture Document:**
- AR-1: Custom Greenfield Implementation - NO standard web app starter template (Next.js, T3, etc.). Uses Vite for frontend build tool only (npm create vite --template react-ts)
- AR-2: Monolithic Architecture - Single VPS deployment, all components on one instance, PostgreSQL + Backend + Frontend colocated, no microservices, no Kubernetes
- AR-3: Static IP Requirement - Required for FYERS API whitelisting and SEBI compliance tracking, audit trail association
- AR-4: Technology Stack - Python 3.11+, FastAPI 0.109+, PostgreSQL 15+, SQLAlchemy 2.0+, React 18+, shadcn/ui + Tailwind CSS, WebSocket (python-socketio), Redis for caching
- AR-5: Database Schema - Explicit schema definition with migrations, snake_case naming for tables/columns, UUID primary keys for trades/positions, JSONB for flexible data (confidence dimensions, audit metadata)
- AR-6: API Naming Conventions - RESTful endpoints, snake_case for JSON fields, camelCase forbidden, direct data responses (no nested "data" wrapper), versioning via /api/v1/ prefix
- AR-7: Concurrency Model - Hybrid asyncio (I/O operations) + threading (CPU-bound pattern detection), explicit execution_lock for timeframe priority, WebSocket in separate threads
- AR-8: Logging Architecture - Structured JSON logs, 7-day retention with daily rotation, separate audit trail table (5-year retention), Telegram alerts for ERROR+ levels
- AR-9: Error Handling Standards - Predictable error codes (TRD-xxx, RISK-xxx, BROKER-xxx), machine-readable error responses with detailed context, graceful degradation for non-critical failures
- AR-10: Testing Strategy - Unit tests for pattern detection and confidence calculations, integration tests for WebSocket→pattern→order flow, manual testing for broker API (paper trading validation), no mocks for external APIs (use paper trading)
- AR-11: CI/CD Pipeline - GitHub Actions for automated testing, frontend build verification, database migration validation, deployment via SSH + systemd restart
- AR-12: Monitoring - Prometheus metrics export, Grafana dashboards (optional post-MVP), Telegram alerting for system health, disk space monitoring with 80% alert threshold
- AR-13: Backup Strategy - Daily pg_dump backups, S3/equivalent cold archive (90-day retention), quarterly restore testing, SEBI 5-year audit trail requirement

**From UX Design Document:**
- UX-1: Dark Theme Professional Trading Terminal - TradingView/Bloomberg aesthetic, #0D1117 background, #E6EDF3 text, color-coded status (green/yellow/red)
- UX-2: Desktop-Only Optimization - No mobile responsive, minimum 1920px width assumed, leverages horizontal screen space, 3-column layouts
- UX-3: Real-Time WebSocket Updates - Position table updates every 1 second, P&L cell flash animations (500ms), status badges smooth color transitions (300ms), no layout jitter
- UX-4: Component Library - shadcn/ui (Radix UI + Tailwind CSS), copy-paste approach (components in codebase), 6 custom components (StatusBadge, PnLCell, ConfidenceChart, ExpandablePositionRow, TradingStatusBanner, KillSwitchButton)
- UX-5: Indian Number Formatting - All currency values in ₹1,23,456.78 format (not ₹123,456.78), implemented via toLocaleString('en-IN')
- UX-6: Accessibility - WCAG 2.1 AA compliance, keyboard navigation for all interactive elements, ARIA labels on icon-only buttons, screen reader announcements for real-time updates, never color alone (always icon + text)
- UX-7: 5 Screen Implementation - Dashboard (default route /), Configuration (/config), Trade History (/trades), Backtesting (/backtest), System Status (/status)
- UX-8: Kill Switch Prominence - Always visible in top-right header (48px height, red #FF1744), present on every screen, confirmation modal before execution, 2-second halt guarantee
- UX-9: Dashboard 3-Second Glance - User can determine system status in <3 seconds without reading text, green badges = all OK, expandable table rows for confidence breakdown
- UX-10: Table Interaction Patterns - Sortable columns (click header), expandable rows (click to reveal confidence chart), filters persist in URL/localStorage, color-coded P&L cells with animation

### FR Coverage Map

| Requirement | Epic | Stories | Notes |
|-------------|------|---------|-------|
| FR-0.0.1 to FR-0.0.3, FR-0.0.5 to FR-0.0.10 | Epic 1 | 1.1-1.2, 1.4-1.10 | FR-0.0.4 removed (Zerodha failover); Story 1.3 archived |
| FR-0.1.1 to FR-0.1.4 | Epic 2 | 2.1-2.6 | Shared analysis — unchanged |
| FR-0.2.1 to FR-0.2.4 | Epic 3 | 3.1-3.4 | Shared analysis — unchanged |
| FR-0.3.1 to FR-0.3.3 | Epic 3 | 3.5-3.7 | Shared analysis — unchanged |
| FR-MA.1 to FR-MA.6 | Epic 3A | 3A.1-3A.6 | NEW — Multi-account foundation |
| FR-0.4.1 to FR-0.4.8 | Epic 4 | 4.1-4.8 | Per-account risk management |
| FR-1.1 to FR-1.4 | Epic 5 | 5.1-5.4 | Stories 5.3-5.4 per-account scoped |
| FR-1.5 | Epic 14 | 14.6 | |
| FR-2.1 to FR-2.5 | Epic 6 | 6.1-6.5 | Shared analysis — unchanged |
| FR-3.1 to FR-3.5 | Epic 7 | 7.1-7.5 | Shared analysis — unchanged |
| FR-5.1 to FR-5.3 | Epic 8 | 8.1-8.3 | Shared analysis — unchanged |
| FR-6.1 to FR-6.3 | Epic 9 | 9.1-9.3 | Shared analysis — unchanged |
| FR-4.1 to FR-4.3, FR-7.1 to FR-7.3, FR-7.5, FR-7.6 | Epic 10 | 10.1-10.8 | Per-account exit execution |
| FR-7.4 | Epic 12 | 12.5 | Per-account exit scoping |
| FR-8.1 to FR-8.3 | Epic 11 | 11.1-11.3 | Story 11.3 per-account scoped |
| FR-9.1 to FR-9.4 | Epic 12 | 12.1-12.4 | Shared analysis — unchanged |
| FR-10.1 to FR-10.5 | Epic 13 | 13.1-13.5 | Shared analysis — unchanged |
| FR-11.1 to FR-11.8 | Epic 14 | 14.1-14.7 | Login (3A.6), multi-account views, per-account config, per-account + global kill switch |
| FR-12.1 to FR-12.3 | Epic 15 | 15.1-15.3 | Minor account-awareness |
| FR-13.1 to FR-13.4 | Epic 16 | 16.1-16.4 | account_id in audit trail and error handling |
| FR-14.1 to FR-14.3 | Epic 17 | 17.1-17.3 | Per-account paper trading and phased deployment |

## Epic List

**Epic 1: Infrastructure & Broker Integration**
VPS setup, database, FYERS API authentication, WebSocket connections (market data, depth, orders), logging, alerts, and dashboard backend foundation. *(Zerodha failover removed — see Sprint Change Proposal 2026-03-09.)*
- **FRs Covered:** FR-0.0.1 to FR-0.0.3, FR-0.0.5 to FR-0.0.10 (9 requirements from Phase 0.0; FR-0.0.4 removed)
- **User Outcome:** Robust infrastructure foundation with FYERS broker integration, real-time data streams, monitoring, and alert systems.

**Epic 2: Core Pattern Detection**
Candlestick pattern detection (single, dual, triple), chart patterns (reversal, continuation, breakout), special setups (fake breakout, ORB prep), and pattern priority resolution.
- **FRs Covered:** FR-0.1.1 to FR-0.1.4 (4 requirements from Phase 0.1)
- **User Outcome:** Comprehensive pattern recognition across candlestick, chart, and special setup categories.

**Epic 3: Multi-Timeframe & Base Confidence Scoring**
Independent timeframe scanning (5M/15M/1H), priority hierarchy, timeframe-specific configurations, and base confidence scoring with pattern/EMA/volume/RSI/MACD components.
- **FRs Covered:** FR-0.2.1 to FR-0.3.3 (7 requirements from Phases 0.2-0.3)
- **User Outcome:** Multi-timeframe pattern detection with intelligent prioritization and foundational confidence scoring framework.

**Epic 3A: Multi-Account Foundation**
Account management system for up to 5 FYERS broker accounts with independent authentication, per-account order WebSocket connections, account-scoped database schema, per-account configuration, and login page. Refactors Epic 1 infrastructure from single-account to multi-account. Analysis engine (Epics 2-3) remains shared — one brain, multiple hands.
- **FRs Covered:** FR-MA.1 to FR-MA.6 (6 new multi-account requirements)
- **User Outcome:** Single platform manages up to 5 FYERS demat accounts, each with independent execution, risk limits, and capital pools, while sharing one analysis engine.
- **Dependencies:** Epic 1 (refactors its broker auth, order WebSocket, and DB schema)
- **Prerequisite for:** Epic 4 (risk management needs per-account capital and positions)

**Epic 4: Risk Management Framework**
Per-account position sizing (1% risk), per-account daily loss limits (3%), per-account allocation limits (20%), per-account max positions (3), stop-loss automation, trailing stops, time-based exits, and emergency kill switch (per-account + global).
- **FRs Covered:** FR-0.4.1 to FR-0.4.8 (8 requirements from Phase 0.4)
- **User Outcome:** Comprehensive per-account risk controls protecting each account's capital independently, with automated position management and emergency safeguards. One account hitting its daily loss limit does NOT stop other accounts.
- **Dependencies:** Epic 3A (accounts table, per-account config, multi-auth)

**Epic 5: Event-Aware Trading**
Event calendar integration with adaptive confidence thresholds and position sizing based on scheduled market events.
- **FRs Covered:** FR-1.1 to FR-1.4 (4 requirements from Phase 1, excluding UI which moved to Epic 14)
- **User Outcome:** System automatically adjusts trading behavior around earnings, Fed decisions, and other high-impact events to reduce risk.

**Epic 6: Market Regime Detection**
ADX, VWAP consistency, and ATR analysis to classify market conditions (trending/ranging/volatile) and adapt strategy accordingly.
- **FRs Covered:** FR-2.1 to FR-2.5 (5 requirements from Phase 2)
- **User Outcome:** System trades differently in trending vs ranging markets, filtering patterns based on regime fit.

**Epic 7: Smart Stock Selection**
Automated watchlist builder using relative strength, liquidity filters, volatility requirements, and market cap classification.
- **FRs Covered:** FR-3.1 to FR-3.5 (5 requirements from Phase 3)
- **User Outcome:** System dynamically builds a high-quality watchlist of tradeable stocks each day without manual selection.

**Epic 8: Institutional Flow Alignment**
FII/DII data scraping and bias classification to align trades with institutional money flow.
- **FRs Covered:** FR-5.1 to FR-5.3 (3 requirements from Phase 5)
- **User Outcome:** System boosts confidence when trading with FII/DII flow and reduces exposure against institutional bias.

**Epic 9: Enhanced EMA + VWAP Scoring**
Advanced EMA gradient scoring and VWAP bands with pullback detection for higher-quality entry signals.
- **FRs Covered:** FR-6.1 to FR-6.3 (3 requirements from Phase 6)
- **User Outcome:** More precise entries at VWAP pullbacks with better EMA alignment scoring.

**Epic 10: Profit Optimization - Dynamic Exits**
6-level exit priority system with ATR targets, S/R zones, dead trade detection, and max time exits. Exit logic operates on per-account positions — each account manages its own exits independently via its own FYERS connection.
- **FRs Covered:** FR-4.1 to FR-4.3, FR-7.1, FR-7.2, FR-7.3, FR-7.5, FR-7.6 (8 requirements from Phases 4 and 7, excluding FR-7.4 which moved to Epic 12)
- **User Outcome:** System maximizes profit capture with intelligent exits based on multiple technical factors.
- **Dependencies:** Epic 3A (account-scoped positions), Epic 4 (per-account risk framework)

**Epic 11: Opening Range Breakout Strategy**
ORB range capture, breakout detection with volume confirmation, and specialized risk management for morning breakouts.
- **FRs Covered:** FR-8.1 to FR-8.3 (3 requirements from Phase 8)
- **User Outcome:** System captures high-probability morning breakout moves with proper risk controls.

**Epic 12: Order Flow Integration & Momentum Death Detection**
Market depth OBI calculation, volume delta tracking, large order detection, and momentum death exit using order flow signals.
- **FRs Covered:** FR-9.1 to FR-9.4, FR-7.4 (5 requirements from Phase 9 and FR-7.4)
- **User Outcome:** System sees real-time order flow imbalance, weights it 30% in confidence scoring, and exits on momentum death signals.

**Epic 13: Complete 6-Dimension Confidence Engine**
Full integration of all 6 confidence dimensions with proper weighting and enhanced scoring for each component.
- **FRs Covered:** FR-10.1 to FR-10.5 (5 requirements from Phase 10)
- **User Outcome:** System uses complete multi-dimensional confidence scoring for optimal trade selection.

**Epic 14: Real-Time Monitoring Dashboard**
React dashboard with authentication, real-time position monitoring, configuration panel, trade history, system status, event calendar UI, and emergency kill switch.
- **FRs Covered:** FR-11.1 to FR-11.8, FR-1.5 (9 requirements from Phase 11 and FR-1.5)
- **User Outcome:** Full visibility and control of the trading system through professional web interface with event awareness.

**Epic 15: Frozen Backtesting Engine**
Historical data loader, frozen logic engine with zero lookahead, and comprehensive performance metrics.
- **FRs Covered:** FR-12.1 to FR-12.3 (3 requirements from Phase 12)
- **User Outcome:** Validate strategy performance on historical data with production-identical logic.

**Epic 16: Production Readiness & SEBI Compliance**
5-year audit trail, error handling, security hardening, and deployment automation for live trading.
- **FRs Covered:** FR-13.1 to FR-13.4 (4 requirements from Phase 13)
- **User Outcome:** System is production-ready, secure, compliant, and recoverable from failures.

**Epic 17: Paper Trading Validation**
Paper trading mode with realistic fills, performance tracking against success criteria, and phased capital deployment.
- **FRs Covered:** FR-14.1 to FR-14.3 (3 requirements from Phase 14)
- **User Outcome:** Proven system performance in paper trading before risking real capital.

## Epic 1: Infrastructure & Broker Integration

VPS setup, database, broker authentication (FYERS/Zerodha failover), WebSocket connections (market data, depth, orders), logging, alerts, and dashboard backend foundation.

### Story 1.1: VPS Environment Provisioning & PostgreSQL Database Setup

As a system operator,
I want the VPS environment configured with required dependencies and core database schema,
So that the trading system has a stable foundation to run 24/7.

**Acceptance Criteria:**

**Given** a fresh VPS instance with root access
**When** I run the environment setup script
**Then** Python 3.11+, PostgreSQL 15+, Redis, and system dependencies are installed
**And** firewall rules allow only ports 22 (SSH), 443 (HTTPS), and 5432 (PostgreSQL internal)
**And** systemd is configured with watchdog for auto-restart
**And** the `credentials` table exists with columns: id (UUID), broker_name (TEXT), api_key_encrypted (TEXT), api_secret_encrypted (TEXT), created_at (TIMESTAMP)
**And** the `system_config` table exists for storing 150+ configuration parameters
**And** encryption keys are generated using Fernet and stored in environment variables

### Story 1.2: FYERS API Authentication Module

As a trader,
I want the system to authenticate with FYERS API on startup,
So that it can place orders and receive market data.

**Acceptance Criteria:**

**Given** FYERS API credentials are stored encrypted in the database
**When** the system starts at 9:10 AM IST
**Then** the authentication module decrypts credentials and obtains an access token
**And** the token is valid for the trading day
**And** authentication failures trigger Telegram alerts
**And** the system retries authentication 3 times with exponential backoff before failing

### Story 1.3: ~~Zerodha Kite Failover Authentication~~ [ARCHIVED]

> **ARCHIVED (2026-03-09):** Removed as part of multi-account sprint change. With 5 FYERS accounts, per-account Zerodha failover adds excessive complexity. FYERS is the sole broker. Can be resurrected as a separate epic if failover is needed in the future.
>
> **Original Story:** As a trader, I want Zerodha Kite as a backup broker, so that trading continues if FYERS is unavailable.

### Story 1.4: Market Data WebSocket Connection Manager

As a trading algorithm,
I want real-time tick data for 20 symbols via WebSocket,
So that I can detect patterns as candles close.

**Acceptance Criteria:**

**Given** the broker is authenticated and watchlist contains 20 symbols
**When** the WebSocket manager starts
**Then** it subscribes to tick data for all 20 symbols
**And** it processes up to 20 ticks/second with <100ms latency
**And** disconnections trigger automatic reconnection with exponential backoff
**And** connection health is monitored and displayed in System Status dashboard

### Story 1.5: Market Depth WebSocket for Order Flow

As a trading algorithm,
I want 5-level market depth data via WebSocket,
So that I can calculate Order Book Imbalance (OBI) for Phase 9.

**Acceptance Criteria:**

**Given** the broker supports market depth streaming
**When** a symbol is added to the active positions or watchlist
**Then** the system subscribes to 5-level depth data for that symbol
**And** depth updates are processed at 100 updates/second
**And** OBI calculation (Phase 9) can access current bid/ask quantities at 5 levels
**And** depth subscriptions are cleaned up when positions are closed

### Story 1.6: Order Updates WebSocket Connection

As a trader,
I want real-time order status updates,
So that I know when my orders are filled, rejected, or pending.

**Acceptance Criteria:**

**Given** the system places orders via the broker API
**When** an order status changes (pending → filled, rejected, etc.)
**Then** the order updates WebSocket receives the event within 2 seconds
**And** the `positions` table is updated with filled price and quantity
**And** the Dashboard displays updated position status immediately
**And** order rejections trigger ERROR-level Telegram alerts

### Story 1.7: Structured Logging with Audit Trail

As a system operator,
I want all trading decisions logged with structured JSON,
So that I can debug issues and maintain SEBI compliance.

**Acceptance Criteria:**

**Given** any system component performs an action
**When** a trade decision, pattern detection, or order is executed
**Then** a JSON log entry is written with timestamp, component, action, and context
**And** logs are rotated daily with 7-day retention
**And** a separate `audit_trail` table stores trade decisions for 5 years with account_id for per-account audit filtering
**And** compliance reports can be generated per account or across all accounts
**And** audit logs include: pattern detected, confidence score breakdown, entry/exit reasons
**And** credentials are never logged (masked in log output)

### Story 1.8: Telegram and Discord Alert Integration

As a trader,
I want critical alerts sent to Telegram and Discord,
So that I'm notified of errors, opportunities, and system status.

**Acceptance Criteria:**

**Given** Telegram bot token and Discord webhook are configured
**When** an ERROR-level event occurs (authentication failure, order rejection, kill switch activation)
**Then** an alert is sent to both Telegram and Discord within 5 seconds
**And** pattern detection signals are sent at INFO level with confidence score
**And** daily summary (P&L, win rate, trades) is sent at 3:30 PM IST
**And** alert failures do not crash the main trading loop

### Story 1.9: Dashboard Backend FastAPI Foundation

As a dashboard user,
I want a FastAPI backend serving real-time data,
So that the React frontend can display positions and system status.

**Acceptance Criteria:**

**Given** FastAPI 0.109+ is installed
**When** the backend service starts
**Then** it exposes REST endpoints at `/api/v1/` for positions, config, trades, status
**And** it serves a WebSocket endpoint at `/ws` for real-time position updates
**And** CORS is configured to allow the React frontend origin
**And** the API uses snake_case for all JSON field names (no camelCase)
**And** all endpoints require JWT authentication (implemented in Story 1.10)

### Story 1.10: Basic JWT Authentication for API Endpoints

As a system operator,
I want API endpoints protected with JWT authentication,
So that only authorized access to the trading system is allowed.

**Acceptance Criteria:**

**Given** the FastAPI backend is running with JWT middleware configured
**When** a client attempts to access any `/api/v1/` endpoint (except `/api/v1/auth/token`)
**Then** the request must include a valid JWT token in the `Authorization: Bearer <token>` header
**And** the token is validated against the JWT_SECRET_KEY from environment variables
**And** tokens expire after 24 hours from issuance
**And** expired or invalid tokens return HTTP 401 Unauthorized with error message "Invalid or expired token"
**And** missing Authorization header returns HTTP 401 Unauthorized with error message "Authentication required"
**And** the `/api/v1/auth/token` endpoint exists for obtaining tokens
**And** POST to `/api/v1/auth/token` with `{"username": "admin", "password": "<password>"}` returns `{"access_token": "<jwt>", "token_type": "bearer", "expires_in": 86400}`
**And** admin credentials are stored in environment variables: `ADMIN_USERNAME` and `ADMIN_PASSWORD_HASH`
**And** passwords are hashed using bcrypt before comparison
**And** failed login attempts (wrong credentials) return HTTP 401 Unauthorized with error message "Invalid credentials"
**And** the WebSocket endpoint at `/ws` also validates JWT tokens via query parameter `?token=<jwt>`
**And** session persists across browser refresh by storing token in localStorage (frontend implementation in Epic 14)
**And** Epic 14 will add UI login form and enhanced user management (current: API-based auth only)

**Implementation Notes:**
- Use FastAPI's HTTPBearer security scheme from `fastapi.security`
- JWT library: `python-jose[cryptography]` for token generation/validation
- Token payload includes: `{"sub": username, "exp": expiry_timestamp, "iat": issued_at_timestamp}`
- Secret key must be at least 32 characters (generated on first run if not in .env)
- Rate limiting: max 5 login attempts per minute per IP (basic protection)
- Credentials stored in `.env` file (not committed to git, added to .gitignore)
- Epic 14 will enhance this with: UI login page, user management, role-based access control

**Error Handling:**
- Missing JWT_SECRET_KEY in environment: Log CRITICAL error and exit on startup
- Malformed JWT token: Return HTTP 401 with "Invalid token format"
- Token validation library errors: Return HTTP 500 with "Authentication service error"

**Dependencies:**
- Requires Story 1.9 (FastAPI backend foundation)
- Environment variable management from Story 1.1

## Epic 2: Core Pattern Detection

Candlestick pattern detection (single, dual, triple), chart patterns (reversal, continuation, breakout), special setups (fake breakout, ORB prep), and pattern priority resolution.

### Story 2.1: Single Candlestick Pattern Detection

As a trading algorithm,
I want to detect single-candle patterns (Hammer, Shooting Star, Doji, Marubozu),
So that I can identify potential reversal or continuation signals.

**Acceptance Criteria:**

**Given** a completed candle with OHLC data
**When** the pattern detection engine analyzes it
**Then** it identifies Hammer (small body, long lower shadow, minimal upper shadow)
**And** it identifies Shooting Star (small body, long upper shadow, minimal lower shadow)
**And** it identifies Doji (open ≈ close, ±0.1% tolerance)
**And** it identifies Marubozu (body >90% of total range, minimal wicks)
**And** each pattern includes a base confidence score (0-100)

### Story 2.2: Dual Candlestick Pattern Detection

As a trading algorithm,
I want to detect two-candle patterns (Engulfing, Piercing, Dark Cloud),
So that I can capture stronger reversal signals.

**Acceptance Criteria:**

**Given** two consecutive completed candles
**When** the pattern detection engine analyzes them
**Then** it identifies Bullish Engulfing (green candle fully engulfs prior red candle)
**And** it identifies Bearish Engulfing (red candle fully engulfs prior green candle)
**And** it identifies Piercing Pattern (green candle opens below prior close, closes >50% into prior body)
**And** it identifies Dark Cloud Cover (red candle opens above prior close, closes >50% into prior body)
**And** each pattern has higher base confidence than single-candle patterns (+10 pts)

### Story 2.3: Triple Candlestick Pattern Detection

As a trading algorithm,
I want to detect three-candle patterns (Morning Star, Evening Star, Three White Soldiers),
So that I can identify the strongest reversal and trend signals.

**Acceptance Criteria:**

**Given** three consecutive completed candles
**When** the pattern detection engine analyzes them
**Then** it identifies Morning Star (red → doji/small → green, bullish reversal)
**And** it identifies Evening Star (green → doji/small → red, bearish reversal)
**And** it identifies Three White Soldiers (3 consecutive strong green candles, bullish trend)
**And** it identifies Three Black Crows (3 consecutive strong red candles, bearish trend)
**And** each pattern has the highest base confidence (+20 pts over single-candle)

### Story 2.4: Chart Pattern Detection (Double Top/Bottom, H&S, Triangles)

As a trading algorithm,
I want to detect chart patterns (Double Top/Bottom, Head & Shoulders, Triangles),
So that I can trade breakouts and reversals beyond candlestick patterns.

**Acceptance Criteria:**

**Given** 20-50 historical candles for a symbol
**When** the chart pattern analyzer evaluates them
**Then** it identifies Double Top (two peaks at similar price, valley between)
**And** it identifies Double Bottom (two troughs at similar price, peak between)
**And** it identifies Head & Shoulders (left shoulder, head, right shoulder pattern)
**And** it identifies Triangle Breakout (converging trendlines with breakout confirmation)
**And** each pattern includes support/resistance levels for entry/exit

### Story 2.5: Fake Breakout Reversal Detection

As a trading algorithm,
I want to detect fake breakout reversals,
So that I can trade when price breaks a level but immediately reverses.

**Acceptance Criteria:**

**Given** price breaks a support or resistance level
**When** the fake breakout detector monitors price action
**Then** it flags a Fake Breakout Reversal if price breaks the level but closes back within the range on the same or next candle
**And** the pattern includes the broken level, reversal confirmation candle, and direction
**And** fake breakout patterns receive high confidence scores due to trapped traders

**Additional Requirement (added 2026-03-08):**

**Given** the PatternDetector module has hardcoded thresholds and confidence scores
**When** Story 2.5 is implemented
**Then** ALL PatternDetector thresholds and base confidence scores are made configurable via the system_config table (exists from Story 1.1)
**And** default values are seeded in `database/seeds/system_config.sql`
**And** PatternDetector loads config from DB on init, with current hardcoded values as fallback defaults
**And** the UI config panel (Epic 14) will expose these values for editing

Affected constants to make configurable:
- Detection thresholds: SMALL_BODY_MAX_RATIO, LONG_SHADOW_MIN_RATIO, SHORT_SHADOW_MAX_RATIO, DOJI_TOLERANCE, MARUBOZU_BODY_MIN_RATIO
- Dual thresholds: PIERCING_PENETRATION_RATIO
- Triple thresholds: STAR_FIRST_BODY_MIN_RATIO, STAR_SMALL_BODY_RATIO, STAR_PENETRATION_RATIO, SOLDIERS_MIN_BODY_RATIO
- Chart thresholds: SWING_WINDOW_SIZE, PRICE_SIMILARITY_TOLERANCE, SHOULDER_HEIGHT_TOLERANCE, MIN_CHART_PATTERN_CANDLES, MAX_CHART_PATTERN_CANDLES, TRIANGLE_MIN_TOUCH_POINTS
- All base confidence scores: HAMMER(55), SHOOTING_STAR(55), DOJI(40), MARUBOZU(60), dual(65), triple(75), chart(80)
- Fake breakout thresholds and confidence (new in this story)

### Story 2.6: ORB Setup Preparation

As a trading algorithm,
I want to prepare Opening Range Breakout setups during 9:15-9:45 AM,
So that the ORB strategy (Epic 11) can trade breakouts.

**Acceptance Criteria:**

**Given** market opens at 9:15 AM IST
**When** the ORB preparation module monitors the opening 30 minutes
**Then** it captures high and low for each watchlist symbol
**And** ORB range data is stored for use by Epic 11 ORB Strategy
**And** the setup includes range %, breakout levels, and time validity

## Epic 3: Multi-Timeframe & Base Confidence Scoring

Independent timeframe scanning (5M/15M/1H), priority hierarchy, timeframe-specific configurations, and base confidence scoring with pattern/EMA/volume/RSI/MACD components.

### Story 3.1: Independent Timeframe Scanning Loops

As a trading algorithm,
I want separate scanning loops for 5M, 15M, and 1H timeframes,
So that I can detect patterns on multiple timeframes simultaneously.

**Acceptance Criteria:**

**Given** the system is running during market hours
**When** a candle closes on any timeframe
**Then** the corresponding timeframe loop (5M/15M/1H) triggers pattern detection
**And** each loop runs independently in separate threads
**And** candle close detection has <2 second latency from actual close time
**And** the system processes all 20 symbols within 5 seconds per candle close

### Story 3.2: Timeframe Priority Hierarchy Enforcement

As a trading algorithm,
I want 1H patterns to override 15M patterns, and 15M to override 5M,
So that higher-timeframe signals take precedence in trade decisions.

**Acceptance Criteria:**

**Given** patterns are detected on multiple timeframes for the same symbol
**When** the system evaluates trade entry
**Then** a 1H pattern blocks conflicting 15M and 5M signals
**And** a 15M pattern blocks conflicting 5M signals
**And** lower-timeframe patterns are only traded if no higher-timeframe conflict exists
**And** the execution_lock ensures only one timeframe can place an order at a time

### Story 3.3: Timeframe-Specific Exit Windows

As a trading algorithm,
I want different exit windows for each timeframe (5M=15min, 15M=60min, 1H=4hr),
So that positions match the timeframe's expected duration.

**Acceptance Criteria:**

**Given** a position is opened on a specific timeframe
**When** the position reaches its timeframe's maximum duration
**Then** 5M positions exit after 15 minutes (3 candles) if no other exit triggered
**And** 15M positions exit after 60 minutes (4 candles) if no other exit triggered
**And** 1H positions exit after 4 hours (4 candles) if no other exit triggered
**And** time-based exits are logged with reason "MAX_TIME_EXIT"

### Story 3.4: Timeframe-Specific EMA Configuration

As a trading algorithm,
I want different EMA periods for each timeframe (5M=20/50, 15M=13/26, 1H=9/21),
So that EMAs align with typical technical analysis for that timeframe.

**Acceptance Criteria:**

**Given** a timeframe scanning loop is calculating indicators
**When** it computes EMAs for pattern confirmation
**Then** 5M uses 20-period and 50-period EMAs
**And** 15M uses 13-period and 26-period EMAs
**And** 1H uses 9-period and 21-period EMAs
**And** EMA values are stored in the candle data cache for reuse

### Story 3.5: Base Confidence Score Calculation

As a trading algorithm,
I want a base confidence score combining pattern strength, EMA alignment, and volume,
So that I only trade high-quality setups.

**Acceptance Criteria:**

**Given** a pattern is detected with EMA and volume data
**When** the base confidence scorer evaluates it
**Then** pattern type contributes 0-40 points (single=20, dual=30, triple=40)
**And** EMA alignment contributes 0-20 points (price above both EMAs=20, mixed=10, below=0)
**And** volume contributes 0-10 points (>150% avg=10, >100%=5, <100%=0)
**And** total base confidence is summed (max 70 points in Phase 0.3)
**And** confidence <50 blocks trade entry

### Story 3.6: RSI and MACD Basic Scoring

As a trading algorithm,
I want RSI and MACD to contribute to confidence scoring,
So that momentum indicators validate pattern signals.

**Acceptance Criteria:**

**Given** RSI and MACD are calculated for the symbol
**When** the confidence scorer evaluates momentum
**Then** RSI in 40-60 range adds +10 points (neutral momentum)
**And** RSI >70 (overbought) or <30 (oversold) adds 0 points
**And** MACD histogram increasing adds +10 points
**And** MACD histogram decreasing adds 0 points
**And** RSI + MACD can contribute max 20 points to base confidence

### Story 3.7: Confidence Threshold Enforcement

As a trading algorithm,
I want trades blocked if confidence score <50,
So that only high-probability setups are traded.

**Acceptance Criteria:**

**Given** a pattern is detected with calculated confidence score
**When** the trade entry logic evaluates the signal
**Then** confidence <50 blocks the trade and logs "CONFIDENCE_TOO_LOW"
**And** confidence 50-70 allows entry with normal position size
**And** confidence >70 allows entry with +20% position size (within risk limits)
**And** blocked trades are visible in Dashboard with reason

## Epic 3A: Multi-Account Foundation

Account management system for up to 5 FYERS broker accounts with independent authentication, order execution, and configuration. Refactors single-account Epic 1 infrastructure to support N accounts while preserving shared analysis engine (Epics 2-3).

### Story 3A.1: Accounts Table and Account Management API

As a system operator,
I want a database table for broker accounts and CRUD API endpoints,
So that I can register and manage up to 5 FYERS accounts.

**Acceptance Criteria:**

**Given** the system database is running
**When** the accounts table migration runs
**Then** an `accounts` table is created with columns: id (UUID), account_name (TEXT, unique), broker (TEXT, default 'fyers'), fyers_app_id (TEXT), api_key_encrypted (TEXT), api_secret_encrypted (TEXT), capital_amount (DECIMAL), is_active (BOOLEAN, default FALSE), auth_status (TEXT, default 'disconnected'), created_at (TIMESTAMP), updated_at (TIMESTAMP)
**And** a maximum of 5 accounts can be created (enforced at API level)
**And** REST endpoints exist: GET `/api/v1/accounts` (list all), POST `/api/v1/accounts` (create), GET `/api/v1/accounts/{id}` (detail), PATCH `/api/v1/accounts/{id}` (update), DELETE `/api/v1/accounts/{id}` (soft-delete)
**And** all endpoints require JWT authentication (Story 1.10)
**And** credential fields are encrypted using Fernet before storage (Story 1.1 pattern)
**And** a default "primary" account is seeded to maintain backward compatibility with existing tests

**Implementation Notes:**
- Default account ensures all existing 733 tests continue to pass without modification
- Account credentials follow the same Fernet encryption pattern from Story 1.1
- Soft-delete sets is_active=FALSE rather than removing the row

### Story 3A.2: Multi-Account FYERS Authentication

As a trader,
I want each FYERS account to authenticate independently on startup,
So that all accounts can trade simultaneously.

**Acceptance Criteria:**

**Given** 1-5 accounts exist in the accounts table with stored credentials
**When** the system starts at 9:10 AM IST
**Then** authentication runs for each active account independently
**And** each account obtains its own FYERS access token
**And** one account's auth failure does NOT block other accounts from authenticating
**And** auth_status in accounts table is updated to 'connected' (success) or 'error' (failure) per account
**And** failed accounts retry 3 times with exponential backoff, then mark as 'error'
**And** Telegram alert includes account_name: "Auth failed for [account_name]: [error]"
**And** the system proceeds with whichever accounts successfully authenticate
**And** existing single-account FYERS auth code (Story 1.2) is refactored, not duplicated

**Implementation Notes:**
- Refactors `backend/core/broker/fyers_auth.py` to accept account_id parameter
- Auth tokens stored in-memory keyed by account_id
- Parallel authentication using asyncio.gather for faster startup

### Story 3A.3: Per-Account Order WebSocket Connections

As a trading algorithm,
I want each account to have its own order updates WebSocket,
So that order fills and rejections are tracked independently per account.

**Acceptance Criteria:**

**Given** N accounts are authenticated (1 ≤ N ≤ 5)
**When** the order WebSocket manager starts
**Then** it opens one order WebSocket connection per authenticated account (wss://api.fyers.in/orders-ws/v2)
**And** each connection uses that account's auth token
**And** order updates route to the correct account's position tracker
**And** one account's WebSocket disconnection does NOT affect other accounts' connections
**And** each connection has independent reconnection with exponential backoff
**And** connection health is tracked per account (healthy/reconnecting/disconnected)
**And** System Status dashboard shows per-account WebSocket status

**Implementation Notes:**
- Refactors `backend/core/websocket_manager.py` order WebSocket section
- Market data WebSocket (SymbolUpdate) and depth WebSocket (DepthUpdate) remain SHARED — single connection serving all accounts
- Only ORDER WebSocket is per-account (each account has its own orders)

### Story 3A.4: Account-Scoped Database Schema Migration

As a system operator,
I want account_id added to positions, trades, orders, and audit tables,
So that all execution data is tracked per account.

**Acceptance Criteria:**

**Given** the accounts table exists (Story 3A.1)
**When** the schema migration runs
**Then** `account_id` (UUID, FK to accounts.id) is added to: positions, trades, orders, daily_pnl, audit_trail
**And** a default account record exists so `account_id` has a valid FK target for existing data
**And** existing rows are migrated to reference the default account
**And** all existing queries continue to work (backward compatible — default account_id applied where missing)
**And** indexes are added on account_id for query performance
**And** all 733+ existing tests pass without modification (default account used implicitly)

**Implementation Notes:**
- Migration must be reversible
- Default account created in Story 3A.1 serves as FK target for legacy data
- New queries should always include account_id filter; legacy queries work via default

### Story 3A.5: Per-Account Configuration System

As a system operator,
I want account-specific configuration (capital, risk limits) separated from shared analysis configuration,
So that each account can have different risk parameters while sharing pattern detection settings.

**Acceptance Criteria:**

**Given** the accounts table exists and system_config table contains 150+ parameters
**When** the configuration system loads
**Then** parameters are classified as SHARED (analysis, patterns, indicators) or PER-ACCOUNT (capital, risk limits, position sizing)
**And** a new `account_config` table exists with columns: id, account_id (FK), parameter_name, parameter_value, data_type — mirroring system_config structure
**And** per-account config overrides shared defaults (account_config > system_config for per-account params)
**And** API endpoints exist: GET `/api/v1/accounts/{id}/config`, PATCH `/api/v1/accounts/{id}/config`
**And** shared config remains at `/api/v1/config` (unchanged from Story 1.9)
**And** per-account parameters include at minimum: capital_amount, risk_per_trade_pct, daily_loss_limit_pct, max_symbol_allocation_pct, max_open_positions
**And** each account defaults to shared config values until explicitly overridden

**Implementation Notes:**
- Shared parameters: all confidence scoring, pattern detection, EMA/VWAP, RSI/MACD, market regime, stock selection, timeframe settings
- Per-account parameters: capital, risk percentages, position limits, trading enabled/disabled
- Config resolution: check account_config first, fall back to system_config

### Story 3A.6: Login Page and Account Management Dashboard

As a system operator,
I want a login page and account management UI,
So that I can securely access the system and connect/disconnect FYERS accounts.

**Acceptance Criteria:**

**Given** the React frontend is running
**When** I navigate to any route without a valid JWT token
**Then** I am redirected to `/login`
**And** the login page displays username/password form (single admin user — Amit)
**And** successful login stores JWT in localStorage and redirects to Dashboard (/)
**And** failed login shows "Invalid credentials" error
**And** after login, the header displays a user menu with "Account Management" and "Logout" options
**When** I navigate to `/accounts` (or Account Management section)
**Then** I see a list of configured FYERS accounts with: account_name, auth_status (connected/disconnected/error), capital_amount, is_active toggle
**And** I can add a new account (up to 5): enter account_name, FYERS app_id, API key, API secret, capital amount
**And** I can connect/disconnect individual accounts (triggers auth flow per Story 3A.2)
**And** I can edit account details (capital amount, credentials)
**And** I can start/stop trading per account independently (is_active toggle)
**And** a "Start All" / "Stop All" button controls all accounts simultaneously
**And** credentials are never displayed in plaintext after initial entry (masked with *****)

**Implementation Notes:**
- This pulls the login page forward from Epic 14, Story 14.1
- Epic 14 Story 14.1 will be modified to focus only on the positions table + WebSocket updates (login already implemented here)
- Uses shadcn/ui components consistent with UX spec (dark theme, #0D1117 background)
- Account management can be a section within the existing Dashboard layout or a dedicated /accounts route

## Epic 4: Risk Management Framework

Per-account position sizing (1% risk), per-account daily loss limits (3%), per-account allocation limits (20%), per-account max positions (3), stop-loss automation, trailing stops, time-based exits, and emergency kill switch (per-account + global). All risk limits are evaluated independently per account using that account's capital and configuration (Epic 3A).

### Story 4.1: Position Sizing with 1% Risk Per Trade

As a trading algorithm,
I want position size calculated to risk exactly 1% of the account's capital per trade,
So that no single loss significantly impacts any individual account.

**Acceptance Criteria:**

**Given** a trading signal is distributed to an active account and that account's capital and risk config are loaded
**When** the system sizes a position for that account
**Then** position size = (Account Capital * risk_per_trade_pct) / (Entry - StopLoss), where risk_per_trade_pct defaults to 0.01 but is configurable per account (Story 3A.5)
**And** position size respects that account's per-stock allocation limit (Story 4.3)
**And** position size respects that account's max open positions limit (Story 4.4)
**And** calculated position size is rounded to valid lot sizes for the broker
**And** position sizing uses the specific account's FYERS connection for order placement
**And** the position record includes account_id (Story 3A.4)

### Story 4.2: Daily Loss Limit Enforcement (3% Max)

As a risk manager,
I want trading halted for a specific account if its daily loss reaches 3% of that account's capital,
So that catastrophic loss days are prevented per account without affecting other accounts.

**Acceptance Criteria:**

**Given** the system is tracking realized P&L per account for the day
**When** an account's cumulative daily loss reaches its daily_loss_limit_pct (default -3%) of that account's starting capital
**Then** that account is paused — no new trades for that account for the remainder of the day
**And** OTHER accounts continue trading normally (account isolation)
**And** the paused account's existing positions remain open with stop-losses active
**And** Telegram alert includes account name: "DAILY LOSS LIMIT REACHED for [account_name]: -3%, account halted"
**And** Dashboard displays per-account "HALTED - Daily Loss Limit" status badge
**And** daily_pnl records include account_id (Story 3A.4)

### Story 4.3: Per-Stock Allocation Limit (20% Max)

As a risk manager,
I want no more than 20% of an account's capital allocated to a single stock,
So that concentration risk is limited per account.

**Acceptance Criteria:**

**Given** an account's capital is known and a new position is being sized for that account
**When** the position size is calculated
**Then** the system checks that account's total exposure to that symbol (including open positions for that account only)
**And** position size is capped such that total symbol exposure ≤ that account's max_symbol_allocation_pct (default 20%) of that account's capital
**And** if the cap is hit, the trade is either sized down or blocked for that account
**And** blocked trades log reason: "MAX_SYMBOL_ALLOCATION_REACHED" with account_name
**And** the same stock can be held by multiple accounts simultaneously (each account's allocation is independent)

### Story 4.4: Max Open Positions Limit (3 Concurrent)

As a risk manager,
I want no more than 3 positions open simultaneously per account,
So that each account remains manageable and focused.

**Acceptance Criteria:**

**Given** an account has open positions
**When** a new trade signal is distributed to that account
**Then** the system counts that account's current open positions
**And** if count ≥ that account's max_open_positions (default 3), the new trade is blocked for that account
**And** blocked trade logs reason: "MAX_OPEN_POSITIONS_REACHED" with account_name
**And** Dashboard displays open position count per account
**And** other accounts with available capacity can still take the same trade signal

### Story 4.5: Stop-Loss Calculation and Order Placement

As a trading algorithm,
I want stop-loss automatically calculated and placed with every entry order,
So that downside risk is always defined.

**Acceptance Criteria:**

**Given** a trade entry is approved with a detected pattern
**When** the entry order is placed
**Then** stop-loss is set at pattern-specific level (e.g., below Hammer low, above Shooting Star high)
**And** stop-loss is placed as a broker stop-loss order (not just tracked in code)
**And** stop-loss order ID is stored in the `positions` table
**And** stop-loss failures (order rejection) trigger ERROR-level alerts and position is closed immediately at market
**And** stop-loss orders are placed via the specific account's FYERS connection
**And** the positions record includes account_id

### Story 4.6: Trailing Stop-Loss at 80% of Peak Profit

As a trader,
I want stop-loss to trail at 80% of peak unrealized profit,
So that I lock in most gains while allowing room for volatility.

**Acceptance Criteria:**

**Given** an open position has unrealized profit >1R (1× risk)
**When** unrealized profit reaches a new peak
**Then** stop-loss is moved to breakeven + (0.8 × peak profit)
**And** the broker stop-loss order is updated via API
**And** trailing only moves stop-loss up (long) or down (short), never against the position
**And** trailing stop updates are logged in audit trail
**And** trailing stop updates use the specific account's FYERS connection for broker order modifications
**And** trailing stop audit entries include account_id

### Story 4.7: Time-Based Exit and Auto Square-Off

As a trader,
I want all positions closed at 3:20 PM IST,
So that I don't hold overnight risk or face market close penalties.

**Acceptance Criteria:**

**Given** the system time is ≥3:20 PM IST
**When** the square-off process runs
**Then** all open positions across all accounts are closed at market price, each via its own FYERS connection
**And** stop-loss orders are canceled per account
**And** final P&L is calculated and logged per account
**And** Telegram alert sends daily summary per account: account_name, P&L, win rate, trades count — plus a combined total
**And** the system stops scanning for new trades until next market open

### Story 4.8: Emergency Kill Switch (Dashboard & Telegram)

As a trader,
I want emergency kill switches at both per-account and global levels,
So that I can halt a single account or all accounts instantly in emergencies.

**Acceptance Criteria:**

**Given** the system is running and one or more accounts are trading
**When** a per-account kill switch is triggered (Dashboard per-account stop button or Telegram `/kill [account_name]`)
**Then** that account pauses within 2 seconds — no new trades for that account
**And** other accounts continue trading normally
**And** the stopped account's open positions remain untouched (stop-losses active)
**And** Dashboard shows per-account "STOPPED" status badge
**And** Telegram confirms: "Kill switch activated for [account_name]. Open positions remain."
**When** the global kill switch is triggered (Dashboard "STOP ALL" button or Telegram `/killall`)
**Then** ALL accounts pause within 2 seconds
**And** Dashboard displays "EMERGENCY STOP — ALL ACCOUNTS" banner in red
**And** Telegram confirms: "Global kill switch activated. All accounts halted."
**And** trading can resume per-account or globally via Dashboard "Resume" / "Resume All" actions

## Epic 5: Event-Aware Trading

Integrate event calendar to dynamically adjust confidence thresholds and position sizing around high-impact market events.

### Story 5.1: Event Calendar Database and Management API

As a trader,
I want to manage a calendar of market events (earnings, Fed decisions, RBI policy),
So that the system knows when to adjust trading behavior.

**Acceptance Criteria:**

**Given** the database schema includes an `events` table
**When** I create an event via API or Dashboard
**Then** the event is stored with: date, time, symbol (or "ALL"), event_type (EARNINGS, FED_DECISION, RBI_POLICY), impact_level (HIGH, MEDIUM, LOW)
**And** the API endpoint `/api/v1/events` supports CRUD operations
**And** events can be queried by date range and symbol
**And** the Dashboard (Epic 14) displays upcoming events

### Story 5.2: Event-Based Confidence Threshold Increase

As a risk manager,
I want confidence threshold raised during high-impact events,
So that only the strongest signals are traded in volatile periods.

**Acceptance Criteria:**

**Given** an event with impact_level=HIGH is scheduled within 24 hours
**When** the confidence scorer evaluates a trade signal
**Then** the minimum confidence threshold increases from 50 to 65
**And** signals with confidence 50-64 are blocked with reason "EVENT_CONFIDENCE_TOO_LOW"
**And** the threshold adjustment is logged in audit trail

### Story 5.3: Event-Based Position Size Reduction

As a risk manager,
I want position sizes reduced by 50% during high-impact events,
So that risk exposure is lower during uncertainty.

**Acceptance Criteria:**

**Given** an event with impact_level=HIGH is scheduled within 24 hours
**When** the position sizing module calculates quantity
**Then** the calculated size is multiplied by 0.5 before order placement
**And** the reduction is logged with reason "EVENT_SIZE_REDUCTION"
**And** the Dashboard displays "Event Mode: 50% Position Sizing" indicator
**And** position size reduction is applied using the specific account's capital and position sizing config

### Story 5.4: US Fed Decision Trading Block (First 30 Minutes)

As a risk manager,
I want trading completely halted for 30 minutes after US Fed decisions,
So that whipsaw moves don't trigger false signals.

**Acceptance Criteria:**

**Given** an event with event_type=FED_DECISION is scheduled
**When** the event time is reached
**Then** all scanning loops are paused for 30 minutes
**And** no new trades are allowed for any account during this period
**And** existing positions across all accounts remain open with stop-losses active
**And** Telegram alert: "Fed decision block: trading paused for 30 minutes"
**And** trading auto-resumes after 30 minutes

## Epic 6: Market Regime Detection

Classify market conditions (trending/ranging/volatile) using ADX, VWAP consistency, and ATR to adapt trading strategy.

### Story 6.1: ADX Calculation for Trend Strength

As a trading algorithm,
I want ADX (Average Directional Index) calculated for each symbol,
So that I can measure trend strength.

**Acceptance Criteria:**

**Given** sufficient candle history (minimum 14 periods) exists for a symbol
**When** the indicator engine calculates ADX
**Then** it computes +DI, -DI, and ADX using 14-period default
**And** ADX values are cached and updated on each candle close
**And** ADX >25 indicates strong trend, ADX <20 indicates weak trend/range
**And** ADX values are stored for regime classification

### Story 6.2: VWAP Consistency Analysis for Range Detection

As a trading algorithm,
I want VWAP consistency analyzed over a rolling window,
So that I can detect ranging markets.

**Acceptance Criteria:**

**Given** VWAP is calculated for each candle
**When** the regime detector evaluates VWAP behavior
**Then** it measures % of time price stayed within ±1% of VWAP over last 20 candles
**And** if price stayed within ±1% for >70% of candles, market is classified as RANGING
**And** if price frequently breaks ±2% from VWAP, market is classified as TRENDING
**And** VWAP consistency metric is stored per symbol

### Story 6.3: ATR Volatility Classification

As a trading algorithm,
I want ATR (Average True Range) to classify volatility as LOW/NORMAL/HIGH,
So that I can adjust strategy based on market conditions.

**Acceptance Criteria:**

**Given** ATR is calculated for each symbol (14-period default)
**When** the regime detector evaluates volatility
**Then** ATR as % of price (ATR%) is calculated
**And** ATR% <0.5% = LOW volatility
**And** ATR% 0.5-2% = NORMAL volatility
**And** ATR% >2% = HIGH volatility
**And** volatility classification is stored per symbol

### Story 6.4: Market Regime Classification and Storage

As a trading algorithm,
I want market regime classified as TRENDING/RANGING/VOLATILE based on ADX, VWAP, and ATR,
So that I can adapt pattern filtering.

**Acceptance Criteria:**

**Given** ADX, VWAP consistency, and ATR are calculated
**When** the regime classifier runs (every 15 minutes)
**Then** it classifies regime using this logic:
- TRENDING: ADX >25 AND VWAP consistency <50%
- RANGING: ADX <20 AND VWAP consistency >70%
- VOLATILE: ATR% >2% (overrides other classifications)
**And** regime is stored in `market_regimes` table with timestamp
**And** regime changes trigger Telegram alerts
**And** Dashboard displays current regime per symbol

### Story 6.5: Regime-Based Pattern Filtering

As a trading algorithm,
I want certain patterns filtered out based on market regime,
So that I only trade patterns suited to current conditions.

**Acceptance Criteria:**

**Given** a pattern is detected and market regime is known
**When** the trade entry logic evaluates the signal
**Then** breakout patterns (Triangle, ORB) are blocked in RANGING regime
**And** reversal patterns (Hammer, Shooting Star) are blocked in strong TRENDING regime (ADX >35)
**And** all pattern types are allowed in NORMAL regime (ADX 20-35, ATR% <2%)
**And** blocked trades log reason: "REGIME_PATTERN_MISMATCH"
**And** regime filter can be disabled via configuration for testing

## Epic 7: Smart Stock Selection

Automated watchlist builder using relative strength, liquidity, volatility, and market cap filters to select tradeable stocks daily.

### Story 7.1: Relative Strength Calculation vs Nifty 50

As a watchlist builder,
I want each stock's relative strength vs Nifty 50 calculated,
So that I can focus on outperforming stocks.

**Acceptance Criteria:**

**Given** the system has access to Nifty 50 index data and individual stock data
**When** the watchlist builder runs (once daily at 9:00 AM)
**Then** it calculates 5-day % change for each candidate stock
**And** it calculates 5-day % change for Nifty 50 index
**And** Relative Strength = (Stock 5D % change) - (Nifty 5D % change)
**And** stocks with RS >+5% are scored higher (strong relative strength)
**And** stocks with RS <-5% are excluded from watchlist

### Story 7.2: Liquidity Filter (Minimum Average Daily Volume)

As a watchlist builder,
I want stocks filtered by minimum average daily volume,
So that I only trade liquid stocks with tight spreads.

**Acceptance Criteria:**

**Given** historical volume data is available for candidate stocks
**When** the liquidity filter evaluates a stock
**Then** it calculates 20-day average daily volume (ADV)
**And** stocks with ADV <500,000 shares are excluded
**And** stocks with ADV >1,000,000 shares receive bonus scoring points
**And** liquidity threshold is configurable via system_config table

### Story 7.3: ATR% Volatility Filter (Minimum Daily Range)

As a watchlist builder,
I want stocks filtered by minimum ATR% (volatility),
So that I focus on stocks with sufficient price movement for profit.

**Acceptance Criteria:**

**Given** ATR is calculated for candidate stocks
**When** the volatility filter evaluates a stock
**Then** it calculates ATR as % of current price (ATR%)
**And** stocks with ATR% <0.5% are excluded (insufficient movement)
**And** stocks with ATR% 0.5-2% are included (ideal volatility)
**And** stocks with ATR% >3% are flagged as HIGH_VOLATILITY (allowed but with caution)
**And** ATR% threshold is configurable

### Story 7.4: Market Cap Classification and Filter

As a watchlist builder,
I want stocks classified by market cap (Large/Mid/Small),
So that I can set concentration rules per category.

**Acceptance Criteria:**

**Given** market cap data is available for stocks
**When** the watchlist builder classifies stocks
**Then** Large Cap = market cap >₹20,000 crore
**And** Mid Cap = market cap ₹5,000-₹20,000 crore
**And** Small Cap = market cap <₹5,000 crore
**And** configuration allows setting max % of watchlist per category (e.g., max 20% small cap)
**And** market cap data is refreshed weekly

### Story 7.5: Final Watchlist Scoring and Daily Selection

As a watchlist builder,
I want the top 20 stocks selected daily based on composite scoring,
So that the system trades only the best candidates.

**Acceptance Criteria:**

**Given** all filters and scores are calculated
**When** the watchlist builder finalizes the list
**Then** it scores each stock: Relative Strength (40%) + Liquidity (30%) + Volatility (20%) + Market Cap diversity (10%)
**And** the top 20 stocks by score are selected
**And** the `watchlist` table is updated with the new list (replacing previous day)
**And** the watchlist is locked at 9:10 AM and remains unchanged for the day
**And** Telegram alert sends the daily watchlist with top 5 stocks highlighted

## Epic 8: Institutional Flow Alignment

Scrape FII/DII data from NSE and adjust confidence scores to align trades with institutional money flow.

### Story 8.1: NSE FII/DII Data Scraper

As a data collector,
I want FII/DII net buy/sell data scraped from NSE daily,
So that I can track institutional flow trends.

**Acceptance Criteria:**

**Given** NSE publishes FII/DII data on their website
**When** the scraper runs daily at 6:00 PM IST (after market close)
**Then** it fetches FII and DII net cash segment data (buy - sell in ₹ crores)
**And** data is stored in `institutional_flow` table: date, fii_net, dii_net
**And** scraper handles NSE website changes gracefully (logs error if structure changes)
**And** manual data entry is supported via Dashboard if scraper fails

### Story 8.2: FII/DII Bias Classification (Consecutive Days Analysis)

As a trading algorithm,
I want FII/DII bias classified as BULLISH/BEARISH/NEUTRAL based on consecutive days of net flow,
So that I can align trades with institutional sentiment.

**Acceptance Criteria:**

**Given** FII/DII data for the last 5 trading days exists
**When** the bias classifier runs (daily at 6:30 PM, after scrape)
**Then** FII bias = BULLISH if net buying for 3+ consecutive days
**And** FII bias = BEARISH if net selling for 3+ consecutive days
**And** FII bias = NEUTRAL otherwise
**And** Same logic applies to DII independently
**And** Combined bias = BULLISH if both FII and DII are bullish, BEARISH if both bearish, else NEUTRAL
**And** bias is stored in database and displayed in Dashboard

### Story 8.3: FII/DII Confidence Score Adjustment

As a trading algorithm,
I want confidence score adjusted ±5 points based on FII/DII alignment,
So that trades with institutional flow are favored.

**Acceptance Criteria:**

**Given** FII/DII combined bias is known and a trade signal is generated
**When** the confidence scorer evaluates the signal
**Then** LONG trades get +5 points if combined bias = BULLISH
**And** SHORT trades get +5 points if combined bias = BEARISH
**And** LONG trades get -5 points if combined bias = BEARISH
**And** SHORT trades get -5 points if combined bias = BULLISH
**And** no adjustment if bias = NEUTRAL
**And** FII/DII contribution (max 10 pts in 6D engine) is tracked separately in Phase 10

## Epic 9: Enhanced EMA + VWAP Scoring

Advanced EMA gradient scoring and VWAP bands with pullback detection for higher-quality entries.

### Story 9.1: EMA Gradient Scoring (25 pts max)

As a trading algorithm,
I want EMA gradient scored based on alignment quality and slope strength,
So that I favor entries with strong directional EMA support.

**Acceptance Criteria:**

**Given** fast and slow EMAs are calculated for the timeframe
**When** the EMA gradient scorer evaluates them
**Then** it awards points for alignment: fast > slow (bullish) or fast < slow (bearish) = 15 pts
**And** it awards points for slope strength: steep slope (>0.5% per candle) = +10 pts, moderate (0.2-0.5%) = +5 pts
**And** total EMA score can reach 25 points maximum
**And** EMA score replaces the basic 20-point EMA alignment from Phase 0.3
**And** EMA gradient is visualized in Dashboard confidence breakdown

### Story 9.2: VWAP with ±1SD and ±2SD Bands

As a trading algorithm,
I want VWAP plotted with ±1 standard deviation and ±2 standard deviation bands,
So that I can identify pullback opportunities and extremes.

**Acceptance Criteria:**

**Given** VWAP is calculated intraday (reset daily at 9:15 AM)
**When** the indicator engine computes VWAP bands
**Then** it calculates standard deviation of (price - VWAP) over the same period
**And** upper/lower 1SD bands = VWAP ± 1×StdDev
**And** upper/lower 2SD bands = VWAP ± 2×StdDev
**And** bands are stored per candle and available for pullback detection
**And** Dashboard chart (if implemented) can display VWAP bands

### Story 9.3: VWAP Pullback Detection with S/R Confluence Bonus

As a trading algorithm,
I want +10 bonus points when price pulls back to VWAP, and +5 more if VWAP aligns with S/R,
So that high-probability mean-reversion entries are rewarded.

**Acceptance Criteria:**

**Given** current price and VWAP with bands are known
**When** a pattern is detected and VWAP pullback scorer evaluates it
**Then** it awards +10 pts if price is within ±0.3% of VWAP (pullback zone)
**And** it awards +5 pts bonus if VWAP level aligns with a known support/resistance zone (±0.5% tolerance)
**And** S/R zones are derived from pivot points, previous day high/low, or swing highs/lows
**And** VWAP pullback score is capped at 15 pts total
**And** this score is integrated into the 6D confidence engine (Phase 10)

## Epic 10: Profit Optimization - Dynamic Exits

6-level exit priority system with ATR targets, S/R zones, dead trade detection, and max time exits. Exit logic operates on per-account positions — each account manages its own exits independently via its own FYERS connection.

### Story 10.1: Exit Priority Framework Implementation

As a position manager,
I want a 6-level exit priority system enforced,
So that exits are triggered in the correct order of importance.

**Acceptance Criteria:**

**Given** an open position exists
**When** exit conditions are evaluated on each candle
**Then** the system checks exits in this order: (1) Stop-Loss, (2) ATR Target, (3) S/R Zone, (4) Momentum Death, (5) Dead Trade, (6) Max Time
**And** the first triggered exit is executed immediately
**And** lower-priority exits are not evaluated once a higher-priority exit triggers
**And** exit reason is logged in audit trail and displayed in Dashboard
**And** exit logic operates on the specific account's positions only (account isolation)
**And** exit orders are placed via that account's FYERS connection

### Story 10.2: 1R Profit Detection and Partial Exit

As a trader,
I want 50% of the position closed when profit reaches 1R,
So that I lock in partial gains while letting the rest run.

**Acceptance Criteria:**

**Given** an open position with known entry and stop-loss
**When** unrealized profit reaches 1R (Risk = Entry - StopLoss, Profit = 1×Risk)
**Then** 50% of the position quantity is sold at market
**And** the `positions` table is updated: partial_exit_qty, partial_exit_price, partial_exit_time
**And** remaining 50% continues with updated risk management (Story 10.3)
**And** Telegram alert: "Partial exit: 1R achieved on [symbol]"
**And** exit logic operates on the specific account's positions only (account isolation)
**And** exit orders are placed via that account's FYERS connection

### Story 10.3: Stop-Loss to Breakeven After Partial Exit

As a trader,
I want stop-loss moved to breakeven after partial exit,
So that the remaining position has zero risk.

**Acceptance Criteria:**

**Given** a partial exit was executed at 1R profit
**When** the stop-loss update logic runs
**Then** the stop-loss is moved to the original entry price (breakeven)
**And** the broker stop-loss order is updated via API
**And** the new stop-loss level is stored in `positions` table
**And** audit trail logs: "Stop-loss moved to breakeven after 1R partial exit"
**And** exit logic operates on the specific account's positions only (account isolation)
**And** exit orders are placed via that account's FYERS connection

### Story 10.4: ATR Target Exit (Timeframe-Specific Multipliers)

As a trading algorithm,
I want positions to exit at ATR-based targets (1.5×, 2×, 2.5× by timeframe),
So that profit targets match the timeframe's typical range.

**Acceptance Criteria:**

**Given** a position is open and ATR is calculated for the symbol
**When** the ATR target checker evaluates the position
**Then** 5M timeframe uses 1.5× ATR target
**And** 15M timeframe uses 2× ATR target
**And** 1H timeframe uses 2.5× ATR target
**And** target price = Entry + (ATR × multiplier) for longs (Entry - (ATR × multiplier) for shorts)
**And** when price reaches target, position is closed at market
**And** exit logs reason: "ATR_TARGET_EXIT"
**And** exit logic operates on the specific account's positions only (account isolation)
**And** exit orders are placed via that account's FYERS connection

### Story 10.5: S/R Zone Exit (0.3% Tolerance)

As a trading algorithm,
I want positions to exit near major support/resistance zones,
So that I take profit before potential reversals.

**Acceptance Criteria:**

**Given** a position is open and S/R zones are identified (pivot points, previous day high/low, swing levels)
**When** price approaches within 0.3% of an S/R zone
**Then** the position is closed at market
**And** exit logs reason: "SR_ZONE_EXIT" with the specific S/R level
**And** S/R zones are recalculated daily at 9:15 AM using previous session data
**And** exit logic operates on the specific account's positions only (account isolation)
**And** exit orders are placed via that account's FYERS connection

### Story 10.6: Dead Trade Exit (<40% Confidence at Halfway Point)

As a trading algorithm,
I want positions closed if confidence score drops below 40% at the halfway point of max time,
So that weak trades are cut early.

**Acceptance Criteria:**

**Given** a position is open and has reached 50% of its max time window (Story 3.3)
**When** the confidence scorer re-evaluates the position
**Then** if current confidence <40 (pattern invalidated, EMA broken, volume dried up), position is closed
**And** exit logs reason: "DEAD_TRADE_EXIT"
**And** confidence re-evaluation uses live market data (current EMA, RSI, volume, etc.)
**And** exit logic operates on the specific account's positions only (account isolation)
**And** exit orders are placed via that account's FYERS connection

### Story 10.7: Max Time Exit with 2-Candle Buffer

As a trading algorithm,
I want positions closed at max time + 2 candles if no other exit triggered,
So that positions don't overstay their intended duration.

**Acceptance Criteria:**

**Given** a position is open past its max time (5M=3 candles, 15M=4 candles, 1H=4 candles)
**When** 2 additional candles close without any other exit condition
**Then** the position is closed at market
**And** exit logs reason: "MAX_TIME_EXIT"
**And** this is the lowest-priority exit (only triggers if all others failed)
**And** exit logic operates on the specific account's positions only (account isolation)
**And** exit orders are placed via that account's FYERS connection

### Story 10.8: Remaining Position Trailing Stop After Partial Exit

As a trader,
I want the remaining 50% position after partial exit to have enhanced trailing stop,
So that I maximize profit on winning trades.

**Acceptance Criteria:**

**Given** a partial exit was executed and 50% position remains
**When** the remaining position continues to profit
**Then** trailing stop (Story 4.6) continues at 80% of peak profit from original entry
**And** if price reaches 2R profit, trailing tightens to 90% of peak
**And** the broker stop-loss order is updated on each new peak
**And** trailing updates are logged in audit trail
**And** exit logic operates on the specific account's positions only (account isolation)
**And** exit orders are placed via that account's FYERS connection

## Epic 11: Opening Range Breakout Strategy

Capture 9:15-9:45 AM opening range, detect breakouts with volume confirmation, and apply specialized risk management.

### Story 11.1: ORB Range Capture (9:15-9:45 AM, Min 0.5% Range)

As a trading algorithm,
I want the opening 30-minute range captured for each watchlist symbol,
So that I can trade breakouts of this critical level.

**Acceptance Criteria:**

**Given** market opens at 9:15 AM IST
**When** the ORB module monitors price from 9:15-9:45 AM
**Then** it records high and low for this period per symbol
**And** range % = ((High - Low) / Low) × 100
**And** if range % <0.5%, the symbol is excluded from ORB strategy (insufficient range)
**And** valid ORB ranges are stored in `orb_ranges` table
**And** ORB ranges are displayed in Dashboard

### Story 11.2: Breakout Detection with Volume Confirmation

As a trading algorithm,
I want ORB breakouts detected with volume >120% and Nifty alignment,
So that only strong, confirmed breakouts are traded.

**Acceptance Criteria:**

**Given** a valid ORB range exists and time is >9:45 AM
**When** price breaks above ORB high (for long) or below ORB low (for short)
**Then** breakout is confirmed only if candle volume >120% of 5-candle average
**And** breakout is confirmed only if Nifty 50 is moving in the same direction (bullish breakout requires Nifty green)
**And** confirmed breakout triggers entry order
**And** unconfirmed breakouts are ignored and logged as "ORB_BREAKOUT_UNCONFIRMED"

### Story 11.3: ORB Risk Management (SL at Opposite End, Target = Range Projected)

As a trading algorithm,
I want ORB trades to have stop-loss at the opposite end of the range and target = range projected,
So that risk/reward is optimal for breakout trades.

**Acceptance Criteria:**

**Given** an ORB breakout is confirmed and entry order is placed
**When** the position is opened
**Then** stop-loss is set at ORB low (for long breakout) or ORB high (for short breakout)
**And** target price = Breakout level + ORB range (for long) or Breakout level - ORB range (for short)
**And** position size follows normal 1% risk calculation (Story 4.1)
**And** ORB trades are valid only until 11:00 AM (no ORB entries after that)
**And** ORB trades follow standard exit priority framework (Epic 10)
**And** ORB entry orders are placed independently per account via each account's FYERS connection
**And** ORB position sizing uses each account's capital and risk config (Story 3A.5)

## Epic 12: Order Flow Integration & Momentum Death Detection

Integrate market depth OBI calculation, volume delta tracking, large order detection, and momentum death exit using order flow signals.

### Story 12.1: OBI Calculation from 5-Level Depth

As a trading algorithm,
I want Order Book Imbalance (OBI) calculated from 5-level bid/ask depth,
So that I can measure institutional buying/selling pressure.

**Acceptance Criteria:**

**Given** 5-level market depth data is streaming via WebSocket (Story 1.5)
**When** the OBI calculator processes depth updates
**Then** it sums bid quantities (levels 1-5) and ask quantities (levels 1-5)
**And** OBI = (Bid Qty - Ask Qty) / (Bid Qty + Ask Qty), range -1 to +1
**And** OBI >+0.3 indicates strong buy pressure
**And** OBI <-0.3 indicates strong sell pressure
**And** OBI is calculated every 1 second and cached per symbol

### Story 12.2: Volume Delta Calculation (60-Second Window)

As a trading algorithm,
I want volume delta (aggressive buy vs sell) tracked over 60-second windows,
So that I can see directional order flow.

**Acceptance Criteria:**

**Given** tick data includes trade price and size
**When** the volume delta tracker processes trades
**Then** trades at ask price (or above mid) are classified as aggressive BUY
**And** trades at bid price (or below mid) are classified as aggressive SELL
**And** Volume Delta = (Aggressive Buy Volume - Aggressive Sell Volume) over rolling 60-second window
**And** positive delta indicates net buying, negative indicates net selling
**And** volume delta is stored per symbol and updated every second

### Story 12.3: OBI Gradient Scoring (>0.3 = +15pts, Max 30pts)

As a trading algorithm,
I want OBI gradient to contribute up to 30 points in confidence scoring,
So that order flow is the highest-weighted dimension.

**Acceptance Criteria:**

**Given** current OBI and its 5-second trend (gradient) are known
**When** the OBI scorer evaluates a trade signal
**Then** OBI >+0.3 for LONG (or <-0.3 for SHORT) awards 15 pts
**And** OBI gradient increasing (confirming direction) awards +10 pts
**And** OBI extreme (>+0.6 or <-0.6) awards +5 pts bonus
**And** total OBI score caps at 30 pts (highest weight in 6D engine)
**And** OBI score is tracked separately in confidence breakdown

### Story 12.4: Large Order Detection (>5× Avg Size, +5pts Bonus)

As a trading algorithm,
I want large orders detected and flagged with a confidence bonus,
So that institutional block trades are recognized.

**Acceptance Criteria:**

**Given** tick data includes trade sizes
**When** the large order detector processes trades
**Then** it calculates 5-minute rolling average trade size per symbol
**And** trades with size >5× average are flagged as "large order"
**And** if large order direction aligns with signal (large buy for LONG signal), +5 pts confidence bonus
**And** large orders are logged with timestamp, size, and price
**And** Dashboard can display recent large orders per symbol

### Story 12.5: Momentum Death Exit (RSI Extreme + Volume Delta Flip)

As a trading algorithm,
I want positions closed when momentum dies (RSI extreme + volume delta flip),
So that I exit before trend exhaustion leads to reversal.

**Acceptance Criteria:**

**Given** a position is open and RSI + volume delta are monitored
**When** RSI reaches extreme (>75 for long, <25 for short) AND volume delta flips negative (for long) or positive (for short) over 60-second window
**Then** the position is closed at market
**And** exit logs reason: "MOMENTUM_DEATH"
**And** volume delta = (aggressive buy volume - aggressive sell volume) calculated from order flow data (Story 12.2)
**And** momentum death exit executes per-account — each account's affected position is exited via its own FYERS connection

## Epic 13: Complete 6-Dimension Confidence Engine

Integrate all 6 confidence dimensions with final weighting: Order Flow 30%, EMA 20%, RSI 15%, MACD 15%, S/R+VWAP 10%, FII/DII 10%.

### Story 13.1: 6-Dimension Integration with Final Weighting

As a trading algorithm,
I want all 6 dimensions integrated into a single 100-point confidence score,
So that trade quality is evaluated holistically.

**Acceptance Criteria:**

**Given** all individual dimension scores are calculated
**When** the confidence engine combines them
**Then** final score = (Order Flow × 0.30) + (EMA × 0.20) + (RSI × 0.15) + (MACD × 0.15) + (SR+VWAP × 0.10) + (FII/DII × 0.10)
**And** each dimension is normalized to 0-100 scale before weighting
**And** total confidence is capped at 100 points
**And** confidence breakdown by dimension is stored in `positions` table as JSONB
**And** Dashboard displays confidence as overall score + breakdown chart

### Story 13.2: RSI Gradient Scoring (50-60 Optimal = 15pts)

As a trading algorithm,
I want RSI gradient scored with optimal zone 50-60 for momentum quality,
So that RSI contributes 15% to confidence.

**Acceptance Criteria:**

**Given** RSI is calculated for the symbol
**When** the RSI scorer evaluates it
**Then** RSI 50-60 (neutral with slight bullish bias) = 15 pts (optimal)
**And** RSI 40-50 or 60-70 = 10 pts (acceptable)
**And** RSI <30 or >70 (extreme) = 5 pts (caution, possible reversal)
**And** RSI gradient (increasing for long, decreasing for short) adds +5 pts bonus
**And** RSI score is normalized to 0-100 and weighted 15% in final score

### Story 13.3: MACD Histogram Acceleration Scoring

As a trading algorithm,
I want MACD histogram acceleration scored for momentum strength,
So that MACD contributes 15% to confidence.

**Acceptance Criteria:**

**Given** MACD histogram values for current and previous 3 candles exist
**When** the MACD scorer evaluates momentum
**Then** histogram increasing (each candle > previous) = 15 pts
**And** histogram positive but flat = 10 pts
**And** histogram negative or decreasing = 5 pts
**And** histogram crossover (from negative to positive in last 2 candles) = +5 pts bonus
**And** MACD score is normalized to 0-100 and weighted 15% in final score

### Story 13.4: S/R + VWAP Combined Scoring (Max 15pts, Confluence +5)

As a trading algorithm,
I want S/R and VWAP combined into a single 10%-weighted dimension,
So that static and dynamic support/resistance are evaluated together.

**Acceptance Criteria:**

**Given** S/R zones and VWAP levels are known
**When** the S/R+VWAP scorer evaluates a signal
**Then** price near S/R zone (±0.3%) = 10 pts
**And** price near VWAP pullback zone (±0.3%) = 10 pts
**And** if both S/R and VWAP align (within ±0.5% of each other) = +5 pts confluence bonus
**And** max score = 15 pts, normalized to 0-100 scale, weighted 10% in final score

### Story 13.5: Enhanced Volume Profile with Recency Weighting

As a trading algorithm,
I want volume profile to use recency weighting and dynamic lookback,
So that recent volume concentrations matter more than old data.

**Acceptance Criteria:**

**Given** historical volume data per price level exists
**When** the volume profile analyzer builds the profile
**Then** it uses 20-day lookback by default
**And** volume from last 5 days is weighted 2×, days 6-10 weighted 1.5×, days 11-20 weighted 1×
**And** high-volume nodes (HVN) are identified where volume >150% of average
**And** low-volume nodes (LVN) are gaps where volume <50% of average
**And** price near HVN adds +5 pts to S/R+VWAP score, price near LVN adds 0 pts
**And** volume profile is recalculated daily at market open

## Epic 14: Real-Time Monitoring Dashboard

React dashboard with JWT authentication, real-time position monitoring, config panel, trade history, system status, event calendar UI, and kill switch.

### Story 14.1: Real-Time Positions Table with WebSocket Updates & JWT Authentication

As a trader,
I want secure login and real-time position monitoring,
So that I can monitor P&L and status live with authorized access.

**Acceptance Criteria:**

**Given** the FastAPI backend (Story 1.9) is running
**When** I submit username and password to `/api/v1/auth/login`
**Then** a JWT token is returned with 24-hour expiration
**And** the token must be included in Authorization header for all API requests
**And** expired tokens return 401 Unauthorized
**And** the frontend stores the token in localStorage and auto-refreshes before expiry
**And** logout clears the token and redirects to login screen
**And** when viewing the Dashboard (/ route), the WebSocket connection (`/ws`) pushes position updates every 1 second
**And** the positions table displays: Symbol, Entry Price, Current Price, Qty, Unrealized P&L, Realized P&L, Stop-Loss, Confidence, Timeframe, Pattern, Status
**And** P&L cells flash green (profit) or red (loss) with 500ms animation
**And** status badges (OPEN, PARTIAL_EXIT, CLOSED) use color-coded design from UX spec
**And** table rows are expandable to show confidence breakdown chart (Story 14.2)

### Story 14.2: Confidence Breakdown Visualization

As a trader,
I want to see the 6-dimension confidence breakdown for each position,
So that I understand why a trade was taken.

**Acceptance Criteria:**

**Given** I click to expand a position row
**When** the expanded view renders
**Then** a horizontal stacked bar chart displays the 6 dimensions: Order Flow (30%), EMA (20%), RSI (15%), MACD (15%), S/R+VWAP (10%), FII/DII (10%)
**And** each dimension segment is color-coded per UX spec
**And** total confidence score is displayed prominently (e.g., "72/100")
**And** chart uses shadcn/ui components + Recharts library

### Story 14.3: Configuration Panel with 150+ Parameters

As a system operator,
I want to edit all 150+ system parameters via the Dashboard,
So that I can tune the system without code changes.

**Acceptance Criteria:**

**Given** I navigate to `/config` route
**When** the Config Panel loads
**Then** it displays parameters grouped by category: Risk Management, Confidence Thresholds, Timeframes, Indicators, Watchlist, Events
**And** each parameter shows: name, current value, data type, min/max constraints, description
**And** validation prevents invalid values (e.g., confidence threshold >100)
**And** changes are saved to `system_config` table via `/api/v1/config` endpoint
**And** a "Restart Required" banner shows if changes need system restart
**And** parameter changes are logged in audit trail

### Story 14.4: Trade History with Pagination and Filters & System Status Monitoring

As a trader and system operator,
I want to view historical trades and real-time system health,
So that I can analyze performance and detect issues immediately.

**Acceptance Criteria:**

**Given** I navigate to `/trades` route
**When** the Trade History page loads
**Then** it displays trades in paginated table (50 per page)
**And** columns: Date, Symbol, Pattern, Timeframe, Entry, Exit, P&L, P&L%, Confidence, Duration, Exit Reason
**And** filters: Date range, Symbol, Pattern type, Win/Loss, Timeframe
**And** "Export CSV" button downloads all filtered trades
**And** clicking a trade row shows full details: confidence breakdown, entry/exit screenshots (if captured), audit log
**And** when navigating to `/status` route, the System Status page displays: WebSocket health (Market Data, Depth, Orders), Broker API status (connected/disconnected), Last candle processed timestamp per timeframe, Database connection status, Daily P&L summary, Open positions count, API latency (avg ms), Memory usage, CPU usage
**And** each metric has green (healthy), yellow (warning), red (critical) status badges
**And** status refreshes every 5 seconds via WebSocket
**And** alert history (last 50 Telegram alerts) is displayed

### Story 14.5: Emergency Kill Switch Prominence

As a trader,
I want the kill switch always visible in the top-right header,
So that I can halt trading instantly in emergencies.

**Acceptance Criteria:**

**Given** I am on any Dashboard page
**When** I view the header
**Then** a red "KILL SWITCH" button (48px height, #FF1744 color) is always visible top-right
**And** clicking it shows a confirmation modal: "Emergency Stop Trading? Open positions will remain with stop-losses active."
**And** confirming triggers kill switch (Story 4.8) via `/api/v1/trading/kill` endpoint
**And** the button changes to "RESUME" (green) after kill switch activation
**And** kill switch state persists across page reloads

### Story 14.6: Event Calendar Dashboard UI Integration

As a trader,
I want to see upcoming events in the Dashboard,
So that I'm aware of what risk adjustments are active.

**Acceptance Criteria:**

**Given** events exist in the database
**When** I view the Dashboard
**Then** a "Upcoming Events" panel displays events for the next 7 days
**And** each event shows: date, time, symbol, type, impact level
**And** events happening today are highlighted in yellow
**And** active event-based adjustments (confidence increase, size reduction, trading block) are shown with status badges

### Story 14.7: Backtesting UI with Job Configuration and Results

As a trader,
I want to configure and run backtests from the Dashboard,
So that I can validate strategy changes before live trading.

**Acceptance Criteria:**

**Given** I navigate to `/backtest` route
**When** the Backtesting page loads
**Then** I can configure a backtest job: Date range, Watchlist (or custom symbols), Confidence threshold, Max positions, Risk %, Pattern filters
**And** clicking "Run Backtest" submits job to `/api/v1/backtest/run` endpoint
**And** job runs asynchronously using the Frozen Backtesting Engine (Epic 15)
**And** results display: Total trades, Win rate, Total P&L, Sharpe ratio, Max drawdown, Per-pattern stats, Equity curve chart
**And** results can be compared side-by-side (compare 2 backtest runs)
**And** backtest history is saved and accessible

## Epic 15: Frozen Backtesting Engine

Historical data loader, frozen logic engine with zero lookahead, and comprehensive performance metrics for strategy validation.

### Story 15.1: Historical Data Loader with Candle Reconstruction

As a backtesting engine,
I want to load historical OHLCV data from FYERS API and reconstruct candles,
So that I can simulate live trading on past data.

**Acceptance Criteria:**

**Given** a backtest job specifies date range and symbols
**When** the data loader fetches historical data
**Then** it requests 5-minute candles from FYERS API for the date range
**And** it reconstructs 15M and 1H candles from 5M data (no separate API calls for each timeframe)
**And** data is cached in `backtest_candles` table to avoid repeated API calls
**And** if cache exists for the date range, it loads from database (fast)
**And** data loader handles API rate limits with exponential backoff

### Story 15.2: Frozen Logic Engine with Zero Lookahead Bias

As a backtesting engine,
I want the exact production trading logic executed on historical data with zero lookahead,
So that backtest results are realistic and trustworthy.

**Acceptance Criteria:**

**Given** historical candles are loaded
**When** the backtest engine simulates trading
**Then** it processes candles sequentially (time-ordered, no peeking at future data)
**And** pattern detection, confidence scoring, entry/exit logic are identical to production code (shared modules)
**And** indicators (EMA, RSI, MACD, ATR) are calculated only using data available at that point in time
**And** WebSocket data (OBI, volume delta) is unavailable in backtest, so Order Flow dimension is excluded or mocked
**And** backtested trades are stored in `backtest_trades` table (separate from live trades)

### Story 15.3: Performance Metrics and Per-Pattern Analysis

As a trader,
I want comprehensive backtest performance metrics including per-pattern statistics,
So that I can identify which patterns and timeframes perform best.

**Acceptance Criteria:**

**Given** a backtest job completes
**When** the results are calculated
**Then** overall metrics are computed: Total trades, Win rate (%), Total P&L (₹), Average P&L per trade, Max drawdown (%), Sharpe ratio (annualized), Max consecutive wins/losses
**And** per-pattern stats are computed: Win rate, Avg P&L, Trade count for each pattern type (Hammer, Engulfing, ORB, etc.)
**And** per-timeframe stats are computed: Win rate, Avg P&L, Trade count for 5M, 15M, 1H
**And** equity curve is generated: cumulative P&L over time (chart data)
**And** results are returned via `/api/v1/backtest/{job_id}/results` endpoint
**And** results are displayed in Dashboard (Story 14.7)

## Epic 16: Production Readiness & SEBI Compliance

5-year audit trail, production error handling, security hardening, and deployment automation for live trading.

### Story 16.1: 5-Year Audit Trail with Immutable Logs

As a compliance officer,
I want all trading decisions stored immutably for 5 years,
So that SEBI audit requirements are met.

**Acceptance Criteria:**

**Given** any trading decision is made (pattern detected, trade entered/exited, risk rule triggered)
**When** the audit logger writes the event
**Then** it inserts a record into `audit_trail` table with: timestamp, event_type, symbol, decision_data (JSONB), user/system actor
**And** audit records are immutable (no UPDATE or DELETE allowed, enforced by database trigger)
**And** audit retention policy: 2 years in hot PostgreSQL, 3 years archived to S3/equivalent cold storage
**And** audit trail queries support filtering by date range, symbol, event type
**And** compliance report generation: export audit trail for specific date range to CSV

### Story 16.2: Production Error Handling with Auto-Recovery

As a system operator,
I want the system to gracefully handle errors and auto-recover,
So that temporary failures don't crash the entire system.

**Acceptance Criteria:**

**Given** an error occurs (API timeout, WebSocket disconnect, database query failure)
**When** the error handler catches it
**Then** non-critical errors (API timeout) are logged and retried with exponential backoff (3 attempts)
**And** critical errors (database down, authentication failure) trigger Telegram alerts and graceful shutdown
**And** systemd watchdog auto-restarts the service if it crashes
**And** the system performs startup health checks before resuming trading: broker auth OK, database accessible, WebSocket connections established
**And** error details include stack trace, context data, and timestamp
**And** per-account error recovery: one account's error state does not trigger recovery actions on other accounts
**And** error logs include account_id for account-specific debugging

### Story 16.3: Security Hardening (Encryption, SSH, Firewall, SSL)

As a security engineer,
I want the system secured against unauthorized access and data breaches,
So that credentials and trading data are protected.

**Acceptance Criteria:**

**Given** the VPS is deployed
**When** security hardening is applied
**Then** SSH key-only authentication is enforced (password login disabled)
**And** UFW firewall allows only: port 22 (SSH), port 443 (HTTPS), port 5432 (PostgreSQL internal only, not exposed to internet)
**And** fail2ban is configured to block IPs after 5 failed SSH attempts
**And** all broker API credentials are encrypted with Fernet in database (never plaintext)
**And** HTTPS (TLS 1.2+) is enforced for all Dashboard traffic (Let's Encrypt certificate)
**And** API keys are rotated quarterly (manual process, documented in runbook)

### Story 16.4: Deployment Automation with Runbooks

As a system operator,
I want automated deployment scripts and disaster recovery runbooks,
So that I can deploy updates and recover from failures quickly.

**Acceptance Criteria:**

**Given** code changes are pushed to GitHub
**When** the deployment process runs
**Then** GitHub Actions runs automated tests (unit + integration)
**And** if tests pass, a deployment script (deploy.sh) is available to: SSH into VPS, pull latest code, run database migrations, restart systemd service, verify health checks
**And** rollback script (rollback.sh) reverts to previous version if deployment fails
**And** disaster recovery runbook documents: database backup restore, VPS rebuild from scratch, credential recovery, API reconnection
**And** quarterly restore testing is performed and logged

## Epic 17: Paper Trading Validation

Paper trading mode with realistic fills, performance tracking against success criteria, and phased capital deployment plan.

### Story 17.1: Paper Trading Mode with Realistic Fills and Slippage

As a trader,
I want a paper trading mode with simulated order fills per account,
So that I can validate the system across multiple accounts without risking real capital.

**Acceptance Criteria:**

**Given** the system is configured with `PAPER_TRADING_MODE = True`
**When** a trade signal is generated
**Then** entry/exit orders are simulated (not sent to broker)
**And** fill price = limit price ± slippage (0.05% for liquid stocks, 0.15% for illiquid)
**And** fill latency is simulated (500ms-2s delay after order placement)
**And** simulated fills respect market hours and circuit breakers
**And** paper positions are stored in `paper_positions` table (separate from live)
**And** P&L is calculated and tracked exactly as live trading
**And** paper trading can be enabled per account (some accounts live, some paper)
**And** each paper account tracks its own simulated positions, P&L, and fills independently

### Story 17.2: Performance Tracking Against 5 Success Criteria

As a trader,
I want paper trading performance tracked against 5 success criteria over 3 months,
So that I can objectively decide when to go live.

**Acceptance Criteria:**

**Given** the system has been paper trading for 3 months
**When** I review performance metrics
**Then** the system reports on 5 criteria:
1. Win rate ≥55%
2. Sharpe ratio ≥1.5 (annualized)
3. Max drawdown ≤10%
4. Average profit per trade ≥1.5R
5. Total P&L positive for all 3 months (no losing month)
**And** Dashboard displays success criteria tracker with green (met), yellow (close), red (not met) indicators
**And** only if all 5 criteria are met does the system recommend live trading
**And** performance metrics are tracked per account and in aggregate across all accounts
**And** success criteria (65-70% win rate, 8%+ return) are evaluated per account

### Story 17.3: Gradual Capital Deployment (20%→40%→70%→100%)

As a trader,
I want to gradually increase capital deployment per account from 20% to 100%,
So that I can phase in each account independently based on its performance.

**Acceptance Criteria:**

**Given** paper trading success criteria are met
**When** I switch to live trading
**Then** the system follows a phased deployment plan:
- **Phase 1 (Week 1-2):** 20% of total capital allocated, max 1 concurrent position
- **Phase 2 (Week 3-4):** 40% of total capital allocated, max 2 concurrent positions (if Phase 1 profitable)
- **Phase 3 (Week 5-8):** 70% of total capital allocated, max 3 concurrent positions (if Phase 2 profitable)
- **Phase 4 (Week 9+):** 100% of total capital allocated (if Phase 3 profitable)
**And** each phase requires manual approval via Dashboard to proceed to next phase
**And** if any phase is unprofitable, capital reverts to previous phase allocation
**And** phased deployment status is displayed in Dashboard
**And** each account can be at a different deployment phase (e.g., Account 1 at 70%, Account 2 at 20%)
**And** deployment phase is configurable per account via account_config (Story 3A.5)

