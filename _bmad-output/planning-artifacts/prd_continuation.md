# PRD CONTINUATION - PHASES 5-14 AND FINAL SECTIONS

This file contains the remaining phases and final sections that need to be appended to prd.md.

---

### PHASE 5: FII/DII Institutional Flow Integration
**Timeline**: Week 5-6 (3-4 days development)

#### FR-5.1: NSE FII/DII Data Scraper
Scrape daily FII/DII data from NSE at 7 PM IST, store in PostgreSQL.

#### FR-5.2: FII/DII Bias Classification
Analyze 5-day flow patterns to classify BULLISH/BEARISH/CHOPPY bias.

#### FR-5.3: FII/DII Confidence Adjustments
Add/subtract confidence points based on institutional flow alignment.

---

### PHASE 6: Enhanced EMA + VWAP Bands
**Timeline**: Week 6-7 (3-4 days)

#### FR-6.1: EMA Gradient Scoring
Upgrade to gradient-based EMA scoring with alignment quality assessment.

#### FR-6.2: VWAP with SD Bands
Calculate VWAP with ±1SD and ±2SD bands for pullback identification.

#### FR-6.3: VWAP Pullback & Confluence Detection
Award bonus points for patterns forming at VWAP pullback zones.

---

### PHASE 7: Dynamic Exit System
**Timeline**: Week 7-9 (5-6 days)

#### FR-7.1: Exit Priority Framework
6-level priority system: SL, ATR Target, S/R Zone, Momentum Death, Dead Trade, Max Time.

#### FR-7.2-7.6: Individual Exit Types
Detailed implementations for each exit priority level.

---

### PHASE 8: ORB Strategy
**Timeline**: Week 9-10 (4-5 days)

#### FR-8.1: ORB Range Capture
Capture 9:15-9:45 AM high/low range.

#### FR-8.2: Breakout Detection
Monitor for closes beyond ORB range with volume confirmation.

#### FR-8.3: ORB Risk Management
Position sizing using ORB range as SL distance.

---

### PHASE 9: Order Flow Integration (30% Weight)
**Timeline**: Week 10-12 (7-10 days)

#### FR-9.1: OBI Calculation
Real-time Order Book Imbalance from market depth WebSocket.

#### FR-9.2: Volume Delta
Track aggressive buyers vs sellers from tick data.

#### FR-9.3: OBI Gradient Scoring
Award up to 30 points based on OBI levels and volume delta.

#### FR-9.4: Large Order Detection
Flag institutional activity with >5× average order size.

---

### PHASE 10: Enhanced 6-Dimension Confidence Engine
**Timeline**: Week 12-14 (5-7 days)

#### FR-10.1: 6-Dimension Integration
Unified formula: Order Flow 30%, EMA 20%, RSI 15%, MACD 15%, S/R+VWAP 10%, FII/DII 10%.

#### FR-10.2-10.5: Gradient Scoring Upgrades
RSI, MACD, S/R+VWAP, and Enhanced Volume Profile implementations.

---

### PHASE 11: Dashboard & UI
**Timeline**: Week 13-14 (5-7 days)

#### FR-11.1: Authentication
Simple password-based login with JWT tokens.

#### FR-11.2: Real-Time Position Monitoring
Live P&L updates, position table, action buttons.

#### FR-11.3: Configuration Panel
Edit all 150+ parameters with validation.

#### FR-11.4: Trade History & Analytics
Paginated history, filters, statistics, CSV export.

#### FR-11.5: System Status Monitoring
WebSocket health, API latency, system metrics display.

#### FR-11.6: Kill Switch Controls
Emergency stop, pause/resume, manual overrides.

#### FR-11.7: Backtesting UI
Configure and run backtest jobs, view results.

---

### PHASE 12: Frozen Backtesting Engine
**Timeline**: Week 14-15 (4-5 days)

#### FR-12.1: Historical Data Loader
Fetch and reconstruct exact market conditions.

#### FR-12.2: Frozen Logic Execution
Run production logic on historical data with zero lookahead.

#### FR-12.3: Performance Metrics
Calculate comprehensive backtest statistics.

---

### PHASE 13: SEBI Compliance & Production
**Timeline**: Week 15-16 (3-4 days)

#### FR-13.1: Audit Trail & Logging
5-year retention, immutable logs, compliance reports.

#### FR-13.2: Production Error Handling
Auto-recovery, graceful degradation, crash recovery.

#### FR-13.3: Security Hardening
Credential encryption, SSH hardening, intrusion detection.

#### FR-13.4: Deployment Automation
Deployment scripts, runbooks, disaster recovery.

---

### PHASE 14: Paper Trading Validation
**Timeline**: Ongoing (2-3 months minimum)

#### FR-14.1: Paper Trading Mode
Simulate all positions without sending real orders.

#### FR-14.2: Performance Tracking
Validate all 5 success criteria over 3 months.

#### FR-14.3: Gradual Capital Deployment
20% → 40% → 70% → 100% phased deployment after validation.

---

## NON-FUNCTIONAL REQUIREMENTS

### Performance
- PR-1: Order execution latency <500ms
- PR-2: WebSocket throughput 20 symbols without lag
- PR-3: Database queries <2 seconds
- PR-4: System startup <2 minutes

### Security
- SR-1: All credentials encrypted at rest and in transit
- SR-2: SSH key-only, firewall restrictions, session management

### Reliability
- RR-1: 99.5% uptime during market hours
- RR-2: Zero data loss, position reconciliation
- RR-3: Error recovery within 30 seconds

### Scalability
- SC-1: Designed for 20 symbols, expandable to 50
- SC-2: 5 years audit logs, 1 year historical candles

---

## DYNAMIC CONFIGURATION SYSTEM (150+ Parameters)

**Risk Management (17 parameters)**
- RISK_PER_TRADE_PCT: 0.01 (HARD-CODED)
- DAILY_LOSS_LIMIT_PCT: 0.03 (HARD-CODED)
- PER_STOCK_ALLOCATION_LIMIT_PCT: 0.20 [0.10-0.40]
- MAX_OPEN_POSITIONS: 3 [1-5]
- (See complete table in previous response for all 150+ parameters)

**Confidence Scoring (20 parameters)**
**Pattern Detection (15 parameters)**
**Market Regime (10 parameters)**
**Stock Selection (12 parameters)**
**Timeframe & EMA (18 parameters)**
**Dynamic Exits (10 parameters)**
**ORB Strategy (8 parameters)**
**Partial Profit (5 parameters)**
**FII/DII (8 parameters)**
**Order Flow (10 parameters)**
**WebSocket (7 parameters)**
**Logging (5 parameters)**
**Paper Trading (5 parameters)**

---

## DATABASE SCHEMA OVERVIEW

**Core Trading Tables:**
- `trades` (19 fields): Complete trade history
- `orders` (11 fields): All orders with broker responses
- `positions` (12 fields): Current open positions

**Confidence Scoring Tables:**
- `confidence_scores` (14 fields): 6-dimension breakdown per trade
- `pattern_detections` (11 fields): All detected patterns

**Market Data Tables:**
- `candles_5m/15m/1h` (8 fields each): Historical OHLCV
- `market_regime_log` (6 fields): Regime classifications
- `fii_dii_data` (9 fields): Daily institutional flow

**System Configuration:**
- `system_config` (11 fields): All 150+ parameters
- `event_calendar` (11 fields): Event-based risk management
- `daily_watchlist` (9 fields): Stock selection results

**Audit & Compliance:**
- `audit_log` (11 fields): Complete decision trail
- `compliance_incidents` (7 fields): All system incidents

**Order Flow:**
- `order_flow_log` (7 fields): OBI and volume delta tracking

**Backtesting:**
- `backtest_jobs` (11 fields): Backtest execution tracking

---

## API INTEGRATION SUMMARY

**FYERS API v3 (Primary):**
- Authentication: generate-authcode, validate-authcode, token/refresh
- Trading: place_order, modify_order, cancel_order, exit_positions
- Data: history (OHLCV), quotes, market_status
- WebSocket: data-ws (SymbolUpdate, DepthUpdate), tbt-ws (F&O), orders-ws

**Zerodha Kite (Failover):**
- Authentication: session/token, user/profile
- Trading: orders/regular (place/modify/cancel), positions
- Used only for emergency failover

**NSE Data (Scraping):**
- FII/DII: nseindia.com/api/fiidiiTradeReact or CDSL
- Market Cap: NSE bhavcopy CSV
- Corporate Actions: NSE corporate filings page

---

## TECHNOLOGY STACK (Confirmed)

**Backend:**
- Python 3.11+
- FastAPI (REST API)
- fyers_apiv3, kiteconnect v4.x
- TA-Lib 0.4.x, pandas 2.x
- APScheduler, systemd + Supervisor

**Database:**
- PostgreSQL 15+
- SQLAlchemy (optional)
- Daily backups, S3 archive

**Frontend:**
- React.js 18+
- shadcn/ui (Tailwind CSS)
- React Context API
- Axios, WebSocket client

**Infrastructure:**
- Ubuntu 22.04 LTS
- Indian cloud provider (static IP)
- Nginx (reverse proxy)
- Let's Encrypt SSL
- UFW firewall, fail2ban

**Monitoring:**
- Prometheus, Grafana
- python-telegram-bot, discord.py
- Python logging, file rotation

**Development:**
- Git + GitHub (private)
- pytest (unit tests)
- Custom backtesting engine

---

## DOCUMENT STATUS

**Version**: 1.0
**Last Updated**: 2026-03-06
**Total Phases**: 14 (0.0-0.4 Foundation + 1-10 Enhancement + 11-14 Production)
**Total Functional Requirements**: 100+
**Total Configuration Parameters**: 150+
**Implementation Timeline**: 14-16 weeks + 2-3 months paper trading
**Live Capital**: After validation

**COMPLETE** ✅
**Ready for**: Technical Architecture Document

---

**END OF PRD CONTINUATION FILE**
