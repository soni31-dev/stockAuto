---
stepsCompleted: [1, 2, 3, 4, 5]
inputDocuments:
  - docs/Algo_Trading_Final_Product_Plan.md
  - docs/Algo_Trading_System_Complete_Specification.md
  - docs/Algo_Trading_System_Detailed_Specification.md
  - docs/Algo_Trading_System_Full_Discussion_Document.md
date: 2026-03-05
author: Amit
---

# Product Brief: stock_Automation

<!-- Content will be appended sequentially through collaborative workflow steps -->

## Executive Summary

**stock_Automation** is a fully autonomous algorithmic trading system designed to eliminate emotional decision-making from intraday equity trading on Indian markets (NSE/BSE). Built as a personal trading tool, the system operates independently from market open (9:15 AM) to close (3:30 PM), executing trades based on a sophisticated 6-dimension confidence scoring engine that analyzes 38+ candlestick and chart patterns across three simultaneous timeframes (5-minute, 15-minute, 1-hour).

Unlike commercial algo platforms that operate as black boxes, stock_Automation provides complete transparency and auditability - every trade executed and every opportunity skipped is logged with full reasoning. The system integrates advanced market microstructure analysis (Order Book Imbalance from Tick-by-Tick data), institutional flow tracking (FII/DII data), market regime detection, and dynamic exit strategies to make decisions no human trader could replicate manually.

Success is measured not by immediate profitability, but by consistent, emotionless execution of defined strategy rules with positive expectancy validated through minimum 3 months of paper trading before real capital deployment.

**Primary Technology:** Python 3.11+, FYERS API v3 (primary broker), PostgreSQL, React.js dashboard
**Deployment Model:** Indian VPS (AWS Mumbai), SEBI-compliant (personal use, <10 OPS)
**Target User:** Single user (personal capital management)
**Implementation Timeline:** 14-week phased rollout with frozen backtesting validation

---

## Core Vision

### Problem Statement

Retail traders on Indian equity markets face an insurmountable cognitive challenge: **emotion-driven decision-making** combined with **impossible execution complexity**. Fear causes hesitation at optimal entry points. Greed delays exits past profit targets. Overconfidence leads to overleveraging. Even disciplined traders cannot simultaneously monitor multiple stocks across three timeframes, calculate real-time confidence scores from six data dimensions, and execute without emotional interference.

The result is **systematic underperformance** - not from lack of knowledge, but from the fundamental incompatibility between human psychology and the demands of disciplined systematic trading.

### Problem Impact

Without systematic automation, the personal trading account experiences:

- **Missed Opportunities:** Hesitation during optimal setups due to fear or second-guessing
- **Premature or Late Exits:** Greed-driven holding past targets or panic-driven early exits
- **Inconsistent Strategy Application:** Manual deviation from proven rules based on "gut feel"
- **Overleveraging:** Emotional overconfidence leading to excessive position sizes
- **Zero Auditability:** No systematic record of *why* trades were taken or skipped, preventing learning
- **Risk Rule Violations:** Manual trading cannot enforce daily loss limits or trailing stops with machine precision

The compounding effect over months: **capital erosion** and **loss of trading discipline**.

### Why Existing Solutions Fall Short

Indian retail algo platforms (Streak, Algobulls, Tradetron, Sensibull) address surface-level automation but fail on critical dimensions:

**Black-Box Limitations:**
- No support for custom multi-dimensional confidence scoring with granular control
- Cannot access Order Book Imbalance (OBI) data from Tick-by-Tick feeds - the single most predictive signal (30% weight)
- Binary signal generation (buy/sell) without gradient-based confidence thresholds

**Execution Gaps:**
- No dynamic exit logic combining momentum death, ATR targets, and S/R zones simultaneously
- Cannot implement exact pattern entry rules (e.g., Morning Star entry at last moment of Doji close, not post-C3 confirmation)
- No partial profit booking with automatic SL modification to breakeven

**Structural Deficiencies:**
- Subscription costs accumulate (vs. one-time VPS + brokerage cost)
- No frozen backtesting - live logic diverges from tested logic, invalidating historical validation
- No audit trail for skipped trades - only executed trades are logged
- No integration of institutional flow (FII/DII) into scoring
- Cannot enforce multi-timeframe priority (1H > 15m > 5m) with regime-based threshold adjustments

**SEBI Compliance Issues:**
- Platforms don't guarantee static IP whitelisting for broker API compliance
- No control over Order-Per-Second (OPS) throttling to stay under 10 OPS limit

### Proposed Solution

**stock_Automation** is a custom-built, fully autonomous intraday trading system that:

1. **Eliminates Emotional Layer:** Runs independently from 9:15 AM - 3:30 PM without manual intervention
2. **6-Dimension Confidence Scoring:** Gradient-based scoring (not binary) across:
   - **Order Flow (30%):** OBI + Volume Delta from FYERS TBT feed
   - **EMA Alignment (20%):** 9/20 or 20/50 EMA pairs with slope analysis
   - **RSI Momentum (15%):** Sweet-spot scoring (not just overbought/oversold)
   - **MACD Trend (15%):** Histogram acceleration detection
   - **S/R + VWAP (10%):** Confluence detection with volume profile zones
   - **FII/DII Bias (10%):** Institutional flow alignment
3. **Market Regime Detection:** Adjusts confidence thresholds and position sizes every 15 minutes based on market conditions (Trending/Ranging/Volatile)
4. **Dynamic Exit System:** Multi-factor exits (SL, ATR targets, S/R zones, momentum death, dead trade timeout) prioritized by urgency
5. **Multi-Timeframe Priority:** 1H > 15m > 5m with independent scanning but unified execution
6. **Full Auditability:** Every executed trade AND every skipped opportunity logged with complete reasoning
7. **Frozen Backtesting:** Live logic is byte-for-byte identical to backtest logic - what you test is exactly what runs
8. **SEBI Compliant:** Personal use system (<10 OPS), static IP whitelisting, encrypted credentials, 5-year audit trail

**Technology Stack:** Python 3.11+, FYERS API v3 (primary), Zerodha Kite (failover), PostgreSQL, FastAPI, React.js dashboard

**Deployment:** AWS Mumbai VPS, systemd process management, Telegram + Discord alerts

### Key Differentiators

**1. Order Flow as First-Class Citizen (30% Weight)**
Most retail systems ignore the order book entirely. stock_Automation uses FYERS Tick-by-Tick feed to calculate Order Book Imbalance (OBI) and Volume Delta in real-time - the strongest predictive signal for imminent price movement.

**2. Gradient Confidence Scoring, Not Binary Signals**
Commercial platforms output "BUY" or "SELL". stock_Automation outputs a 0-100 confidence score with dynamic thresholds (70 for large-cap, 75 for mid-cap, 80+ during F&O expiry). Position sizing adjusts to confidence level.

**3. Complete Transparency & Auditability**
Every skipped trade is logged with exact reason (e.g., "Confidence 68/100 - below 70 threshold", "Pattern detected but higher TF active"). This creates a learning database impossible with black-box platforms.

**4. Frozen Backtesting Discipline**
Backtest logic is version-controlled and frozen. Live system runs identical code. No divergence = backtest results are trustworthy. Commercial platforms cannot guarantee this.

**5. Market Regime Adaptation**
System behavior changes every 15 minutes based on Nifty 50 regime (Trending/Ranging/Volatile). In volatile regimes: minimum confidence raised to 85, position size cut to 50%, only highest-reliability patterns allowed.

**6. Institutional Flow Integration**
Daily FII/DII data scraped from NSE at 7 PM, analyzed pre-market. 5+ consecutive days of FII buying = +10 bullish bias. Alignment with institutional flows improves win rate on trending days.

**7. FYERS API Strategic Choice**
FYERS v3 selected specifically for: (a) FREE data APIs (saves Rs 6,000/year vs Zerodha), (b) TBT feed for OBI calculation, (c) Refresh token for autonomous daily startup without manual login, (d) Sub-50ms execution latency.

**8. Phased Rollout with Mandatory Paper Trading**
14-week implementation roadmap with each feature paper-traded for 2-4 weeks before next phase. Real capital deployment only after 3+ months of sustained paper profitability including all transaction costs.

**9. Integration is the Moat**
Any single feature (ORB strategy, VWAP bands, FII tracking) can be replicated. The unfair advantage is the **precise integration** of all six confidence dimensions with exact weightings refined from personal trading experience in Indian market microstructure.

---

## Target Users

### Primary User: The Disciplined Trader Trapped by Human Psychology

**Persona: Amit - Retail Intraday Trader, NSE/BSE**

**Background & Context:**
- **Trading Experience:** 3+ years on Indian equity markets (NSE/BSE)
- **Trading Style:** Manual intraday trading, primarily price action-based
- **Capital Range:** 5-10 Lakh starting allocation for automated system
- **Work Context:** Trading alongside other professional work - cannot monitor markets full-time, making full automation not just beneficial but essential
- **Technical Sophistication:** High - capable of building custom trading systems, understanding market microstructure, and translating strategy into code

**Problem Experience:**
The core problem is not lack of trading knowledge or strategy - **the strategy is proven sound**. The problem is execution failure driven by human psychology:

- **Discipline Breakdown:** Almost daily rule violations - entering trades without full pattern confirmation or exiting profitable positions prematurely
- **Emotional Override:** Most painful example: holding losing positions hoping for recovery instead of honoring stop-loss, converting small planned losses into large unplanned ones
- **Timing Vulnerability:** Emotional strain peaks during opening volatility (9:15-9:45 AM) and closing panic (3:00-3:30 PM) - exactly when disciplined execution is most critical
- **FOMO & Boredom Trading:** Taking trades outside the defined plan due to fear of missing out or market boredom, which consistently underperform planned trades
- **Opportunity Cost:** Missing winning setups entirely due to fear or second-guessing, while simultaneously taking impulsive trades that weren't in the plan

**The Defining Week:**
A specific week crystallized the problem: 3 high-quality setups identified but not taken (fear) or exited too early (greed), while 2 unplanned trades were taken (FOMO/boredom) and lost. Net result: **strategy validated, execution failed**. This made the solution clear: the system must **replace** the trader, not assist them.

**Current Workarounds:**
- Manual checklists and pattern validation spreadsheets (inconsistently followed)
- Setting alerts that still require human execution (which introduces emotional delay)
- Post-trade journaling to understand mistakes (valuable for learning, ineffective for prevention)

**Success Vision - Three Horizons:**

**Immediate (First Month of Paper Trading):**
- System detects patterns identically to manual analysis
- Skipped trades show correct reasoning in audit trail
- Stop-loss orders placed immediately after every entry - zero naked positions
- Daily reports match observed market activity with full transparency

**Medium-Term (First 3-6 Months Live):**
- The "aha moment" arrives: Monthly report shows a disciplined stop-loss exit that manual trading would have overridden - and that discipline prevented a much larger loss. The counterfactual calculation proves the system's value.
- Market hours become completely disconnected work time - no screen monitoring
- Daily routine: 5-minute system check at 9:00 AM, full disconnection until 3:45 PM report review
- Trust is earned through consistent rule application regardless of outcome

**Long-Term (Post-Validation):**
- Role transformation: From trade executor to trading system architect
- System handles 100% of execution autonomy
- Weekend focus: Performance analysis by pattern, regime, and timeframe
- Continuous improvement: Refine confidence weightings based on real performance data
- Research mode: Skipped trades log (confidence 65-69 range) becomes pattern research tool
- Strategic decisions only: Capital allocation, parameter adjustment, new pattern addition

**What "Worth Building" Means:**
Success is measured by **system discipline beating human override instinct**. When the monthly performance report shows capital preserved because the machine honored rules that manual trading would have violated - that's validation. Not profitability alone, but consistent execution of defined strategy with full auditability.

**Daily Interaction Model (Live Operation):**
- **9:00 AM:** System health check - FII/DII bias loaded, watchlist generated, pre-market validation (5 minutes)
- **9:15 AM - 3:30 PM:** Zero interaction - system runs autonomously, user does other work
- **3:45 PM:** Review daily report - trades executed, trades skipped, P&L, confidence scores, patterns detected
- **7:00 PM:** Automated FII/DII scraper runs (no user action)
- **Weekly:** Audit skipped trades to identify strategy refinement opportunities

### Secondary Users

**N/A - Solo Operation**

This is a personal capital management tool, not a commercial product. No other users interact with the system directly. The only external touchpoint is Telegram alerts delivered to the primary user's phone for trade notifications and system status updates.

### User Journey: From Strategy Validation to System Trust

**Phase 1: Genesis - "My Strategy Works, I Don't"**

*Trigger Event:* A defining week where 3 winning setups were missed (fear/hesitation) or exited prematurely (greed), while 2 unplanned trades were taken (FOMO) and lost. The pattern became undeniable: **the trading strategy is sound; human execution is the failure point**.

*Realization:* The solution is not trade alerts, not better discipline reminders, not post-trade analysis. The solution is **complete automation** - the system must replace human decision-making entirely, not augment it.

**Phase 2: Build & Validation - 14-Week Development**

*Construction:* Phased implementation of all system components - pattern library, confidence engine, regime detection, order flow integration, risk management, SEBI compliance.

*Parallel Operation:* First month of paper trading runs system alongside manual analysis. Success criteria:
- Pattern detection matches manual identification
- Skipped trades show accurate reasoning in audit logs
- Stop-loss discipline is perfect (zero naked positions)
- Daily reports transparently explain every decision

**Phase 3: Paper Trading - Earning Trust (Months 2-3)**

*Daily Routine Established:*
- Morning: 5-minute system validation (pre-market checks)
- Market Hours: Complete disconnection - doing other work
- Evening: Report review and performance tracking
- Weekly: Deep dive into skipped trades and pattern performance

*Trust Validation:* System consistency regardless of market conditions. Confidence grows not from winning trades, but from perfect rule adherence.

**Phase 4: The Aha Moment - Discipline Proves Value**

*Defining Validation:* The first full month where the system took a stop-loss exit that manual trading would have overridden. The monthly report calculates the counterfactual: **the disciplined loss prevented a much larger loss**.

*Emotional Shift:* From "Can I trust this system?" to "I cannot trust myself more than this system." The machine's emotionless execution has proven superior to human override instinct.

**Phase 5: Live Operation - System as Trading Partner (Months 4-6)**

*Role Transformation:*
- **Execution:** 100% automated (system)
- **Strategy Refinement:** Human architect role (user)
- **Performance Analysis:** Weekend reviews by pattern, regime, timeframe
- **Continuous Improvement:** Confidence weighting adjustments based on real data
- **Research:** Skipped trades log becomes pattern discovery tool

*Success Metrics Achieved:*
- Consistent rule application verified through audit trail
- Risk parameters never breached (daily loss limit, position sizing, trailing SL)
- Positive expectancy demonstrated over 3+ months of live operation
- Capital preserved through disciplined exits that manual trading would have violated

**Phase 6: Long-Term Equilibrium - Strategist, Not Executor**

*Steady State:*
- Market hours: Fully disconnected, system operates autonomously
- Evening reviews: Data analysis, not trade decisions
- Weekly/monthly: Strategic parameter refinement based on performance patterns
- Continuous learning: Audit trail reveals which patterns, regimes, and timeframes have highest/lowest edge
- Capital management: Primary human role - allocation decisions, not trade execution

*Ultimate Success:*
The system has become the consistent executor of a proven strategy. The human role has evolved to what it should always have been: **strategic architect**, freed from the emotional burden of execution. The skipped trades log transitions from validation tool to research database - patterns consistently scoring 65-69 (below threshold) are analyzed for potential weight adjustments after sufficient data accumulation.

**The Endgame:**
A trading system that runs with machine discipline, human strategic oversight, and complete auditability. Every decision explained, every rule honored, every counterfactual calculable. The emotional layer eliminated. The strategy executed flawlessly. Capital preserved through discipline, not luck.

---

## Success Metrics

Success for stock_Automation is measured across three dimensions: **trading performance validation** (paper trading phase), **system discipline enforcement** (operational reliability), and **capital management outcomes** (live trading phase). Unlike commercial products measured by user growth or revenue, this personal trading system succeeds when it **demonstrates consistent rule execution with positive expectancy** validated through rigorous testing before real capital deployment.

### Phase 1: Paper Trading Validation Metrics (Pre-Capital Deployment)

**Capital Deployment Decision Criteria - ALL Must Be Met Simultaneously:**

Real capital deployment is authorized ONLY when all five conditions are satisfied over the 3-month paper trading period:

1. **Win Rate:** ≥50% over minimum 100 paper trades
2. **Profit Factor:** ≥1.5 (gross profit / gross loss ratio)
3. **Average Risk/Reward Realized:** ≥1:1.5 (actual exits, not theoretical targets)
4. **Maximum Monthly Drawdown:** ≤8% of capital in any single month during paper trading
5. **Sharpe Ratio:** >1.0 over the complete 3-month validation period

**Critical Rule:** No cherry-picking. All five metrics must be green simultaneously. If win rate is 52% but Sharpe is 0.9, paper trading continues until all thresholds are met or strategy is revised.

**System Discipline Validation - Zero Tolerance Metrics:**

- **Rule Adherence Rate:** 100% - every trade must follow exact pattern validation rules with no exceptions
- **Stop-Loss Honor Rate:** 100% - every entry order must be immediately followed by SL placement with zero naked positions ever recorded
- **Daily Loss Limit Breaches:** Zero across entire paper trading period - 3% daily loss limit is hard enforced with auto-shutdown
- **Order Execution Success Rate:** ≥99% (with retry logic for transient failures)
- **Pattern Detection Accuracy:** System-detected patterns must match manual analysis in parallel testing (first month validation)

**Operational Trust Metrics:**

- **System Uptime:** 99.9% minimum during market hours (9:15 AM - 3:30 PM IST)
- **WebSocket Reconnection:** <10 seconds recovery time after disconnection before trade execution pauses
- **Broker Statement Reconciliation:** 100% match between daily system reports and broker statements (P&L, positions, orders)
- **Zero Naked Positions:** Verified after every single order placement - if SL placement fails, emergency market exit triggers immediately
- **Audit Trail Completeness:** Every executed trade AND every skipped opportunity logged with full reasoning

### Phase 2: Live Trading Performance Metrics (Post-Validation)

**Capital Management Objectives:**

Success in live trading is defined by **consistency over absolute returns**. The system's primary objective is disciplined execution that preserves capital through rule adherence, not maximizing short-term profits.

**Monthly Performance Targets:**

- **Primary Metric:** Positive expectancy maintained month-over-month (calculated as: average win × win rate - average loss × loss rate)
- **Acceptable Daily Drawdown:** Maximum 3% (hard stop - system auto-shuts down for remainder of day)
- **Acceptable Monthly Drawdown:** Maximum 8% before system pause and full strategy review
- **Annual Target:** Risk-adjusted returns exceeding fixed deposit baseline (7% annually) after adjusting for volatility and drawdown

**Risk-Adjusted Returns Focus:**

Rather than chasing high ROI, success is measured by **Sharpe ratio maintenance >1.0** over rolling 3-month windows. A 12% annual return with 6% volatility (Sharpe 2.0) is superior to 25% annual return with 30% volatility (Sharpe 0.83).

**Counterfactual Validation (System vs. Human):**

Daily reports must flag every instance where:
- System honored stop-loss exit → Manual trading would have held position (hoping for recovery)
- System skipped marginal setup (confidence 65-69) → Manual trading would have taken due to FOMO
- System enforced daily loss limit → Manual trading would have "revenge traded" to recover losses

Monthly performance reviews calculate **capital preserved through discipline** - the cumulative P&L impact of system discipline vs. counterfactual manual decisions. This metric validates the core value proposition: **machine discipline beats human override instinct**.

**Operational Efficiency Metrics:**

- **Time Investment:** ≤15 minutes per trading day (5 min pre-market check + 10 min evening report review)
  - **Baseline Comparison:** Replaces 5-6 hours/day of manual screen monitoring
  - **Productivity Gain:** 5.75+ hours/day freed for other professional work

- **Cost Efficiency:** Total monthly operational cost ≤Rs 5,000
  - **Breakdown:** VPS hosting (~Rs 2,500) + brokerage (~Rs 1,000-2,000) + minimal API costs (FYERS free)
  - **ROI on Automation:** Eliminate estimated Rs 10,000-15,000 monthly losses from emotional trading decisions
  - **Savings vs. Platforms:** Rs 6,000/year saved vs. Zerodha data API subscription alone

### Key Performance Indicators (Granular Tracking & Analysis)

**Trading Performance KPIs (Reported Daily, Analyzed Monthly):**

- **Win Rate:** Percentage of profitable trades (target ≥50%)
- **Profit Factor:** Gross profit ÷ gross loss (target ≥1.5)
- **Expectancy:** Average win × win rate - average loss × loss rate (must remain positive)
- **Sharpe Ratio:** (Return - risk-free rate) ÷ standard deviation of returns (target >1.0)
- **Maximum Drawdown:** Peak-to-trough decline in capital (daily max 3%, monthly max 8%)
- **Average Risk/Reward Realized:** Actual R-multiple per trade (target ≥1:1.5)
- **Recovery Factor:** Net profit ÷ maximum drawdown (measures efficiency of recovery from losses)

**Pattern Performance KPIs (Segmented Analysis):**

Track win rate, profit factor, and average R-multiple separately for:
- **By Pattern Type:** Each of 38+ patterns (e.g., Morning Star 68% win rate, Hammer 52%, etc.)
- **By Timeframe:** 5-minute vs. 15-minute vs. 1-hour performance comparison
- **By Market Regime:** Trending vs. Ranging vs. Volatile regime performance
- **ORB Strategy:** Separate P&L tracking for Opening Range Breakout vs. candlestick patterns

**Purpose:** Identify which patterns, timeframes, and regimes deliver highest edge. Patterns consistently underperforming (win rate <45% over 50+ trades) are flagged for removal or confidence weight adjustment.

**Confidence Engine Accuracy KPIs:**

- **Score Correlation:** Do trades with confidence 85-100 outperform trades with 70-75? Track win rate by confidence band:
  - 90-100: Expected win rate ≥60%
  - 80-89: Expected win rate ≥55%
  - 70-79: Expected win rate ≥50%
  - <70: No trades taken (validation that threshold is working)

- **FII/DII Alignment Impact:** Compare performance on days with strong FII buying (+10 bias) vs. neutral days vs. FII selling days
- **Order Flow Contribution:** Isolate OBI component - do trades with OBI >0.3 (aggressive buyers) significantly outperform OBI 0.15-0.3 range?

**Purpose:** Validate that confidence scoring model is predictive. If 90+ confidence trades don't outperform 70-75 trades, model weights need recalibration.

**System Discipline & Reliability KPIs:**

- **Rule Adherence Rate:** Percentage of trades that followed all validation rules (target: 100%)
- **Stop-Loss Placement Success:** Percentage of entries immediately followed by SL order (target: 100%)
- **Trailing SL Execution:** Percentage of profitable trades where trailing SL locked in 80% of peak profit
- **Partial Profit Execution:** Percentage of 1R+ trades where 50% position exited at 1R target
- **Daily Loss Limit Enforcement:** Number of days system auto-shut down at 3% loss (acceptable, validates safety)
- **Position Sizing Accuracy:** Verification that every trade risked exactly 1% of capital (no over/under-leveraging)

**Operational & Technical KPIs:**

- **System Uptime:** Percentage of market hours (9:15 AM - 3:30 PM) system was operational
- **Order Execution Success Rate:** Percentage of orders successfully placed/modified/cancelled
- **API Failure Incidents:** Count of FYERS API failures (logged, reviewed weekly, escalated if ≥3/week)
- **WebSocket Disconnections:** Frequency and average reconnection time
- **Data Accuracy:** Percentage match between system calculations (VWAP, EMA, RSI) and broker platform values
- **Audit Trail Completeness:** Verification that 100% of trades and skipped opportunities have logged reasoning

### Action Thresholds & Review Triggers

**Automated System Actions (No Human Override):**

- **3% Daily Loss Hit:** System automatically stops trading for remainder of day, no exceptions
- **WebSocket Disconnect >10 Seconds:** New trade execution pauses until reconnection confirmed
- **Order Placement Failure:** Maximum 2 retry attempts, then emergency square-off if position is open
- **SL Placement Failure:** Immediate market exit of position if stop-loss order cannot be placed

**Manual Review Triggers (System Continues, Human Analysis Required):**

- **3 Consecutive Losing Days:** Review audit trail for pattern, regime, or execution issues before next trading day
- **Monthly Drawdown >5% (Warning):** Review but continue; >8% triggers system pause pending full analysis
- **Win Rate <45% Over Rolling 20-Trade Window:** Flag for potential confidence weighting review (not immediate action)
- **API Failure ≥3 Times in Single Week:** Escalate to broker support, evaluate backup broker activation

**Scheduled Strategy Reviews (Periodic Optimization):**

- **Weekly Review:** Audit skipped trades, API failures, system uptime, pattern performance snapshot
- **Monthly Review:** Full performance analysis by pattern/timeframe/regime, calculate counterfactual vs. manual trading
- **Quarterly Review:** Confidence weighting adjustment consideration (requires minimum 200 trades of data)
- **Post-Event Review:** After RBI policy, F&O expiry, or major market event - analyze event calendar system performance

**Confidence Weighting Adjustment Protocol:**

- **Minimum Data Requirement:** 200 trades across all patterns before any confidence weight changes
- **Timing:** Only during monthly reviews, never mid-month (prevents reactionary adjustments)
- **Process:** Analyze correlation between confidence components (OBI, EMA, RSI, MACD, S/R, FII/DII) and trade outcomes
- **Example:** If FII/DII bias shows no correlation with win rate after 200 trades, reduce weight from 10% to 5% and redistribute

### Success Definition Summary

**stock_Automation succeeds when:**

1. **Paper Trading Phase:** All five validation metrics (win rate, profit factor, R/R, drawdown, Sharpe) pass simultaneously, demonstrating positive expectancy with acceptable risk
2. **Live Trading Phase:** Monthly counterfactual reports consistently show capital preserved through system discipline that manual trading would have violated
3. **Operational Phase:** System runs with 99.9% uptime, 100% rule adherence, and requires ≤15 minutes/day of human time
4. **Long-Term Validation:** Risk-adjusted returns (Sharpe >1.0) maintained over rolling quarters with drawdowns contained within defined limits

**Success is NOT defined by:**
- Maximizing win rate or monthly ROI in isolation
- Outperforming indices or other traders
- Generating immediate profits during paper trading phase

**Success IS defined by:**
- **Consistent execution** of proven strategy rules with zero emotional override
- **Positive expectancy** validated through rigorous testing before capital deployment
- **Capital preservation** through disciplined risk management and stop-loss honor
- **Auditability** of every decision with reasoning that enables continuous improvement
- **Operational autonomy** freeing human time while maintaining machine precision

---

## MVP Scope & Implementation Roadmap

### Scope Philosophy: Complete System, Not Minimum Feature Set

**stock_Automation's MVP is the COMPLETE system as specified**, not a reduced feature set for market validation. This differs from traditional startup MVPs because:

1. **Strategy is Pre-Validated:** The trading strategy has been proven through 3+ years of manual trading. We know it works - the challenge is automation precision, not product-market fit discovery.

2. **Confidence Engine Integrity:** Simplifying the 6-dimension confidence scoring engine (e.g., removing Order Flow's 30% weight) would test a different system entirely. All dimensions must be present from day one to validate the actual designed system.

3. **Multi-Timeframe Dependency:** Operating on a single timeframe (e.g., 15m only) would generate incorrect signals and invalidate paper trading data. The 1H > 15m > 5m priority hierarchy is essential.

4. **Phased Rollout = Development Sequencing:** The 14-week implementation timeline phases features for correct **dependency order** (e.g., database before regime detection, regime detection before stock selector), not for scope reduction. All phases ship before paper trading begins.

The MVP definition is: **The complete autonomous trading system capable of running paper trades with full feature parity to the designed specification.**

---

### Core Features - Complete System Architecture

**Phase 1: Foundation Infrastructure (Weeks 1-2)**

- **Event Calendar System:** PostgreSQL-backed calendar for RBI policy, F&O expiry, Union Budget, US Fed decisions with automatic recurring event population
- **Database Schema:** Trade logs, candle data, audit trail, FII/DII storage, regime logs, configuration versioning
- **FYERS API v3 Integration:** OAuth + TOTP authentication, WebSocket connections (data, depth, orders), order placement/modification/cancellation
- **Audit Trail Engine:** Every trade executed AND every opportunity skipped logged with complete reasoning
- **Telegram Alert System:** Configurable bot with color-coded alerts (RED: critical errors, YELLOW: trade events, GREEN: informational)

**Phase 2: Intelligence Layer (Weeks 2-3)**

- **Market Regime Detection:** ADX + VWAP consistency analysis on Nifty 50, runs every 15 minutes, classifies as Trending/Ranging/Volatile
- **Regime-Based Behavior Adaptation:** Dynamic confidence thresholds (75 for ranging, 85 for volatile), position sizing adjustments (50-100%), pattern filtering
- **Multi-Timeframe Scanning Engine:** Simultaneous 5-minute, 15-minute, and 1-hour candle monitoring with priority hierarchy (1H > 15m > 5m)
- **Universal Candlestick Rules Engine:** Previous candle overlap validation (<50%), equal size filter (5% tolerance = NO TRADE), wick tolerance, noise filter (<0.1% range)

**Phase 3: Stock Selection & Filtering (Weeks 3-4)**

- **Relative Strength Stock Selector:** Daily watchlist generation at 9:10 AM with 15-20 stocks, scoring based on RS vs Nifty (30 pts), liquidity min Rs 50 Cr (15 pts), ATR% min 0.5% (15 pts)
- **Market Capitalization Filter:** Large cap (>20,000 Cr) = full size, 70 confidence; Mid cap (5,000-20,000 Cr) = 80% size, 75 confidence; Small cap (<5,000 Cr) = BLOCKED
- **NSE Bhavcopy Integration:** Weekly market cap data refresh from NSE CSV or nsefin package

**Phase 4: Risk Management & Partial Profits (Weeks 4-5)**

- **Partial Profit Booking:** 50% position exit at 1R profit, SL moved to breakeven for remaining 50%, remainder managed by trailing SL
- **Position Sizing Engine:** Quantity = Risk Amount / SL Distance (e.g., 1% of 5L capital = Rs 5,000 risk, SL distance Rs 10/share = 500 shares)
- **Daily Loss Limit Enforcement:** 3% hard stop with automatic trading halt for remainder of day, RED alert notification
- **Trailing Stop Loss:** Locks 80% of peak unrealized profit, SL never moves backward, continuous monitoring via positions API
- **Concurrent Position Limit:** Maximum 3 open positions simultaneously (hard limit)
- **Per-Stock Allocation:** Maximum 20% of capital to any single instrument (pre-trade validation)

**Phase 5: Institutional Flow Analysis (Weeks 5-6)**

- **FII/DII Daily Scraper:** Automated scraper (Python requests + BeautifulSoup) hits nseindia.com/reports/fii-dii at 7 PM IST
- **Data Sources:** NSE FII/DII report + CDSL daily FII data (cross-referenced for accuracy)
- **PostgreSQL Storage:** Historical FII/DII data with daily net buy/sell values
- **Pre-Market Analysis:** 9:00 AM analysis calculates 5-day consecutive buying/selling patterns
- **Confidence Scoring Integration:** 5+ consecutive FII buying days = +10 for longs/-5 for shorts; 5+ selling days = +10 for shorts/-5 for longs; FII sell + DII buy (choppy) = -3 for all trades + 80% position size

**Phase 6: Enhanced Technical Indicators (Weeks 6-7)**

- **Enhanced EMA System:** 5m/15m use 9/20 EMA pair (faster reaction), 1H uses 20/50 EMA, gradient-based scoring (Price>Fast>Slow+slope = 25 pts, descending)
- **EMA Crossover Bonus:** Crossover within 3 candles of pattern detection = +8 confidence bonus
- **VWAP Standard Deviation Bands:** Daily reset at 9:15 AM, +/-1 SD and +/-2 SD bands, pattern at VWAP pullback (within 0.2%) = +10 confidence
- **VWAP Computation:** Real-time calculation from OHLCV + volume data (cumsum(price*vol)/cumsum(vol)), not API-provided
- **Enhanced Volume Profile Zones:** Dynamic lookback (5m: 150 candles, 15m: 100 candles, 1H: 50 candles), recency weighting (Weight = max(0.3, 1.0 - days_ago × 0.1))
- **Confluence Detection:** Volume cluster + VWAP band at same level (within 0.3%) = +15 confidence bonus

**Phase 7: Dynamic Exit System (Weeks 7-9)**

- **Priority-Based Exit Logic:** 6 exit types evaluated in priority order (SL > ATR Target > S/R Zone > Momentum Death > Dead Trade > Max Time)
- **ATR-Based Targets:** Profit ≥ 1.5x ATR (5m), 2x ATR (15m), 2.5x ATR (1H) = exit signal
- **Support/Resistance Zone Exits:** Next significant volume cluster + VWAP band = profit target
- **Momentum Death Detection:** RSI extreme (>70 or <30) + Volume Delta flip (OBI reversal) = early exit
- **Dead Trade Timeout:** <40% of target achieved at halfway candle count = exit as failed setup
- **Max Time Fallback:** Candle count + 2 safety buffer (5m: 6 candles, 15m: 4 candles, 1H: 2 candles)

**Phase 8: Opening Range Breakout Strategy (Weeks 9-10)**

- **ORB Capture Phase:** Record high/low from 9:15-9:45 AM (first 30 minutes)
- **Breakout Detection:** After 9:45 AM, candle close above ORB high = LONG, below ORB low = SHORT
- **ORB Stop Loss:** Opposite end of ORB range
- **ORB Target:** Range height projected from breakout point
- **Nifty Alignment Check:** LONG only if Nifty direction bullish, SHORT only if Nifty bearish (via FYERS getQuotes)
- **API Requirements:** Historical 5m candles for ORB range calculation, live WebSocket for breakout detection

**Phase 9: Order Flow & Market Microstructure (Weeks 10-12)**

- **FYERS DepthUpdate WebSocket:** Real-time 5-level bid/ask quantities for OBI calculation
- **Order Book Imbalance (OBI):** (Buy Qty - Sell Qty) / (Buy Qty + Sell Qty), ranges from -1 (all sellers) to +1 (all buyers)
- **OBI Scoring:** OBI >0.3 = +15 confidence (strong buyers), 0.15-0.3 = +10 (moderate buyers), 0-0.15 = +5 (slight buyers); mirror for bearish
- **Volume Delta Tracking:** Aggressive buyers (trades hitting ask) vs aggressive sellers (trades hitting bid), computed from trade-by-trade data
- **Tick-by-Tick Feed:** FYERS TBT WebSocket for NFO instruments (50-level DOM + every trade execution), used for granular Volume Delta calculation
- **Large Order Detection:** Flag when single order book level has quantity >5x average order size, indicates institutional participation
- **Confidence Weight:** Order Flow component carries 30% of total confidence score (highest of any dimension)

**Phase 10: Complete Pattern Library & Confidence Engine (Weeks 12-14)**

- **38+ Candlestick & Chart Patterns:** Morning Star (+12), Evening Star (+12), Bullish/Bearish Engulfing (+10), Hammer (+8), Shooting Star (+7), Three White Soldiers/Black Crows (+11), Abandoned Baby (+15), Head & Shoulders (+14), Double Top/Bottom (+11), Triple Top/Bottom (+13), Cup & Handle (+12), Bull/Bear Flag (+9), Ascending/Descending Triangle (+10), Symmetrical Triangle (+7), Rising/Falling Wedge (+8/+9), Fake Breakout Reversal (+10), ORB Breakout (+10), plus 20+ additional patterns
- **Full 6-Dimension Confidence Scoring Engine:**
  - Order Flow (OBI + Vol Delta): 30% weight, gradient-based scoring
  - EMA Alignment (9/20 or 20/50): 20% weight, slope analysis
  - RSI Momentum (14): 15% weight, sweet-spot scoring (40-65 bullish, 35-60 bearish)
  - MACD Trend: 15% weight, histogram acceleration detection
  - S/R Zone + VWAP: 10% weight, confluence detection
  - FII/DII Bias: 10% weight, 5-day consecutive patterns
- **Final Score Formula:** (Order Flow + EMA + RSI + MACD + S/R + FII/DII) + Pattern Modifier + Market Cap Adj + EMA Crossover Bonus + Volume Bonus, clamped to 0-100
- **Dynamic Thresholds:** Normal large cap = 70, mid cap = 75, F&O expiry = 80, volatile regime = 85, <threshold = NO TRADE logged with reason

**Phase 11: Dashboard & User Interface (Week 14)**

- **React + shadcn/ui:** Dark theme trading terminal optimized for real-time monitoring
- **FastAPI Backend:** WebSocket connections for live data streaming to frontend
- **Live Positions Panel:** Real-time P&L, entry price, current price, unrealized profit, SL price, target price, time in trade
- **Kill Switch:** Emergency button (red, prominent) + Telegram command to immediately square off all positions
- **Trade History:** Filterable table (date range, pattern type, timeframe, win/loss, confidence range) with exportable CSV
- **Backtesting UI:** Date picker, capital input, pattern multi-select, timeframe multi-select, "Run Backtest" button, results display (win rate, profit factor, Sharpe, drawdown, equity curve visualization)
- **Configuration Panel:** All 150+ parameters with input fields, validation, tooltips, instant save, reset to default
- **FII/DII Panel:** 5-day historical chart, current bias indicator, net buy/sell values
- **Pattern Monitor:** Real-time detected patterns (executed and skipped) with confidence scores and skip reasons
- **System Health:** Uptime, WebSocket status, API failure count, last successful order timestamp

**Phase 12: Frozen Backtesting Engine (Week 14)**

- **Frozen Logic Principle:** Backtest code is byte-for-byte identical to live trading code, version-controlled, no divergence
- **Backtest Inputs:** Stock(s), date range, starting capital, pattern selection (multi-select), timeframe selection, all risk parameters (pulled from live config)
- **Backtest Outputs:** Win rate, profit factor, expectancy, Sharpe ratio, max drawdown, recovery factor, trade-by-trade log with entry/exit/reasoning
- **Equity Curve Visualization:** Daily equity progression chart with drawdown overlay
- **Sensitivity Testing:** Multi-stock backtests, parameter sweep (e.g., test confidence thresholds 65/70/75/80), regime-specific performance analysis
- **Validation:** Historical backtest results must be reproducible (same date range + parameters = identical results)

**Phase 13: SEBI Compliance & Production Deployment (Week 14)**

- **Static IP Whitelisting:** AWS Mumbai VPS with dedicated static IP, whitelisted with FYERS and Zerodha broker accounts
- **Encrypted Credentials:** PostgreSQL encrypted storage for API keys, secrets, tokens with AES-256 encryption
- **2FA TOTP Automation:** TOTP generation for FYERS/Zerodha login flow, refresh token mechanism for autonomous daily startup (no manual intervention)
- **Order-Per-Second (OPS) Throttling:** System designed for 3-5 OPS, hard throttle at 8 OPS to stay under SEBI 10 OPS limit
- **5-Year Audit Trail Archival:** Full trade logs, candle data, regime logs, configuration versions stored with archival policy
- **Auto-Logout:** System logs out of broker sessions at 11:59 PM IST (SEBI requirement for daily session termination)
- **Zerodha Failover Integration:** Secondary broker API (Zerodha Kite Connect) for emergency position management, backup data validation
- **Process Management:** Systemd + Supervisor for auto-restart, watchdog monitoring, crash recovery
- **Monitoring:** Prometheus + Grafana dashboards for system health, latency metrics, API failure tracking
- **AWS Mumbai Deployment:** ap-south-1 region (Indian hosting for SEBI compliance), t3.medium instance, Ubuntu 22.04 LTS

**Phase 14: Paper Trading Validation (Months 1-3 Post-Build)**

- **3-Month Validation Period:** Minimum 100 paper trades required before capital deployment decision
- **Parallel Manual Analysis:** First month runs system alongside manual pattern detection to validate accuracy
- **All KPIs Tracked:** Win rate, profit factor, Sharpe ratio, max drawdown, rule adherence, SL honor rate, system uptime (as defined in Success Metrics section)
- **Counterfactual Reporting:** Daily reports flag every instance where system discipline differed from expected manual trading behavior
- **Capital Deployment Gate:** ALL five validation metrics (≥50% win rate, ≥1.5 profit factor, ≥1:1.5 R/R, ≤8% monthly drawdown, >1.0 Sharpe) must pass simultaneously

---

### Critical Addition: Full Dynamic Configuration System

**Configuration Philosophy:** Zero hardcoded parameters. Every threshold, weight, period, and toggle must be dynamically adjustable through the dashboard UI without touching code.

**Configuration Categories - 150+ Adjustable Parameters:**

All configuration parameters are stored in PostgreSQL with version control, allowing real-time adjustment through the dashboard without code changes. Every parameter change is logged with timestamp, previous value, and new value, and linked to trades for performance correlation analysis.

**Core Configurable Systems:**
- Confidence scoring weights (6 dimensions, must sum to 100%)
- Confidence thresholds (by market cap and regime)
- EMA/RSI/MACD periods and settings
- Risk management percentages and limits
- Pattern enable/disable toggles and modifiers
- Market regime detection thresholds
- Order flow OBI thresholds
- VWAP and volume profile parameters
- Timeframe toggles and exit candle limits
- Session timings and schedules
- Stock selection criteria and filters
- FII/DII scoring rules
- Alert configuration and broker credentials

Full parameter list detailed in specification documents with input validation, default values, min/max ranges, and tooltip descriptions for each setting.

---

### Out of Scope for MVP

**Intentionally Excluded - Post-MVP Enhancements:**

1. **Multi-Account Support:** Single-user design for Amit's personal capital management
2. **Options/F&O Trading:** Equity intraday only; options require Greeks, different risk models
3. **Swing/Positional Trading:** Pure intraday system; overnight positions require different risk approach
4. **Machine Learning Confidence Weights:** Rule-based only initially; ML requires 1000+ trades of training data
5. **Social Trading / Signal Sharing:** Personal tool, not commercial service; regulatory implications
6. **Mobile Native App:** Web dashboard accessible on mobile browser is sufficient
7. **Voice Alerts:** Telegram text alerts adequate; voice calls unnecessary complexity
8. **Additional Broker Integrations:** FYERS primary + Zerodha failover only
9. **Cryptocurrency Trading:** Equity-only system; crypto is fundamentally different asset class
10. **Automated Strategy Discovery:** Executes predefined patterns only; pattern mining is post-MVP research

**Boundary Justification:** These features don't contribute to validating the core hypothesis (machine discipline beats human execution), add significant complexity, and can be added post-validation if MVP succeeds.

---

### MVP Success Criteria

**Validation Gate for Real Capital Deployment:**

**ALL conditions must be met simultaneously:**

**Paper Trading Performance (3-Month Validation):**
1. Win Rate ≥50% over minimum 100 paper trades
2. Profit Factor ≥1.5 (gross profit / gross loss ratio)
3. Average Risk/Reward Realized ≥1:1.5 (actual exits, not theoretical)
4. Maximum Monthly Drawdown ≤8% in any single month
5. Sharpe Ratio >1.0 over complete 3-month period

**System Discipline Validation (Zero Tolerance):**
- Rule Adherence Rate = 100%
- Stop-Loss Honor Rate = 100%
- Daily Loss Limit Breaches = 0
- Order Execution Success Rate ≥99%

**Operational Reliability:**
- System Uptime ≥99.9% during market hours
- WebSocket Reconnection <10 seconds
- Broker Statement Reconciliation = 100%
- Audit Trail Completeness = 100%

**Counterfactual Validation:**
- Monthly reports must demonstrate ≥3 instances where system discipline prevented larger losses that manual trading would have incurred
- Capital Preserved Through Discipline must show positive cumulative value

**Decision Criterion:** If ANY metric fails, paper trading continues until ALL metrics pass. If metrics don't converge after 6 months, strategy requires fundamental revision.

---

### Future Vision (Post-MVP, 12-24 Months)

**If MVP achieves sustained success with real capital (6+ months live trading with positive expectancy):**

**Phase 2.0: Multi-Strategy Expansion**
- Swing trading module (1-5 day holding periods)
- Options strategies (Nifty/BankNifty straddles, directional)
- Futures trading with margin efficiency and rollover logic

**Phase 2.0: Advanced Intelligence**
- Machine learning confidence weight optimization after 1000+ trades
- Pattern discovery engine mining historical data for new profitable setups
- Regime prediction models (forecasting 15-30 minutes ahead)
- News sentiment analysis integration

**Phase 2.0: Scale & Efficiency**
- Multi-account management (different family members, capital pools)
- Portfolio-level risk management across accounts
- Tax optimization module (STCG/LTCG tracking, quarterly calculations)

**Phase 2.0: Research & Analytics**
- Pattern performance heatmaps by regime/timeframe/market cap
- Parameter sensitivity dashboards with real-time impact visualization
- Market microstructure research tools for discovering new signals
- Advanced backtesting lab with walk-forward analysis and Monte Carlo simulation

**Phase 3.0: Autonomous Capital Management**
- Portfolio construction optimizer allocating across strategies
- Dynamic capital scaling based on market opportunity
- Multi-asset expansion (commodities, currency futures, international)
- Fully autonomous wealth management across asset classes

**Vision Constraint:** All enhancements must preserve core principle of machine discipline with complete auditability. No black-box decision-making.
