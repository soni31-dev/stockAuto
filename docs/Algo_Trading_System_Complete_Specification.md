# **Algo Trading System**
### Complete Specification & Pattern Reference Document

Indian Equity Markets (NSE / BSE)

Version 2.0 | February 2026

##### Prepared for: Client Project Delivery


This document consolidates the complete system architecture, execution logic, risk management framework,
all candlestick patterns, all classic chart patterns, backtesting specifications, alert systems, and SEBI
regulatory compliance requirements for the Algo Trading System targeting Indian equity markets (NSE/BSE).

|Version|Date|Description|Author|
|---|---|---|---|
|1.0|Initial|Original discussion document|Client|
|2.0|17/02/2026|Expanded specification with all patterns + SEBI c|ompliance<br>Dev Team|



CONFIDENTIAL — For Development Team Use Only


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **Table of Contents**


**1.** Introduction & System Overview

**2.** Multi-Timeframe Trading Logic

**3.** Confidence Scoring Engine

**4.** Risk Management Framework

**5.** Kill Switch & Crash Handling

**6.** Alerts & Notification System

**7.** Database & Trade History

**8.** Backtesting Module

**9.** Universal Candlestick Rules

**10.** SINGLE-CANDLE PATTERNS

10.1 Doji | 10.2 Marubozu | 10.3 Hammer | 10.4 Hanging Man
10.5 Shooting Star | 10.6 Inverted Hammer | 10.7 Spinning Top

**11.** DUAL-CANDLE PATTERNS

11.1 Bullish Engulfing | 11.2 Bearish Engulfing | 11.3 Piercing Line
11.4 Dark Cloud Cover | 11.5 Tweezer Top | 11.6 Tweezer Bottom
11.7 Bullish Harami | 11.8 Bearish Harami

**12.** TRIPLE-CANDLE PATTERNS

12.1 Morning Star | 12.2 Evening Star | 12.3 Three White Soldiers
12.4 Three Black Crows | 12.5 Three Inside Up/Down
12.6 Abandoned Baby | 12.7 Rising/Falling Three Methods

**13.** SPECIAL CANDLESTICK SETUPS

13.1 Fake Breakout & Reversal | 13.2 Support/Resistance Zones

**14.** CLASSIC CHART PATTERNS — REVERSAL

14.1 Head & Shoulders | 14.2 Inverse Head & Shoulders
14.3 Double Top | 14.4 Double Bottom
14.5 Triple Top | 14.6 Triple Bottom
14.7 Rounding Top | 14.8 Rounding Bottom

**15.** CLASSIC CHART PATTERNS — CONTINUATION

15.1 Bull Flag | 15.2 Bear Flag | 15.3 Bull Pennant | 15.4 Bear Pennant
15.5 Ascending Triangle | 15.6 Descending Triangle
15.7 Symmetrical Triangle | 15.8 Rising Wedge | 15.9 Falling Wedge

**16.** CLASSIC CHART PATTERNS — BREAKOUT

16.1 Cup & Handle | 16.2 Inverse Cup & Handle
16.3 Broadening Formation | 16.4 Channel Patterns

**17.** Indian Market (NSE/BSE) Specific Considerations

**18.** SEBI Algo Trading Regulatory Compliance

**19.** Broker API Integration (Zerodha / Angel One)

**20.** Indicator Configuration Reference


Indian Equity (NSE/BSE) Page 2 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL


**21.** Pattern Confidence Matrix

**22.** System Deployment Architecture

**23.** Glossary


Indian Equity (NSE/BSE) Page 3 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **1. Introduction & System Overview**


This document serves as the definitive specification for the Algo Trading System designed for the Indian equity
markets, specifically targeting instruments listed on the National Stock Exchange (NSE) and Bombay Stock
Exchange (BSE). The system is engineered to execute trades automatically based on a comprehensive set of
candlestick patterns, classic chart patterns, technical indicators, and risk management rules.

The system operates across multiple timeframes (5-minute, 15-minute, and 1-hour) simultaneously, scanning
for pattern formations, validating them against the confidence scoring engine, and executing trades only when
all criteria are met. Every trade — whether executed or skipped — is logged with full reasoning for auditability.

#### **1.1 System Objectives**

    - Automated pattern detection across candlestick and classic chart patterns

    - Multi-timeframe analysis with priority-based execution

    - Confidence-scored trade decisions with minimum threshold enforcement

    - Real-time risk management with dynamic position sizing

    - Full SEBI compliance for retail algo trading on NSE/BSE

    - Comprehensive audit trail with trade/skip reason logging

    - Integrated backtesting engine mirroring live trading logic

#### **1.2 Technology Stack**

|Component|Technology|Purpose|
|---|---|---|
|Backend Engine|Python 3.11+<br>Co|re trading logic, pattern detection, order managem|
|Broker API<br>Ze|rodha Kite Connect / Angel One SmartA<br>O|PI<br>rder execution, market data, portfolio managemen|
|Database|PostgreSQL 15+|Trade logs, candle data, pattern history, audit trail|
|Real-Time Data|WebSocket (Kite/SmartAPI)|Live tick data and OHLCV streaming|
|Alerts|Telegram Bot API + Discord Webhook|Trade notifications, error alerts, daily reports|
|Dashboard|React.js + FastAPI<br>Ma|nual controls, kill switch, trade history, backtesting|
|Hosting|Indian VPS/Cloud (SEBI Compliant)|Static IP, low latency to NSE/BSE servers|
|Backtesting|Custom Python Engine<br>H|istorical pattern validation, equity curve generatio|


#### **1.3 Market Hours & Trading Session**

The system operates within NSE/BSE market hours: Pre-open session from 9:00 AM to 9:15 AM IST, regular
trading from 9:15 AM to 3:30 PM IST. The system begins candle scanning from the first complete candle after
market open and stops initiating new trades 30 minutes before market close (configurable). All open intraday
positions are auto-squared-off before 3:20 PM IST to avoid exchange-level auto square-off penalties.


Indian Equity (NSE/BSE) Page 4 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **2. Multi-Timeframe Trading Logic**


The system simultaneously monitors three timeframes for each tracked instrument. All timeframes run
independent scanning loops but share a unified execution engine that enforces priority rules.

|Timeframe|Candle Duration|Primary Use|Exit Window|Priority|
|---|---|---|---|---|
|5 Minute|5 min|Scalping / Quick reversals|Max 4-6 candles|3 (Lowest)|
|15 Minute|15 min|Intraday swing trades|Max 4 candles|2 (Medium)|
|1 Hour|60 min|Larger moves / Trend trades|Max 2 candles|1 (Highest)|


#### **2.1 Execution Priority Rules**

When multiple signals fire simultaneously across timeframes at the same candle close, the system enforces
strict priority: 1 Hour > 15 Minute > 5 Minute. The higher-timeframe signal takes precedence because it
represents a more significant market structure event.


    - If a 1H signal and a 5m signal fire at the same time, only the 1H trade is executed.

    - After execution, the system resets all scanning and begins fresh detection.

    - A signal on a lower timeframe will NOT override an active trade from a higher timeframe.

    - If a higher-timeframe trade is active, lower-timeframe signals are logged but not executed (tagged as
'SKIPPED — Higher TF active').

#### **2.2 Candle Completion Requirement**

The system ONLY evaluates patterns on fully closed candles. No pattern detection or trade decision is made
on an incomplete (still-forming) candle. This prevents false signals from intra-candle price spikes. The sole
exception is the Morning Star pattern, which has a locked rule for entry at the last moment of Doji close.


Indian Equity (NSE/BSE) Page 5 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **3. Confidence Scoring Engine**


Every detected pattern is assigned a confidence score before trade execution. The score is derived from the
alignment of three core technical indicators with the pattern's expected direction. Trades are only allowed
when the composite confidence score reaches or exceeds 70 out of 100.

#### **3.1 Scoring Components**

|Indicator|Weight|Bullish Criteria|Bearish Criteria|
|---|---|---|---|
|EMA (20/50)|35%|Price above both EMAs, 20 > 50|Price below both EMAs, 20 < 50|
|RSI (14)|30%|RSI 40-65 (room to run up)|RSI 35-60 (room to fall)|
|MACD|35%<br>|MACD line above signal, histogram green|MACD line below signal, histogram red|


#### **3.2 Confidence Thresholds**

|Score Range|Classification|Action|
|---|---|---|
|80–100|High Confidence|Full position size, immediate execution|
|70–79|Standard Confidence|Full position size, execute with normal SL|
|60–69|Moderate Confidence|Trade ONLY if strong structure support, reduced position (70%)|
|Below 60|Low Confidence|NO TRADE — Signal logged as skipped with reason|


#### **3.3 Confidence Decay During Trade**

Once a trade is active, the system continuously monitors the confidence score. If the score drops below 60
during an active trade, the system triggers an early exit alert. If it drops below 50, an automatic exit is initiated
regardless of the current P&L; status. This acts as a secondary safety net beyond the stop-loss.


Indian Equity (NSE/BSE) Page 6 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **4. Risk Management Framework**


The risk management system is multi-layered and enforced at the system level — it cannot be overridden by
pattern signals. Every trade must pass risk validation before execution, and continuous monitoring ensures no
single trade or day can breach defined risk limits.

#### **4.1 Position Sizing**

**Formula:** Quantity = Risk Amount / SL Distance

Risk Amount can be defined as either a fixed rupee value or a percentage of total capital. The SL (stop-loss)
distance is determined by the specific pattern's rules and is measured from the entry price to the SL price.


_**Note:**_ _Example: If total capital is INR 5,00,000 and risk per trade is 1% (INR 5,000), and SL distance for a Hammer_
_pattern is INR 10 per share, then Quantity = 5000 / 10 = 500 shares._

#### **4.2 Risk Parameters**

|Parameter|Default Value|Configurable|Description|
|---|---|---|---|
|Risk Per Trade|1% of capital|Yes|Maximum loss allowed on a single trade|
|Daily Loss Limit|3% of capital|Yes|System stops trading for the day if breached|
|Per-Stock Allocation|20% of capital|Yes|Maximum capital deployed to one instrument|
|Trailing SL|80% of profit|Yes|SL trails to lock in 80% of peak unrealized profit|
|Max Open Positions|3|Yes|Maximum concurrent active trades|
|Time-Based Exit|30 min before close|Yes|Force exit if trade still open near market close|


#### **4.3 Trailing Stop-Loss Mechanism**

The trailing SL activates once the trade moves a configurable distance in favor (default: 0.5% profit). Once
activated, the SL trails at 80% of the peak unrealized profit. For example, if a long trade achieves INR 20
unrealized profit per share, the SL locks at INR 16 profit (80%). If the price then reverses, the trade exits at
INR 16 profit rather than waiting for the original SL.

#### **4.4 Daily Loss Limit Protocol**

When the daily loss limit is breached, the system: (1) Squares off all open positions immediately, (2) Disables
all new trade entries for the remainder of the trading day, (3) Sends a RED alert via Telegram and Discord, (4)
Logs the event with full details in the database.


Indian Equity (NSE/BSE) Page 7 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **5. Kill Switch & Crash Handling**


The system includes both manual and automatic emergency mechanisms to protect capital during unforeseen
circumstances such as server failures, API outages, or extreme market events.

#### **5.1 Manual Kill Switch**

Available on the web dashboard as a prominent red button. When activated: all open positions are
immediately squared off at market price, all pending/trigger orders are cancelled, the system enters 'HALTED'
state and will not place any new orders until manually restarted. A RED alert is sent to all configured
notification channels.

#### **5.2 Automatic Emergency Triggers**

|Trigger Event|Action|Recovery|
|---|---|---|
|Broker API Failure|Square off all positions, halt systemAut|o-retry after 60s, manual restart if persis|
|Engine Process Crash|DB state persists, positions remain|Auto-restart from last known state|
|Server Restart|All states restored from PostgreSQL Re|sume scanning from next complete can|
|Network Timeout (>10s)|Alert sent, order retry with backoff|Auto-recovery on reconnection|
|Data Feed Gap (>2 candles)|Pause trading, alert sent|Resume when data feed stabilizes|


#### **5.3 State Persistence**

All open positions, stop-loss levels, trailing SL states, active pattern contexts, and system configuration are
continuously persisted to PostgreSQL. After any restart, the system reads the last known state and resumes
from exactly where it left off. No manual intervention is needed for state recovery.


Indian Equity (NSE/BSE) Page 8 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **6. Alerts & Notification System**

#### **6.1 Notification Channels**

     - **Primary:** Telegram Bot (configurable bot name, supports multiple accounts/groups)

     - **Secondary:** Discord Webhook (backup channel, same alert content)

#### **6.2 Alert Classification**

|Alert Level|Color|Use Case|Examples|
|---|---|---|---|
|CRITICAL|RED|System errors, risk breaches|API failure, daily loss limit hit, kill switch activated|
|TRADE EVENT|YELLOW|Trade-related actions Trad|e entry, exit, SL hit, trailing SL trigger, pattern dete|
|INFORMATIONAL|GREEN|System status, reports|System started, daily P&L summary, heartbeat|


#### **6.3 Alert Content Format**

Every alert contains: timestamp (IST), alert level, stock symbol, timeframe, pattern name (if applicable),
entry/exit price, quantity, P&L; (for exits), confidence score, and any relevant notes. Trade entry alerts also
include the calculated SL and target levels.


Indian Equity (NSE/BSE) Page 9 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **7. Database & Trade History**


PostgreSQL serves as the central data store. The database maintains complete history of all market data,
pattern detections, trades, and system events. All data is retained for a minimum of 5 years to comply with
SEBI audit trail requirements.

#### **7.1 Core Tables**

|Table|Purpose|Key Fields|
|---|---|---|
|candle_data|Raw OHLCV data per timeframe|symbol, timeframe, timestamp, O, H, L, C, volume|
|detected_patterns|All detected patterns<br>sy|mbol, timeframe, pattern_type, confidence, timesta|
|trades|Executed trades<br>tr|ade_id, symbol, direction, entry, exit, qty, pnl, reas|
|skipped_trades|Patterns detected but not traded|pattern_type, skip_reason, confidence, timestamp|
|daily_reports|End-of-day summaries|date, total_pnl, trades_taken, win_rate, drawdown|
|system_events|Kill switch, crashes, alerts|event_type, timestamp, details, severity|
|risk_state|Current risk utilization|daily_loss, open_positions, capital_deployed|


#### **7.2 History Tab Features**

    - Filter by: daily, weekly, monthly, custom date range

    - Filter by: stock symbol, pattern type, timeframe, trade outcome (win/loss)

    - Export to CSV/Excel for external analysis

    - Visual equity curve and drawdown chart on the dashboard


Indian Equity (NSE/BSE) Page 10 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **8. Backtesting Module (Frozen Logic)**


The backtesting engine uses the exact same pattern detection, confidence scoring, and risk management logic
as the live system. This ensures that backtested results are directly comparable to live performance. The
backtest module is marked 'FROZEN' — meaning no modifications to the core logic are permitted without
re-validation of all historical test results.

#### **8.1 Backtest Inputs**

    - Stock(s): Single stock or batch of multiple stocks

    - Date Range: Start and end dates for historical analysis

    - Timeframe: 5m, 15m, 1H or all three simultaneously

    - Risk Settings: Same parameters as live trading (risk %, SL rules, position sizing)

    - Pattern Selection: Choose specific patterns or run all patterns

#### **8.2 Backtest Outputs**

|Metric|Description|
|---|---|
|Win Rate|Percentage of trades that were profitable|
|Profit Factor|Ratio of gross profit to gross loss|
|Maximum Drawdown|Largest peak-to-trough decline in equity curve|
|Sharpe Ratio|Risk-adjusted return measurement|
|Average Trade P&L|Mean profit/loss per trade in INR|
|Max Consecutive Losses|Longest streak of losing trades|
|Equity Curve|Visual chart of cumulative P&L over time|
|Trade Log|Complete list of every trade with entry, exit, pattern, confidence|


#### **8.3 Sensitivity Testing**

The backtester supports parameter sensitivity analysis — testing how results change when key parameters
(SL percentage, confidence threshold, trailing SL activation level) are varied across a range. This helps
identify the optimal parameter set and ensures the strategy is robust rather than overfit to a specific parameter
combination.


Indian Equity (NSE/BSE) Page 11 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **9. Universal Candlestick Rules**


These rules apply to ALL candlestick pattern detections, regardless of the specific pattern type. They serve as
pre-validation filters — a pattern is only considered valid if it passes all universal rules.

#### **9.1 Previous Candle Overlap Rule**

The previous candle (the candle immediately before the pattern's entry candle) must NOT cover more than
50% of the entry candle's total range (body + wick combined). If the previous candle's body strongly overlaps
the entry candle, the pattern is invalidated because it suggests the market structure is not clean enough for a
reliable pattern setup.

#### **9.2 Equal Size Candle Rule**

If consecutive candles within a pattern formation are of equal size (within a 5% tolerance), the pattern is
marked as NO TRADE. Equal-sized candles indicate market indecision or consolidation, which reduces the
reliability of any directional pattern signal.

#### **9.3 Wick Tolerance**

Reasonable wicks are allowed on candles within a pattern formation. However, strong body overlap between
adjacent candles is NOT allowed. The distinction is: a wick touching the previous candle's range is acceptable,
but the body of one candle should not significantly overlap the body of the adjacent candle (unless the pattern
definition specifically requires it, such as Engulfing patterns).

#### **9.4 Noise Candle Filter**

Candles with extremely small ranges (less than 0.1% of the instrument's price) are classified as noise candles
and are ignored during pattern detection. These micro-candles typically occur during low-volume periods and
do not carry meaningful price action information.

#### **9.5 Volume Confirmation**

For all patterns, the system checks that the pattern-forming candles have volume at or above 70% of the
20-period average volume. Patterns forming on abnormally low volume are penalized in the confidence score
(minus 10 points). Patterns with volume above 150% of average receive a confidence bonus (plus 5 points).


Indian Equity (NSE/BSE) Page 12 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **10. Single-Candle Patterns**

#### **10.1 Doji**

The Doji is the core building block of many multi-candle patterns. It represents complete market indecision
where the open and close prices are nearly identical. The Doji itself is not a trade signal — it becomes
significant when it appears within the context of a trend or as part of a multi-candle formation.

|Doji Type|Body Size (% of range)|Classification|Usage|
|---|---|---|---|
|Pure Doji|0–5%|Strongest indecision signal|Core of Morning/Evening Star|
|Small Doji|5–10%|Strong indecision|Valid for most patterns|
|Medium Doji|10–15%|Moderate indecision|Valid with supporting context|
|Spinning Top|15–20%|Mild indecision (still Doji)<br>V|alid only with strong trend conte|



**Doji Validation Rule:**

The Doji's wick (shadow) must NOT exceed 50% of the previous candle's total range. If the Doji's wick is
excessively long relative to the prior candle, it is disqualified because it suggests a volatile rejection rather than
genuine indecision.

#### **10.2 Marubozu**

A Marubozu is a candle with no wicks (or negligible wicks under 1% of the candle's range). The entire range is
the body, indicating extremely strong conviction in one direction. It is a powerful signal of momentum.

|Parameter|Bullish Marubozu|Bearish Marubozu|
|---|---|---|
|Appearance|Strong green body, no wicks|Strong red body, no wicks|
|Market Context|Occurs in uptrend or at reversal bottom|Occurs in downtrend or at reversal top|
|Entry|At candle close|At candle close|
|Stop-Loss|30% of Marubozu candle body from entry|30% of Marubozu candle body from entry|
|Target / Exit|Max 2 candles holding period|Max 2 candles holding period|
|Confidence Boost|+10 if volume > 2x average|+10 if volume > 2x average|



_**Note:**_ _Abnormally long Marubozu candles (body > 3% of stock price) should be treated with caution — the SL_
_distance may be too large for favorable risk/reward. The system logs these as 'Oversized Marubozu' and reduces_
_position size by 50%._

#### **10.3 Hammer**

The Hammer is a bullish reversal pattern that occurs exclusively at the bottom of a downtrend. It signals that
sellers pushed the price down significantly during the candle, but buyers regained control and pushed the price
back up near the open, creating a long lower shadow.


Indian Equity (NSE/BSE) Page 13 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

|Parameter|Rule|
|---|---|
|Trend Context|Must occur in a confirmed downtrend (price below 20-EMA)|
|Upper Wick|No upper wick (or negligible, <2% of total range)|
|Lower Wick|Must be at least 3x the body length|
|Body Color|Either green or red (green preferred for higher confidence)|
|Entry Trigger|Next candle closes above Hammer's high|
|Stop-Loss|50% of Hammer candle (measured from Hammer low)|
|Exit|Maximum 6 candles after entry|
|Validation|Volume should be above average; pattern near support zone adds confidence|


#### **10.4 Hanging Man**

The Hanging Man is the bearish counterpart of the Hammer. It has the same shape (long lower shadow, small
body at the top) but occurs at the TOP of an uptrend, signaling potential reversal.

|Parameter|Rule|
|---|---|
|Trend Context|Must occur at the top of a confirmed uptrend (price above 20-EMA)|
|Shape|Identical to Hammer — long lower wick (3x body), small/no upper wick|
|Entry Trigger|Price breaks down below the Hanging Man's low|
|Stop-Loss|50% of Hanging Man candle (measured from high)|
|Exit|Maximum 2 candles after entry|
|Direction|Short / Sell signal only|


#### **10.5 Shooting Star**

The Shooting Star is a bearish reversal pattern at the top of an uptrend. It has a long upper shadow (at least 2x
the body), a small body near the low of the candle, and little to no lower shadow. It indicates that buyers
pushed the price up but sellers overwhelmed them by the close.

|Parameter|Rule|
|---|---|
|Trend Context|Must occur in confirmed uptrend|
|Upper Wick|At least 2x the body length|
|Lower Wick|Minimal or absent (<10% of total range)|
|Entry Trigger|Next candle closes below Shooting Star's low|
|Stop-Loss|Above Shooting Star's high + buffer (ATR-based)|
|Exit|Maximum 4 candles after entry|
|Direction|Short / Sell signal|



Indian Equity (NSE/BSE) Page 14 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

#### **10.6 Inverted Hammer**

The Inverted Hammer appears at the bottom of a downtrend. It has a long upper shadow, small body near the
low, and minimal lower shadow. It signals potential bullish reversal as buyers attempted to push prices up.
Confirmation is required — the next candle must close above the Inverted Hammer's high.

|Parameter|Rule|
|---|---|
|Trend Context|Must occur in confirmed downtrend|
|Upper Wick|At least 2x the body length|
|Lower Wick|Minimal or absent|
|Entry Trigger|Next candle closes above Inverted Hammer's high|
|Stop-Loss|Below Inverted Hammer's low + buffer|
|Exit|Maximum 4 candles after entry|
|Direction|Buy / Long signal|


#### **10.7 Spinning Top**

The Spinning Top has a small body (15-20% of total range) with upper and lower shadows of roughly equal
length. It represents indecision. On its own, it is NOT a trading signal — but it increases confidence when
appearing in multi-candle patterns (similar to Doji usage). If it appears after a strong trend candle, it may signal
the trend is losing momentum.

|Parameter|Rule|
|---|---|
|Body Size|15-20% of total candle range|
|Shadows|Both upper and lower shadows present, roughly equal|
|Standalone Trade|NOT a standalone trade signal|
|Use in Patterns<br>Ca|n substitute for Doji in Morning Star, Evening Star patterns (with confidence penalty of|



Indian Equity (NSE/BSE) Page 15 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **11. Dual-Candle Patterns**

#### **11.1 Bullish Engulfing**

A large green (bullish) candle completely engulfs the body AND wicks of the preceding red (bearish) candle.
The engulfing candle's open is lower than the prior candle's low, and its close is higher than the prior candle's
high. This is a strong bullish reversal signal.

|Parameter|Rule|
|---|---|
|Trend Context|Must occur in a downtrend or at a support level|
|Engulfing Requirement|Full body + wick engulf mandatory (not just body)|
|Entry|At the engulfing candle's close|
|Stop-Loss|50% of the engulfing candle (measured from low)|
|Exit|Maximum 4 candles for 5m/15m; 2 candles for 1H|
|Volume|Engulfing candle volume should be > prior candle volume|
|Confidence Boost|+5 if at support zone, +5 if volume > 2x average|


#### **11.2 Bearish Engulfing**

The mirror image of Bullish Engulfing. A large red candle completely engulfs the preceding green candle's
body and wicks. It signals bearish reversal at the top of an uptrend.

|Parameter|Rule|
|---|---|
|Trend Context|Must occur in an uptrend or at a resistance level|
|Engulfing Requirement|Full body + wick engulf mandatory|
|Entry|At the engulfing candle's close|
|Stop-Loss|50% of the engulfing candle (measured from high)|
|Exit|Maximum 4 candles for 5m/15m; 2 candles for 1H|
|Direction|Short / Sell signal|


#### **11.3 Piercing Line**

A two-candle bullish reversal pattern. The first candle is a strong bearish (red) candle. The second candle
opens below the first candle's low but closes above the 50% midpoint of the first candle's body. It shows that
buyers are stepping in aggressively after a sell-off.

|Parameter|Rule|
|---|---|
|Candle 1|Strong red candle in a downtrend|
|Candle 2|Opens below C1 low, closes above C1 body midpoint (>50%)|



Indian Equity (NSE/BSE) Page 16 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

|Parameter|Rule|
|---|---|
|Entry|At Candle 2 close|
|Stop-Loss|Below Candle 2's low|
|Exit|Maximum 4 candles|
|Minimum Penetration|Candle 2 must close above 50% of Candle 1 body — below 50% is invalid|


#### **11.4 Dark Cloud Cover**

The bearish counterpart of the Piercing Line. The first candle is a strong bullish candle, and the second candle
opens above the first candle's high but closes below the 50% midpoint of the first candle's body. It signals
bearish reversal.

|Parameter|Rule|
|---|---|
|Candle 1|Strong green candle in an uptrend|
|Candle 2|Opens above C1 high, closes below C1 body midpoint (<50%)|
|Entry|At Candle 2 close|
|Stop-Loss|Above Candle 2's high|
|Exit|Maximum 4 candles|
|Direction|Short / Sell signal|


#### **11.5 Tweezer Top**

Two consecutive candles with matching or near-matching highs (within 0.1% tolerance), forming a horizontal
resistance level at the top of an uptrend. The first candle is typically bullish and the second is bearish,
confirming the rejection at the same price level.

|Parameter|Rule|
|---|---|
|Trend Context|Must occur at the top of an uptrend|
|Matching Highs|High of C1 and C2 within 0.1% of each other|
|Candle Colors|C1: Green (bullish), C2: Red (bearish) — preferred but not mandatory|
|Entry|Breakdown below the lower of the two candle lows|
|Stop-Loss|Above the matching high level + buffer|
|Exit|Maximum 3 candles|
|Direction|Short / Sell signal|


#### **11.6 Tweezer Bottom**

The bullish counterpart — two consecutive candles with matching lows at the bottom of a downtrend. The
matching lows form a support level, and a breakout above confirms the reversal.


Indian Equity (NSE/BSE) Page 17 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

|Parameter|Rule|
|---|---|
|Trend Context|Must occur at the bottom of a downtrend|
|Matching Lows|Low of C1 and C2 within 0.1% of each other|
|Candle Colors|C1: Red, C2: Green — preferred|
|Entry|Breakout above the higher of the two candle highs|
|Stop-Loss|Below the matching low level - buffer|
|Exit|Maximum 3 candles|
|Direction|Buy / Long signal|


#### **11.7 Bullish Harami**

A small green candle whose body is completely contained within the body of the preceding large red candle.
The word 'Harami' means pregnant in Japanese — the large candle 'contains' the small one. It signals that
selling pressure is weakening and a bullish reversal may follow.

|Parameter|Rule|
|---|---|
|Trend Context|Must occur in a downtrend|
|Candle 1|Large red (bearish) candle|
|Candle 2|Small green (bullish) candle, body fully within C1 body|
|Entry|Next candle closes above C2 high (confirmation)|
|Stop-Loss|Below C1 low|
|Exit|Maximum 4 candles after entry|


#### **11.8 Bearish Harami**

The bearish counterpart — a small red candle contained within the body of a preceding large green candle,
occurring at the top of an uptrend.

|Parameter|Rule|
|---|---|
|Trend Context|Must occur in an uptrend|
|Candle 1|Large green (bullish) candle|
|Candle 2|Small red (bearish) candle, body fully within C1 body|
|Entry|Next candle closes below C2 low (confirmation)|
|Stop-Loss|Above C1 high|
|Exit|Maximum 4 candles after entry|
|Direction|Short / Sell signal|



Indian Equity (NSE/BSE) Page 18 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **12. Triple-Candle Patterns**

#### **12.1 Morning Star (LOCKED)**

The Morning Star is a three-candle bullish reversal pattern and one of the most reliable formations in the
system. Its logic is LOCKED — no modifications permitted without full re-validation.

|Parameter|Rule|
|---|---|
|Candle 1|Strong Red (bearish) candle — confirms existing downtrend|
|Candle 2|Doji (any valid Doji type per Section 10.1 rules) — shows indecision|
|Candle 3|Strong Green (bullish) candle — confirms reversal direction|
|Entry|At the LAST MOMENT of Doji (C2) close — NOT after C3 forms|
|Stop-Loss|Below Doji wick (lowest point of C2) + buffer|
|Exit — 5m/15m|Maximum 4 candles after entry|
|Exit — 1H|Maximum 2 candles after entry|
|Validation|C3 must close above C1's midpoint for pattern to be confirmed|
|Volume|C3 volume should exceed C1 volume for highest confidence|



_**Note:**_ _LOCKED: This pattern's rules are finalized and must not be modified in code without written approval._

#### **12.2 Evening Star**

The bearish counterpart of the Morning Star. Three candles: strong green, followed by a Doji at the top,
followed by a strong red candle that closes below the first candle's midpoint.

|Parameter|Rule|
|---|---|
|Candle 1|Strong Green (bullish) candle in uptrend|
|Candle 2|Doji — indecision at the top|
|Candle 3|Strong Red (bearish) candle — C3 must close below C1's midpoint|
|Entry|At C2 (Doji) close — same timing as Morning Star|
|Stop-Loss|Above Doji wick (highest point of C2) + buffer|
|Exit — 5m/15m|Maximum 4 candles|
|Exit — 1H|Maximum 2 candles|
|Direction|Short / Sell signal|


#### **12.3 Three White Soldiers**


Indian Equity (NSE/BSE) Page 19 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL


Three consecutive strong bullish (green) candles, each closing progressively higher. Each candle opens within
or near the body of the previous candle and closes at or near its high. This pattern signals strong, sustained
buying pressure and a high-confidence bullish continuation or reversal.

|Parameter|Rule|
|---|---|
|Trend Context|Occurs after a downtrend or at support — signals reversal|
|Each Candle|Strong green body, minimal upper wick (<15% of body)|
|Progressive Closes|Each candle's close must be higher than the previous candle's close|
|Opening Position|Each candle opens within the prior candle's body (not a gap)|
|Entry|At the third candle's close|
|Stop-Loss|Below the first candle's low|
|Exit|Maximum 3 candles after entry|
|Volume|Increasing volume across the three candles preferred|


#### **12.4 Three Black Crows**

The bearish counterpart of Three White Soldiers. Three consecutive strong bearish (red) candles, each closing
progressively lower. Signals strong selling pressure.

|Parameter|Rule|
|---|---|
|Trend Context|Occurs after an uptrend or at resistance — signals reversal|
|Each Candle|Strong red body, minimal lower wick (<15% of body)|
|Progressive Closes|Each candle's close lower than the previous|
|Entry|At the third candle's close|
|Stop-Loss|Above the first candle's high|
|Exit|Maximum 3 candles after entry|
|Direction|Short / Sell signal|


#### **12.5 Three Inside Up / Three Inside Down**

These are three-candle confirmation patterns that combine the Harami with a breakout candle. Three Inside
Up: Large red candle, followed by a small green candle inside it (Harami), followed by a green candle that
closes above the first candle's high — confirming bullish reversal. Three Inside Down is the bearish mirror.

|Variant|C1|C2|C3|Entry|SL|
|---|---|---|---|---|---|
|Three Inside Up|Large red|Small green inside C1|Green, closes > C1 high|C3 close|Below C1 low|
|Three Inside Down|Large green|Small red inside C1|Red, closes < C1 low|C3 close|Above C1 high|



Indian Equity (NSE/BSE) Page 20 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

#### **12.6 Abandoned Baby**

A rare but powerful three-candle reversal pattern. It consists of a strong trend candle, followed by a Doji that
GAPS away from the first candle (the Doji's entire range does not overlap with the first candle), followed by a
strong candle in the opposite direction that also gaps away from the Doji.

|Parameter|Bullish Abandoned Baby|Bearish Abandoned Baby|
|---|---|---|
|Candle 1|Strong red candle|Strong green candle|
|Candle 2|Doji that gaps DOWN from C1|Doji that gaps UP from C1|
|Candle 3|Strong green candle, gaps UP from C2|Strong red candle, gaps DOWN from C2|
|Entry|C3 close|C3 close|
|Stop-Loss|Below C2 low|Above C2 high|
|Confidence|Very high (+15 bonus) — rare pattern|Very high (+15 bonus)|



_**Note:**_ _Gap detection in Indian markets: For intraday timeframes (5m, 15m), gaps are defined as price differences >_
_0.3% between consecutive candle close and next open. For 1H timeframe, a gap > 0.5% is required._

#### **12.7 Rising Three Methods / Falling Three Methods**

These are five-candle continuation patterns (listed here for completeness despite having more than three core
candles). A large trend candle, followed by three small counter-trend candles that stay within the first candle's
range, followed by a final large candle in the original trend direction.

|Variant|Structure|Entry|SL|Signal|
|---|---|---|---|---|
|Rising ThreeLarg|e green, 3 small reds inside range, large g|reen<br>C5 close|Below C1 low|Bullish continuation|
|Falling ThreeLar|ge red, 3 small greens inside range, large|redC5 close|Above C1 high|Bearish continuation|



Indian Equity (NSE/BSE) Page 21 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **13. Special Candlestick Setups**

#### **13.1 Fake Breakout & Reversal**

This pattern detects false breakouts at key levels. The setup involves a breakout wick (a candle that
temporarily breaks above resistance or below support) followed immediately by a Doji candle. If the Doji's wick
then breaks the fake breakout wick in the opposite direction, it confirms a reversal.

|Parameter|Rule|
|---|---|
|Detection|Breakout wick followed by Doji within 1-2 candles|
|Reversal Confirmation|Doji wick breaks the fake breakout wick in opposite direction|
|Entry|At Doji body close|
|Stop-Loss|At Doji wick (the extreme of the reversal)|
|Confidence|High when occurring at established S/R zones (+10 bonus)|


#### **13.2 Support & Resistance Zone Detection**

The system identifies support and resistance zones using high-volume price areas. Zones where significant
volume was traded in the past act as psychological barriers. Patterns forming at these zones receive the
highest confidence scores because they represent areas where institutional participants have shown interest.


    - S/R zones are calculated using volume-weighted price clusters from the last 50 candles

    - A zone is defined as a price range (not a single level) — typically 0.2-0.5% band

    - Pattern at S/R zone: confidence +10

    - Pattern against S/R zone trend: confidence -15

    - S/R zones are dynamically recalculated as new candles form


Indian Equity (NSE/BSE) Page 22 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **14. Classic Chart Patterns — Reversal**


Classic chart patterns are multi-candle formations that develop over a longer period than candlestick patterns.
They represent broader market structure shifts and provide high-probability trade setups when combined with
volume confirmation and technical indicators. All classic patterns require a minimum number of candles to
form and must be validated against the confidence scoring engine.

#### **14.1 Head & Shoulders**

One of the most reliable bearish reversal patterns. It forms after an uptrend and consists of three peaks: a left
shoulder (moderate high), a head (highest point), and a right shoulder (moderate high similar to left shoulder).
The neckline connects the two troughs between the shoulders and the head.

|Parameter|Rule|
|---|---|
|Trend Context|Must form after a confirmed uptrend|
|Left Shoulder|Price rallies to a peak, then pulls back|
|Head|Price rallies higher than left shoulder, then pulls back to form higher peak|
|Right Shoulder<br>Pric|e rallies again but fails to reach the head level, pullback forms similar height to left shou|
|Neckline|Horizontal or slightly sloping line connecting the two troughs|
|Volume Profile<br>Vo|lume typically decreases from left shoulder to right shoulder — confirms weakening buyi|
|Entry Trigger|Price breaks below the neckline with above-average volume|
|Stop-Loss|Above the right shoulder's high|
|Target|Neckline level minus (Head high - Neckline level) = projected downward move|
|Minimum Formation|At least 20 candles on the selected timeframe|
|Direction|Short / Sell signal|


#### **14.2 Inverse Head & Shoulders**

The bullish counterpart. Forms at the bottom of a downtrend with three troughs: left shoulder, head (lowest
point), and right shoulder. A breakout above the neckline confirms the bullish reversal.

|Parameter|Rule|
|---|---|
|Trend Context|Must form after a confirmed downtrend|
|Structure|Three troughs — head is the lowest, shoulders are similar height|
|Entry Trigger|Price breaks above the neckline with volume confirmation|
|Stop-Loss|Below the right shoulder's low|
|Target|Neckline level plus (Neckline - Head low) = projected upward move|
|Direction|Buy / Long signal|



Indian Equity (NSE/BSE) Page 23 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

#### **14.3 Double Top**

A bearish reversal pattern forming an 'M' shape. Price reaches a resistance level twice but fails to break
through both times, indicating weakening buying pressure. The pattern is confirmed when price breaks below
the support level (neckline) formed by the trough between the two peaks.

|Parameter|Rule|
|---|---|
|Peak Tolerance|Two peaks within 1-2% of each other in price|
|Trough (Neckline)|The low point between the two peaks|
|Entry Trigger|Price breaks below the neckline with volume|
|Stop-Loss|Above the higher of the two peaks|
|Target|Neckline minus (Peak - Neckline) = projected move|
|Minimum Separation|At least 10 candles between the two peaks|
|Direction|Short / Sell signal|


#### **14.4 Double Bottom**

The bullish counterpart forming a 'W' shape. Price reaches a support level twice, each time bouncing back up.
Confirmed when price breaks above the resistance level (neckline) formed by the peak between the two
troughs.

|Parameter|Rule|
|---|---|
|Trough Tolerance|Two lows within 1-2% of each other|
|Peak (Neckline)|The high point between the two troughs|
|Entry Trigger|Price breaks above the neckline with volume|
|Stop-Loss|Below the lower of the two troughs|
|Target|Neckline plus (Neckline - Trough) = projected move|
|Minimum Separation|At least 10 candles between the two troughs|
|Direction|Buy / Long signal|


#### **14.5 Triple Top**

Similar to Double Top but with three peaks at roughly the same resistance level. Three failed attempts to break
resistance confirm strong selling pressure. The pattern is more reliable than a Double Top due to the
additional confirmation.

|Parameter|Rule|
|---|---|
|Peaks|Three peaks within 1-2% tolerance of each other|
|Entry Trigger|Break below support line connecting the two troughs|
|Stop-Loss|Above the highest peak|



Indian Equity (NSE/BSE) Page 24 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

|Parameter|Rule|
|---|---|
|Target|Support level minus pattern height|
|Direction|Short / Sell signal|
|Confidence|Higher than Double Top (+5 bonus)|


#### **14.6 Triple Bottom**

The bullish counterpart — three troughs at roughly the same support level, followed by a breakout above
resistance.

|Parameter|Rule|
|---|---|
|Troughs|Three lows within 1-2% tolerance|
|Entry Trigger|Break above resistance line connecting the two peaks|
|Stop-Loss|Below the lowest trough|
|Target|Resistance level plus pattern height|
|Direction|Buy / Long signal|


#### **14.7 Rounding Top**

A gradual, dome-shaped formation at the top of an uptrend, resembling an inverted 'U'. Unlike sharp reversal
patterns, the rounding top indicates a slow, gradual shift in sentiment from bullish to bearish. It typically forms
over many candles.

|Parameter|Rule|
|---|---|
|Formation|Gradually curving highs forming an inverted U shape|
|Minimum Candles|At least 30 candles to form the rounding structure|
|Entry Trigger|Price breaks below the support level (left edge of the dome)|
|Stop-Loss|Above the dome's peak|
|Target|Height of the dome projected downward from breakout|
|Volume|Volume typically decreases as the dome forms, then increases on breakdown|


#### **14.8 Rounding Bottom**

The bullish counterpart — a gradual 'U'-shaped formation at the bottom of a downtrend, indicating slow
accumulation and a transition from bearish to bullish sentiment.

|Parameter|Rule|
|---|---|
|Formation|Gradually curving lows forming a U shape|
|Entry Trigger|Price breaks above the resistance level (left edge of the U)|



Indian Equity (NSE/BSE) Page 25 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

|Parameter|Rule|
|---|---|
|Stop-Loss|Below the U's lowest point|
|Target|Height of the U projected upward from breakout|
|Direction|Buy / Long signal|



Indian Equity (NSE/BSE) Page 26 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **15. Classic Chart Patterns — Continuation**


Continuation patterns indicate a temporary pause or consolidation within a prevailing trend, after which the
trend is expected to resume in the same direction. These patterns offer excellent risk/reward setups because
the stop-loss can be placed tightly around the consolidation zone.

#### **15.1 Bull Flag**

Formed after a sharp upward price move (the 'pole'), followed by a small rectangular or slightly
downward-sloping consolidation channel (the 'flag'). The pattern completes when price breaks out above the
flag's upper boundary, continuing the uptrend.

|Parameter|Rule|
|---|---|
|Pole|A sharp, strong upward move (minimum 2% on the selected timeframe)|
|Flag|Slight downward or sideways consolidation channel (3-10 candles)|
|Volume|Volume decreases during flag formation, spikes on breakout|
|Entry Trigger|Price breaks above the flag's upper trendline with volume|
|Stop-Loss|Below the flag's lowest point|
|Target|Height of the pole projected from the breakout point|
|Direction|Buy / Long signal (trend continuation)|


#### **15.2 Bear Flag**

The bearish counterpart — forms after a sharp downward move (pole), followed by a slight upward or
sideways consolidation (flag). Breakout below the flag continues the downtrend.

|Parameter|Rule|
|---|---|
|Pole|Sharp downward move (minimum 2%)|
|Flag|Slight upward or sideways channel (3-10 candles)|
|Entry Trigger|Price breaks below the flag's lower trendline|
|Stop-Loss|Above the flag's highest point|
|Target|Height of the pole projected downward from breakout|
|Direction|Short / Sell signal|


#### **15.3 Bull Pennant**

Similar to a Bull Flag, but the consolidation forms a small symmetrical triangle (converging trendlines) instead
of a parallel channel. The converging lines indicate decreasing volatility before a breakout.


Indian Equity (NSE/BSE) Page 27 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

|Parameter|Rule|
|---|---|
|Pole|Sharp upward move preceding the pennant|
|Pennant|Small symmetrical triangle (converging highs and lows), 3-8 candles|
|Entry Trigger|Price breaks above the pennant's upper trendline|
|Stop-Loss|Below the pennant's lowest point|
|Target|Pole height projected from breakout point|


#### **15.4 Bear Pennant**

Bearish counterpart — sharp downward pole followed by a small symmetrical triangle consolidation. Breakout
below the pennant continues the downtrend.

#### **15.5 Ascending Triangle**

Formed by a horizontal resistance line (flat highs) and a rising support line (higher lows). The rising lows
indicate increasing buying pressure. When price breaks above the horizontal resistance, it typically signals a
bullish continuation.

|Parameter|Rule|
|---|---|
|Resistance|Flat horizontal line connecting at least 2 equal highs|
|Support|Ascending line connecting at least 2 higher lows|
|Minimum Formation|At least 10 candles (2 touches each on resistance and support)|
|Volume|Volume decreases during formation, spikes on breakout|
|Entry Trigger|Price closes above horizontal resistance with above-average volume|
|Stop-Loss|Below the most recent higher low within the triangle|
|Target|Triangle height (resistance - lowest low) projected from breakout|
|Direction|Usually bullish (but watch for false breakouts)|


#### **15.6 Descending Triangle**

The bearish counterpart — horizontal support (flat lows) and descending resistance (lower highs). Breakout
below the horizontal support signals bearish continuation.

|Parameter|Rule|
|---|---|
|Support|Flat horizontal line connecting at least 2 equal lows|
|Resistance|Descending line connecting at least 2 lower highs|
|Entry Trigger|Price closes below horizontal support with volume|
|Stop-Loss|Above the most recent lower high within the triangle|



Indian Equity (NSE/BSE) Page 28 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

|Parameter|Rule|
|---|---|
|Target|Triangle height projected downward from breakdown point|
|Direction|Usually bearish|


#### **15.7 Symmetrical Triangle**

Converging trendlines with lower highs and higher lows. This is a bilateral pattern — the breakout can go in
either direction. The system waits for a confirmed breakout with volume before taking a directional trade. If
price breaks upward with volume, it is a long signal; if downward, a short signal.

|Parameter|Rule|
|---|---|
|Upper Line|Descending trendline connecting lower highs|
|Lower Line|Ascending trendline connecting higher lows|
|Breakout Rule|Trade in the direction of the breakout — bilateral pattern|
|Entry Trigger|Price closes outside the triangle with above-average volume|
|Stop-Loss|On the opposite side of the breakout, inside the triangle|
|Target|Triangle height projected from breakout point|
|Timing|Breakout should occur within the first 75% of the triangle's length|


#### **15.8 Rising Wedge**

Both support and resistance lines slope upward but converge, with higher highs and higher lows but
decreasing momentum. Despite the upward slope, this is a bearish reversal pattern — the convergence
indicates weakening buying pressure and an imminent breakdown.

|Parameter|Rule|
|---|---|
|Lines|Both trendlines slope upward but converge|
|Momentum|Each successive high shows smaller gains — momentum weakening|
|Volume|Volume decreases as the wedge progresses|
|Entry Trigger|Price breaks below the lower (support) trendline|
|Stop-Loss|Above the most recent high within the wedge|
|Target|Height of the wedge base projected downward from breakdown|
|Direction|Short / Sell signal (bearish despite upward slope)|


#### **15.9 Falling Wedge**

The bullish counterpart — both lines slope downward but converge. Lower highs and lower lows with
decreasing selling momentum. Breakout above the upper trendline signals bullish reversal.


Indian Equity (NSE/BSE) Page 29 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

|Parameter|Rule|
|---|---|
|Lines|Both trendlines slope downward but converge|
|Entry Trigger|Price breaks above the upper (resistance) trendline|
|Stop-Loss|Below the most recent low within the wedge|
|Target|Height of the wedge base projected upward from breakout|
|Direction|Buy / Long signal (bullish despite downward slope)|



Indian Equity (NSE/BSE) Page 30 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **16. Classic Chart Patterns — Breakout**

#### **16.1 Cup & Handle**

A bullish continuation pattern resembling a tea cup. The 'cup' is a rounded U-shaped bottom, and the 'handle'
is a small downward consolidation before the breakout. It indicates a period of consolidation followed by a
strong continuation of the uptrend.

|Parameter|Rule|
|---|---|
|Cup Shape|Rounded U-shape (NOT a sharp V-shape) — gradual stabilization|
|Cup Depth|Should not retrace more than 50-60% of the prior uptrend|
|Handle|Slight downward or sideways consolidation near the cup's resistance level|
|Handle Depth|Should not exceed 50% of the cup's depth|
|Volume|Decreases in handle, sharp increase on breakout|
|Entry Trigger|Price breaks above the handle's resistance (cup rim level) with volume|
|Stop-Loss|Below the handle's lowest point|
|Target|Cup depth projected upward from the breakout point|
|Risk/Reward|Typically 2.5:1 or better|
|Minimum Formation|Cup: 15-50 candles, Handle: 3-10 candles|


#### **16.2 Inverse Cup & Handle**

The bearish counterpart — an inverted U-shaped dome followed by a small upward handle. Breakout below
the handle confirms a bearish continuation. The target is the cup depth projected downward.

|Parameter|Rule|
|---|---|
|Shape|Inverted U (dome) followed by slight upward handle|
|Entry Trigger|Price breaks below the handle's support|
|Stop-Loss|Above the handle's high|
|Target|Cup depth projected downward|
|Direction|Short / Sell signal|


#### **16.3 Broadening Formation (Megaphone)**

Also called a Megaphone pattern. Unlike triangles where trendlines converge, the broadening formation has
diverging trendlines — higher highs and lower lows, creating an expanding range. This pattern indicates
increasing volatility and uncertainty. The system trades the breakout from the formation.


Indian Equity (NSE/BSE) Page 31 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

|Parameter|Rule|
|---|---|
|Structure|At least 2 higher highs and 2 lower lows with diverging trendlines|
|Entry Trigger|Price breaks decisively outside the formation with volume|
|Stop-Loss|Inside the formation at the opposite boundary|
|Target|Width of the formation at breakout point projected in breakout direction|
|Caution|Higher risk pattern — false breakouts more common, reduce position size by 30%|


#### **16.4 Channel Patterns (Rising / Falling)**

Channels are formed by two parallel trendlines containing price action. A rising channel has upward-sloping
parallel lines; a falling channel has downward-sloping parallel lines. The system can trade both within the
channel (bouncing between boundaries) and on channel breakouts.

|Parameter|Rising Channel|Falling Channel|
|---|---|---|
|Trendlines|Two parallel upward-sloping lines|Two parallel downward-sloping lines|
|Channel Trade|Buy at lower boundary, sell at upper|Sell at upper boundary, buy at lower|
|Breakout Trade (Up)|Break above upper line — strong bullish|Break above upper line — bullish reversal|
|Breakout Trade (Down)|Break below lower line — bearish reversal|Break below lower line — strong bearish|
|SL for Channel Trade|Just outside the boundary traded from|Just outside the boundary traded from|
|Target|Opposite boundary of the channel<br>O|pposite boundary or channel width projectio|



Indian Equity (NSE/BSE) Page 32 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **17. Indian Market (NSE/BSE) Specific Considerations**

#### **17.1 Trading Hours & Sessions**

NSE and BSE operate Monday through Friday (excluding exchange holidays). Pre-open session: 9:00-9:15
AM IST. Regular trading: 9:15 AM - 3:30 PM IST. Post-closing session: 3:40-4:00 PM IST. The algo system
restricts all activity to the regular trading session, with new trade initiation stopping 30 minutes before market
close.

#### **17.2 Lot Sizes & Tick Sizes**

For equity cash segment, the minimum quantity is 1 share and tick size is INR 0.05. For F&O; segment, lot
sizes vary by instrument and are defined by the exchange. The system loads the latest lot size master from the
broker API at the start of each trading day.

#### **17.3 Circuit Limits**

Indian exchanges have circuit limits (price bands) for individual stocks — typically 2%, 5%, 10%, or 20% from
the previous close. If a stock hits its circuit limit, trading in that stock is halted temporarily. The system must
detect circuit filter activation and avoid placing orders on circuit-frozen stocks.

#### **17.4 Gap Behavior in Indian Markets**

Overnight gaps are common due to global market movements during Indian market off-hours. The system
handles gaps by: (1) Not initiating gap-based trades in the first 15 minutes (9:15-9:30 AM) to allow the opening
volatility to settle, (2) Adjusting SL levels for existing positions that gap against the trade direction, (3) Using
the pre-open session data to estimate potential gap direction.

#### **17.5 STT, Brokerage & Transaction Costs**

The system factors in all transaction costs when calculating net P&L; and position sizing. Costs include:
Securities Transaction Tax (STT), exchange transaction charges, GST, SEBI turnover fees, stamp duty, and
broker commission (flat per-order model). These costs are configurable and updated in the system settings.


Indian Equity (NSE/BSE) Page 33 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **18. SEBI Algo Trading Regulatory Compliance**


As of October 2025, SEBI has implemented a comprehensive framework for retail algorithmic trading in India.
This system MUST comply with all applicable regulations. The following outlines the key compliance
requirements.

#### **18.1 API Access Requirements**

|Requirement|Detail|Implementation|
|---|---|---|
|Static IP<br>All AP|I orders must originate from whitelisted static|IP(**s**)<br>Sy tem hosted on Indian VPS with static IP|
|API Key<br>B|roker-specific, client-specific API key require<br>Store|d<br>d encrypted in database, rotated per broker p|
|2FA AuthenticationMan|datory two-factor authentication for API sessi|ons<br>TOTP-based 2FA at session start|
|Daily Session LogoutAPI|sessions must terminate before next trading|day<br>Auto-logout at 11:59 PM IST daily|
|OAuth<br>O|pen APIs disallowed, only whitelisted API key|s<br>No open API endpoints exposed|


#### **18.2 Order Rate Limits**

SEBI mandates a maximum of 10 orders per second (OPS) per exchange for retail algo traders. Below this
threshold, algo registration with the exchange is not required. If the system needs to exceed 10 OPS, the algo
must be formally registered with the exchange through the broker.


    - Current system design: maximum 3-5 OPS (well within the 10 OPS limit)

    - OPS counter implemented at the system level to prevent accidental breaches

    - If OPS approaches 8, the system throttles order placement and logs a warning

#### **18.3 Audit Trail**

All API activity must be logged and retained for a minimum of 5 years. The audit trail must include: client
identification, API key used, static IP address, timestamp, order details, algo ID (if registered), and all
modifications or cancellations. The PostgreSQL database is configured to retain all records with archival
policies compliant with this requirement.

#### **18.4 Kill Switch Requirement**

SEBI and exchanges require all algo trading systems to have a 'kill switch' mechanism that can instantly
disable all automated trading and square off open positions. This is implemented as described in Chapter 5
and is accessible via both the web dashboard and an emergency Telegram command.

#### **18.5 Algo Registration (If Required)**

If the system exceeds 10 OPS or if the algo is provided as a service (algo provider model), the algo must be
registered with the exchange. Registration requires disclosure of the algo's logic (White Box) or, for Black Box
algos, a SEBI Research Analyst license. The current system is designed for personal use under the 10 OPS
threshold and does not require registration.

#### **18.6 Hosting Requirements**


Indian Equity (NSE/BSE) Page 34 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL


All retail algo systems must be hosted on Indian servers. Cloud providers such as AWS Mumbai, Google
Cloud Mumbai, Azure Central India, or dedicated Indian data center providers (CtrlS, Netmagic, Tata
Communications) are acceptable. The hosting must provide a static IP address that is whitelisted with the
broker.


Indian Equity (NSE/BSE) Page 35 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **19. Broker API Integration**

#### **19.1 Zerodha Kite Connect**

|Feature|Detail|
|---|---|
|API Type|RESTful HTTP API + WebSocket for streaming|
|Authentication|OAuth 2.0 with TOTP-based 2FA|
|Order Types|Market, Limit, SL, SL-M, AMO|
|Data Feeds|Real-time tick data via WebSocket, historical OHLCV candles|
|Historical Data|Available for all timeframes, API cost: INR 500/month (data APIs)|
|Rate Limits|As per SEBI framework — 10 OPS per exchange|
|Segments|NSE Equity, NSE F&O, BSE Equity, BSE F&O, MCX|
|SDK|Python (kiteconnect package), Node.js, Go, Java|
|Order Placement API|Free (since March 2025)|


#### **19.2 Angel One SmartAPI**

|Feature|Detail|
|---|---|
|API Type|RESTful HTTP API + WebSocket|
|Authentication|Session-based with TOTP 2FA|
|Cost|Free for all customers|
|Rate Limit|Up to 20 orders per second (broker limit)|
|Historical Data|Free, up to 8000 candles per request, NSE Equity and derivatives|
|Segments|NSE Equity, NSE F&O, BSE, BSE-BFO, MCX, CDS|
|SDK|Python, Java, Node.js, .NET, Go|
|Index Data|Real-time OHLC for 120+ indices (NSE, BSE, MCX)|


#### **19.3 Multi-Broker Failover**

The system supports integration with both Zerodha and Angel One simultaneously. The primary broker is used
for all order execution. If the primary broker API fails or becomes unresponsive for more than 10 seconds, the
system can failover to the secondary broker for: (1) Squaring off open positions, (2) Checking position status,
(3) Placing emergency orders. Regular new trade initiation is paused until the primary broker is restored.


Indian Equity (NSE/BSE) Page 36 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **20. Indicator Configuration Reference**

|Indicator|Parameters|Purpose in System|
|---|---|---|
|EMA 20|Period: 20|Short-term trend direction, confidence scoring|
|EMA 50|Period: 50|Medium-term trend, trend context for patterns|
|RSI 14|Period: 14, Overbought: 70, Oversold: 30 M|omentum, confidence scoring, divergence detectio|
|MACD|Fast: 12, Slow: 26, Signal: 9<br>T|rend strength, confidence scoring, crossover signa|
|ATR 14|Period: 14<br>V|olatility-based SL buffer, position sizing adjustmen|
|Volume SMA 20|Period: 20|Volume confirmation for patterns, noise filtering|
|VWAP|Session-based (reset daily)|Intraday bias (above VWAP = bullish context)|



_**Note:**_ _All indicator parameters are configurable through the system settings. The defaults listed above have been_
_validated through backtesting. Changes to indicator parameters require backtesting re-validation before deployment_
_to the live system._


Indian Equity (NSE/BSE) Page 37 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **21. Pattern Confidence Matrix**


The following matrix shows the base confidence modifier for each pattern. This modifier is added to the
technical indicator confidence score (from Chapter 3) to arrive at the final trade confidence. Patterns with
higher base modifiers are considered more reliable based on historical statistical performance.

|Pattern|Type|Base Modifier|Reliability|Best Timeframe|
|---|---|---|---|---|
|Morning Star|Candlestick|+12|Very High|All|
|Evening Star|Candlestick|+12|Very High|All|
|Bullish Engulfing|Candlestick|+10|High|15m, 1H|
|Bearish Engulfing|Candlestick|+10|High|15m, 1H|
|Hammer|Candlestick|+8|High|All|
|Hanging Man|Candlestick|+7|Moderate-High|15m, 1H|
|Shooting Star|Candlestick|+7|Moderate-High|15m, 1H|
|Three White Soldiers|Candlestick|+11|Very High|15m, 1H|
|Three Black Crows|Candlestick|+11|Very High|15m, 1H|
|Marubozu|Candlestick|+6|Moderate|5m, 15m|
|Piercing Line|Candlestick|+7|Moderate-High|15m, 1H|
|Dark Cloud Cover|Candlestick|+7|Moderate-High|15m, 1H|
|Harami (Bull/Bear)|Candlestick|+5|Moderate|15m, 1H|
|Tweezer Top/Bottom|Candlestick|+6|Moderate|All|
|Abandoned Baby|Candlestick|+15|Very High (Rare)|1H|
|Head & Shoulders|Chart|+14|Very High|1H|
|Inverse H&S|Chart|+14|Very High|1H|
|Double Top/Bottom|Chart|+11|High|15m, 1H|
|Triple Top/Bottom|Chart|+13|Very High|1H|
|Cup & Handle|Chart|+12|Very High|1H|
|Bull/Bear Flag|Chart|+9|High|15m, 1H|
|Ascending Triangle|Chart|+10|High|15m, 1H|
|Descending Triangle|Chart|+10|High|15m, 1H|
|Symmetrical Triangle|Chart|+7|Moderate-High|15m, 1H|
|Rising Wedge|Chart|+8|High|1H|
|Falling Wedge|Chart|+9|High|1H|
|Broadening Formation|Chart|+5|Moderate (Risky)|1H|



Indian Equity (NSE/BSE) Page 38 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

|Pattern|Type|Base Modifier|Reliability|Best Timeframe|
|---|---|---|---|---|
|Fake Breakout Reversal|Special|+10|High|All|



Indian Equity (NSE/BSE) Page 39 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **22. System Deployment Architecture**

#### **22.1 Production Environment**

|Component|Specification|
|---|---|
|Server|Indian cloud VPS (AWS Mumbai / DigitalOcean Bangalore / Hostinger India)|
|Static IP|Dedicated static IP whitelisted with broker(s) — SEBI mandatory|
|OS|Ubuntu 22.04 LTS|
|Python|3.11+ with virtual environment|
|Database|PostgreSQL 15 with automated daily backups|
|Process Manager|Systemd service + Supervisor for watchdog|
|Monitoring|Prometheus + Grafana for system health metrics|
|Uptime|99.9% target with auto-restart on failure|
|Backup|Database: daily automated backup to S3-compatible storage|
|Security|SSH key-only access, UFW firewall, fail2ban, encrypted credentials|


#### **22.2 System Flow**

The system operates in a continuous loop during market hours: (1) Fetch latest candle data via WebSocket,
(2) On candle close, run pattern detection across all timeframes, (3) For each detected pattern, calculate
confidence score, (4) Apply risk validation (daily loss limit, position limits), (5) If all checks pass, execute the
trade via broker API, (6) Set SL order immediately after entry, (7) Monitor active trades for trailing SL,
time-based exit, and confidence decay, (8) Log everything to PostgreSQL and send alerts.


Indian Equity (NSE/BSE) Page 40 Generated: 17 Feb 2026


Algo Trading System — Complete Specification Document CONFIDENTIAL

## **23. Glossary**

|Term|Definition|
|---|---|
|OHLCV|Open, High, Low, Close, Volume — the five data points of a candle|
|EMA|Exponential Moving Average — trend indicator giving more weight to recent prices|
|RSI|Relative Strength Index — momentum oscillator (0-100 scale)|
|MACD|Moving Average Convergence Divergence — trend and momentum indicator|
|ATR|Average True Range — measures volatility over a period|
|VWAP|Volume-Weighted Average Price — intraday benchmark price|
|SL|Stop-Loss — a protective order to limit maximum loss on a trade|
|OPS|Orders Per Second — SEBI rate limit metric|
|2FA|Two-Factor Authentication — SEBI-mandated security requirement|
|SEBI|Securities and Exchange Board of India — market regulator|
|NSE|National Stock Exchange of India|
|BSE|Bombay Stock Exchange|
|STT|Securities Transaction Tax — government tax on share transactions|
|SL-M|Stop-Loss Market order — triggers a market order when SL price is hit|
|AMO|After Market Order — order placed outside market hours for next session|
|Neckline|The support/resistance line in Head & Shoulders and Double Top/Bottom patterns|
|Pole|The sharp price move preceding a Flag or Pennant pattern|
|Engulf|When one candle's range completely contains the previous candle's range|
|Doji|A candle with nearly equal open and close — signals indecision|
|Trailing SL|A stop-loss that moves in the direction of profit to lock in gains|
|Kill Switch|Emergency mechanism to halt all trading and square off positions|
|White Box Algo|Algorithm with fully transparent, disclosed logic — SEBI classification|
|Black Box Algo|Algorithm with proprietary, non-disclosed logic — requires RA license|


#### **— End of Document —**

This document is version-controlled and maintained by the development team. Any modifications to pattern
rules, risk parameters, or system architecture require documentation updates and backtesting re-validation
before deployment. All locked patterns (Morning Star) require written client approval before modification.


Indian Equity (NSE/BSE) Page 41 Generated: 17 Feb 2026


