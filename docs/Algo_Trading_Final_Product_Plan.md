# **ALGO TRADING SYSTEM**

**Final Product Plan & API Research Report**

Indian Equity Markets (NSE / BSE)


Version 4.0 | February 2026


Consolidated from v2.0 Specification + v3.0 Enhancements + API Research


**COMPREHENSIVE ANALYSIS**

38+ Patterns | 3 Timeframes | 6-Dimension Confidence Scoring

Order Flow | Market Regime | ORB Strategy | Dynamic Exits

FII/DII Analysis | VWAP Bands | 9/20 EMA | Partial Profits


**PRIMARY RECOMMENDATION: FYERS API v3**

**SECONDARY / FAILOVER: Zerodha Kite Connect**

**DATA SUPPLEMENT: NSE Website Scraper**


CONFIDENTIAL - For Development Team Use Only


# **TABLE OF CONTENTS**

**PART I - EXECUTIVE SUMMARY & RECOMMENDATION**

1. Executive Summary

2. Primary Broker Recommendation: FYERS API v3

3. Broker Comparison Matrix


**PART II - COMPLETE FEATURE INVENTORY**

4. System Architecture Overview

5. Multi-Timeframe Trading Logic

6. Pattern Library (38+ Patterns)

7. Confidence Scoring Engine (6-Dimension)

8. Risk Management Framework


**PART III - STRATEGIC ENHANCEMENTS**

9. Order Flow & Market Microstructure

10. Market Regime Detection

11. Dynamic Exit System

12. Opening Range Breakout (ORB) Strategy

13. Relative Strength Stock Selection

14. Partial Profit Booking

15. Event Calendar System


**PART IV - ADDITIONAL IMPROVEMENTS**

16. FII/DII Institutional Flow Analysis

17. Market Capitalization Filter

18. Enhanced EMA System (9/20 EMA)

19. VWAP Standard Deviation Bands

20. Enhanced Volume Profile Zones


**PART V - API-FEATURE MAPPING**

21. Feature-to-API Endpoint Mapping (FYERS)

22. Data Sources for Non-API Features

23. WebSocket Architecture Plan


**PART VI - DEPLOYMENT & ROADMAP**

24. Technology Stack (Final)

25. SEBI Compliance Checklist

26. Implementation Roadmap (14 Weeks)

27. Cost Analysis


# **PART I - EXECUTIVE SUMMARY & RECOMMENDATION**

## **1. Executive Summary**

This document consolidates the complete Algo Trading System specification from two source documents (v2.0
Foundation + v3.0 Enhancements), combined with extensive API research across four major Indian broker
platforms. The result is a definitive product plan with every feature mapped to specific API endpoints, data
sources, and implementation requirements.

The system is an automated intraday trading platform for Indian equity markets (NSE/BSE) that detects 38+
candlestick and chart patterns across 3 timeframes (5m, 15m, 1H), validates them through a 6-dimension
confidence scoring engine (minimum 70/100 threshold), and executes trades with comprehensive risk
management. Strategic enhancements include Order Flow analysis, Market Regime Detection, Dynamic Exits,
ORB Strategy, FII/DII tracking, VWAP bands, 9/20 EMA system, and partial profit booking.


**Key Decision: Primary Broker API**

**FYERS API v3 is recommended as the PRIMARY broker platform**, with Zerodha Kite Connect as the
SECONDARY/FAILOVER broker. This recommendation is based on comprehensive analysis across 12
evaluation criteria detailed in Section 3.

## **2. Primary Broker Recommendation: FYERS API v3**







|#|Criteria|Why FYERS Wins|
|---|---|---|
|1|API Cost|Completely FREE (Trading + Data + Historical). Zerodha charges Rs 500/month for data APIs.|
|2|Market Depth|50-level DOM via TBT WebSocket (Tick-by-Tick). Zerodha: 5 levels via API (20 on Kite UI only).|
|3|Order Flow Data|TBT feed provides every trade + order book update. Critical for Order Book Imbalance (OBI)<br>calculation - the #1 weighted feature in confidence scoring (30%).|
|4|WebSocket<br>Performance|Sub-50ms execution latency. Separate WebSocket channels for data, depth, and orders. 5,000<br>symbol subscriptions.|
|5|Historical Data|Free OHLCV candles for all timeframes. No additional subscription required.|
|6|Order Types|Market, Limit, SL, SL-M, Bracket Order (BO), Cover Order (CO), AMO - all via API.|
|7|Rate Limit|1 lakh requests/day (10x more than previous). Well within SEBI 10 OPS limit.|
|8|Python SDK|Official fyers_apiv3 package with full WebSocket support, error handling callbacks.|
|9|Segments|NSE Equity, NSE F&O;, BSE Equity, BSE F&O;, MCX, CDS.|
|10|Auth Model|OAuth + TOTP + Refresh Token (unique - avoids daily re-auth issues).|


**Critical Advantage - TBT Feed for Order Flow:** FYERS is the only broker among the four evaluated that
provides Tick-by-Tick data via WebSocket using Protobuf encoding. This is essential for the Order Flow
component (Section 9), which carries 30% weight in the enhanced confidence scoring engine. Without TBT data,
calculating Order Book Imbalance (OBI) and Volume Delta with sufficient granularity is not possible. Note: TBT is
currently available for NFO instruments; for NSECM (equity cash), standard DepthUpdate WebSocket with
5-level depth is used, which is still superior for OBI calculation.

**Refresh Token Advantage:** FYERS provides a refresh token mechanism, meaning the system does not need
daily manual re-authentication. This is critical for a fully automated trading system that must start autonomously
every morning at 9:10 AM.


## **3. Comprehensive Broker Comparison Matrix**

Four brokers were evaluated across all features required by the system. Each feature was scored on availability,
quality, and cost.

|Feature|FYERS v3|Zerodha Kite|Angel One|Dhan|
|---|---|---|---|---|
|API Cost (Trading)|FREE|FREE (Personal)|FREE|FREE|
|API Cost (Data)|FREE|Rs 500/month|FREE|Rs 499/month*|
|Historical Data Cost|FREE|Included in Rs 500|FREE|FREE (25 trades)|
|WebSocket - Live Data|Yes (5000 sym)|Yes (3000 sym)|Yes (1000 sym)|Yes (5000 sym)|
|Market Depth (API)|5 levels + TBT 50|5 levels only|5 levels only|20 + 200 levels|
|TBT / Tick-by-Tick|YES (NFO)|NO|NO|NO (event-based)|
|Order Types|All + BO + CO|All + GTT|All + GTT|All + Super Order|
|Bracket Orders (API)|YES|NO (removed)|NO|YES (Super Order)|
|Execution Latency|<50ms|~100ms|~150ms|~80ms|
|Python SDK|fyers_apiv3|kiteconnect|smartapi-python|dhanhq|
|Refresh Token|YES|NO|NO|YES (30-day token)|
|Max Symbols (WS)|5,000|3,000|1,000|5,000|
|Rate Limit (daily)|100,000|~10,000|~10,000|5,000/day orders|
|SEBI Compliant|YES|YES|YES|YES|
|Multi-Order (batch)|Yes (10 orders)|No|No|Yes|
|Option Chain API|YES|YES|YES|YES|



- Dhan Data API free if 25 F&O; trades/month, else Rs 499/month


**Final Verdict & Setup**


|Role|Broker|Purpose|
|---|---|---|
|PRIMARY|FYERS API v3|All trading, live data, historical data, order flow, WebSocket streaming|
|SECONDARY|Zerodha Kite Connect|Failover for position management, emergency square-off, backup data<br>validation|
|DATA SUPPLEMENT|NSE Website Scraper|FII/DII daily data, market cap data, corporate actions, event calendar|


# **PART II - COMPLETE FEATURE INVENTORY**

## **4. System Architecture Overview**

The system is an automated intraday trading platform for NSE/BSE. It operates during market hours (9:15 AM 3:30 PM IST), scanning from the first complete candle, stopping new trades 30 minutes before close, and
auto-squaring-off all positions by 3:20 PM IST.

|Component|Technology|Purpose|
|---|---|---|
|Backend Engine|Python 3.11+|Core trading logic, pattern detection, order management|
|Primary Broker API|FYERS API v3|Order execution, live data, historical candles, market depth|
|Secondary Broker|Zerodha Kite Connect|Failover, position management, emergency orders|
|Database|PostgreSQL 15+|Trade logs, candle data, audit trail, FII/DII data, regime logs|
|Real-Time Data|FYERS WebSocket|Live tick data, OHLCV streaming, depth updates, order updates|
|Alerts|Telegram Bot + Discord|Trade notifications, daily reports, error alerts|
|Dashboard|React.js + FastAPI|Controls, kill switch, trade history, backtesting UI|
|Hosting|Indian VPS (AWS<br>Mumbai)|Static IP, low latency, SEBI compliant|
|Backtesting|Custom Python Engine|Historical validation with frozen logic|


## **5. Multi-Timeframe Trading Logic**

Three timeframes run simultaneously with independent scanning loops but share a unified execution engine.

|Timeframe|Primary Use|Exit Window|Priority|EMA Pair|
|---|---|---|---|---|
|5 Minute|Scalping / Quick reversals|Max 4-6 candles|3 (Lowest)|9/20 EMA|
|15 Minute|Intraday swing trades|Max 4 candles|2 (Medium)|9/20 EMA|
|1 Hour|Larger moves / Trend trades|Max 2 candles|1 (Highest)|20/50 EMA|



Priority Rules: 1H > 15m > 5m. Higher-timeframe signal takes precedence. System ONLY evaluates patterns on
fully closed candles. If a higher-TF trade is active, lower-TF signals are logged but not executed (tagged
'SKIPPED - Higher TF active').

## **6. Pattern Library (38+ Patterns)**

Complete library of candlestick patterns (single, dual, triple), classic chart patterns (reversal, continuation,
breakout), special setups, and the new ORB strategy. All patterns are validated against universal rules before
confidence scoring.


|Pattern|Type|Base<br>Modifier|Reliability|Best TF|
|---|---|---|---|---|
|Morning Star (LOCKED)|Candlestick - Triple|+12|Very High|All|
|Evening Star|Candlestick - Triple|+12|Very High|All|
|Bullish/Bearish Engulfing|Candlestick - Dual|+10|High|15m, 1H|
|Hammer|Candlestick - Single|+8|High|All|
|Shooting Star|Candlestick - Single|+7|Moderate-High|15m, 1H|


|Pattern|Type|Base<br>Modifier|Reliability|Best TF|
|---|---|---|---|---|
|Three White Soldiers / Black<br>Crows|Candlestick - Triple|+11|Very High|15m, 1H|
|Abandoned Baby|Candlestick - Triple|+15|Very High (Rare)|1H|
|Head & Shoulders / Inv H&S;|Chart - Reversal|+14|Very High|1H|
|Double Top/Bottom|Chart - Reversal|+11|High|15m, 1H|
|Triple Top/Bottom|Chart - Reversal|+13|Very High|1H|
|Cup & Handle|Chart - Breakout|+12|Very High|1H|
|Bull/Bear Flag|Chart - Continuation|+9|High|15m, 1H|
|Ascending/Desc Triangle|Chart - Continuation|+10|High|15m, 1H|
|Symmetrical Triangle|Chart - Continuation|+7|Moderate-High|15m, 1H|
|Rising/Falling Wedge|Chart - Continuation|+8/+9|High|1H|
|Fake Breakout Reversal|Special|+10|High|All|
|ORB Breakout (NEW)|Strategy|+10|High|5m, 15m|
|Piercing Line / Dark Cloud|Candlestick - Dual|+7|Moderate-High|15m, 1H|
|Harami (Bull/Bear)|Candlestick - Dual|+5|Moderate|15m, 1H|
|Tweezer Top/Bottom|Candlestick - Dual|+6|Moderate|All|
|Marubozu|Candlestick - Single|+6|Moderate|5m, 15m|
|Broadening Formation|Chart - Breakout|+5|Moderate|1H|


Universal Rules Applied to All Patterns: Previous candle overlap (<50%), equal size rule (5% tolerance = NO TRADE), wick
tolerance, noise filter (<0.1% range ignored), volume confirmation (>=70% of 20-period avg required, <70% = -10 confidence,
>150% = +5 confidence).


## **7. Enhanced Confidence Scoring Engine (6-Dimension)**

The enhanced engine replaces the original binary scoring with gradient-based scoring across 6 dimensions.
Order Flow is the highest-weighted component at 30%, reflecting its superior predictive value.

















|Component|Weigh<br>t|Max<br>Points|Scoring Method|API Data Required|
|---|---|---|---|---|
|Order Flow (OBI + Vol<br>Delta)|30%|30 pts|OBI gradient: >0.3 = +15, 0.15-0.3<br>= +10, etc.|FYERS DepthUpdate<br>WebSocket + TBT Feed|
|EMA Alignment (9/20<br>or 20/50)|20%|25 pts|Gradient: Price>Fast>Slow+slope<br>= 25, descending|FYERS Historical Candles<br>API|
|RSI Momentum (14)|15%|15 pts|Sweet spot scoring: 40-65 bullish,<br>35-60 bearish|Computed from OHLCV data|
|MACD Trend|15%|15 pts|Histogram acceleration, not just<br>+/-|Computed from OHLCV data|
|S/R Zone + VWAP|10%|15 pts|Confluence detection: Vol cluster<br>+ VWAP band|FYERS OHLCV + VWAP<br>computed|
|FII/DII Bias|10%|10 pts|5-day consecutive = +10, can be<br>negative (-5)|NSE Website Scraper (daily)|


**Final Score Formula:**

Final Score = (Order Flow + EMA + RSI + MACD + S/R Zone + FII/DII) + Pattern Modifier + Market Cap Adj +
EMA Crossover Bonus + Volume Bonus. Clamped to 0-100.

|Condition|Min Score|Action|
|---|---|---|
|Normal (Large Cap)|70|Full position, execute|
|Mid Cap|75|80% position size, execute|
|Careful Mode (F&O; Expiry)|80|70% position size|
|Volatile / Reduced Mode|85|50% position size, highest-reliability patterns only|
|Below threshold|<70|NO TRADE - logged as skipped with reason|


## **8. Risk Management Framework**

|Parameter|Default|Description|Enforcement|
|---|---|---|---|
|Risk Per Trade|1% of capital|Max loss per single trade|System-level, cannot override|
|Daily Loss Limit|3% of capital|System stops trading for day|Auto square-off + RED alert|
|Per-Stock Allocation|20% of capital|Max capital to one instrument|Pre-trade validation|
|Trailing SL|80% of profit|Locks 80% of peak unrealized profit|Continuous monitoring|
|Max Open Positions|3|Max concurrent active trades|Hard limit|
|Time-Based Exit|30 min before<br>close|Force exit near market close|Auto at 3:20 PM IST|
|Partial Profit|50% at 1R|Exit 50% at 1x risk, trail remainder|Dynamic SL management|



Position Sizing: Quantity = Risk Amount / SL Distance. Example: Capital Rs 5,00,000, Risk 1% = Rs 5,000, SL Distance Rs
10/share => Quantity = 500 shares.


# **PART III - STRATEGIC ENHANCEMENTS (7 NEW** **FEATURES)**

## **9. Order Flow & Market Microstructure**

**Confidence Weight: 30% (Highest of any component)**

Order flow tells you what is ABOUT TO HAPPEN vs candlestick patterns which tell you what HAPPENED. This is
the single most impactful upgrade.


**9.1 Order Book Imbalance (OBI)**

OBI = (Buy Qty - Sell Qty) / (Buy Qty + Sell Qty). Calculated from best 5 bid/ask levels via FYERS DepthUpdate
WebSocket. Ranges from -1 (all sellers) to +1 (all buyers).

|OBI Level|Meaning|Score Impact|
|---|---|---|
|OBI > 0.3|Strong buyer dominance|+15 confidence|
|OBI 0.15 - 0.3|Moderate buyer dominance|+10 confidence|
|OBI 0 - 0.15|Slight buyer edge|+5 confidence|
|OBI -0.15 to 0|Slight seller edge|+5 (for shorts)|
|OBI < -0.3|Strong seller dominance|+15 (for shorts)|



**9.2 API Data Required for Order Flow**

**FYERS DepthUpdate WebSocket:** Subscribe to symbols with data_type='DepthUpdate'. Returns real-time
bid/ask quantities for 5 levels. For NFO instruments, TBT feed provides 50-level DOM + every trade execution.
Volume Delta is computed by tracking trades hitting ask (aggressive buyers) vs trades hitting bid (aggressive
sellers).

**Large Order Detection:** Flag when a single order book level has quantity > 5x average order size. Computed
from DepthUpdate data. Indicates institutional participation.

## **10. Market Regime Detection**

Runs every 15 minutes on Nifty 50 index data. Adapts system behavior to current market conditions.







|Regime|Detection|System Behavior|API Data|
|---|---|---|---|
|TRENDING|ADX > 25, VWAP consistency<br>> 70%|All patterns, full size, wider<br>targets|FYERS: Nifty 50 index candles (15m)|
|RANGING|ADX < 20, VWAP inconsistent|Reversal only, 75 min<br>confidence|ADX computed from candle data|
|VOLATILE|ATR > 2x average|Highest-reliability only, 50%<br>size, 85 min|ATR computed from candle data|

## **11. Dynamic Exit System**

Replaces fixed candle-count exits with market-condition-based exits.


|Priority|Exit Type|Trigger|Data Required|
|---|---|---|---|
|1|Stop Loss|Original SL hit|FYERS order SL-M / modify order API|
|2|ATR Target|Profit >= 1.5x/2x/2.5x ATR|ATR(14) from candle data|


|Priority|Exit Type|Trigger|Data Required|
|---|---|---|---|
|3|S/R Zone|Next significant S/R level|Volume profile + VWAP bands|
|4|Momentum Death|RSI extreme + vol delta flip|RSI + DepthUpdate WS|
|5|Dead Trade|<40% target at halfway|P&L; tracking from positions API|
|6|Max Time|Candle count + 2 (safety)|Timer-based|

## **12. Opening Range Breakout (ORB) Strategy**

Capture Phase (9:15-9:45 AM): Record first 30-minute high/low. After 9:45, if candle closes above ORB high =
LONG, below ORB low = SHORT. SL = opposite end of range. Target = range height projected from breakout.

**API Requirement:** FYERS historical candles API (5m resolution) for 9:15-9:45 range calculation. Live
WebSocket for real-time breakout detection. FYERS getQuotes() for Nifty direction alignment check.

## **13. Relative Strength Stock Selection**

Daily watchlist of 15-20 stocks generated at 9:10 AM. Criteria: Relative Strength vs Nifty (30 pts), Liquidity min Rs
50 Cr (15 pts), ATR% min 0.5% (15 pts), earnings filter. **API Data:** FYERS historical daily candles for 5-day RS
calculation + Nifty index data. Market cap from NSE bhav copy.

## **14. Partial Profit Booking**

At 1R profit: exit 50% of position, move SL to breakeven for remaining 50%. Remainder managed by trailing SL +
dynamic exit. **API Requirement:** FYERS modify_order() to reduce quantity + update SL price. Positions API for
real-time P&L; monitoring.

## **15. Event Calendar System**

Adjusts system behavior on high-risk days: RBI Policy (85 confidence, 50% size), F&O; Expiry (80 confidence,
70% size), Union Budget / Election Results (NO TRADE), US Fed Decision (no trades first 30 min). Stored in
PostgreSQL. Recurring events auto-populated monthly.


# **PART IV - ADDITIONAL IMPROVEMENTS**

## **16. FII/DII Institutional Flow Analysis**

FII flows drive 60-70% of large market moves on NSE. System fetches daily data from NSE website at 7 PM IST
via automated scraper, stores in PostgreSQL, analysis runs before market open next morning.

|Bias|Criteria|Confidence Impact|Data Source|
|---|---|---|---|
|BULLISH (Strong)|FII buying 5+ days consecutive|+10 for longs, -5 for shorts|NSE FII/DII report page|
|BULLISH|FII buying 3+ days, net > 5000<br>Cr|+7 for longs, -5 for shorts|CDSL daily FII data|
|BEARISH (Strong)|FII selling 5+ days consecutive|+10 for shorts, -5 for longs|NSE FII/DII report page|
|CHOPPY|FII selling + DII buying|-3 for all trades, 80% size|Combined NSE data|
|NEUTRAL|No clear trend|No adjustment|Default|



**Implementation:** Python requests library with NSE headers to scrape nseindia.com/reports/fii-dii. Alternative:
nsefin Python package provides clean DataFrame output. CDSL publishes final FII data at cdslindia.com. Both
sources should be cross-referenced.

## **17. Market Capitalization Filter**

|Category|Position Size|Slippage|Min Confidence|Algo Safe|
|---|---|---|---|---|
|Large Cap (> 20,000 Cr)|Full size|0.03%|70|YES|
|Mid Cap (5,000-20,000 Cr)|80% size|0.08%|75|YES|
|Small Cap (< 5,000 Cr)<br>|DO NOT TRADE<br>|0.15%+<br>|N/A<br>|NO - Blocked<br>|



nsefin.get_equity_list() or direct NSE CSV download.

## **18. Enhanced EMA System (9/20 EMA)**

5m and 15m use 9/20 EMA pair (faster reaction). 1H retains 20/50 EMA. Gradient-based scoring replaces binary
above/below. EMA crossover within 3 candles of pattern = +8 bonus. All computed from FYERS historical
OHLCV candle data.

## **19. VWAP Standard Deviation Bands**

VWAP with +/-1 SD and +/-2 SD bands. Resets daily at 9:15 AM. Pattern at VWAP pullback (within 0.2%) = +10
confidence. Long below VWAP = exit signal. Computed from FYERS tick/candle data (price * volume weighted
calculation). VWAP is NOT directly provided by FYERS API - must be computed from OHLCV + volume.

## **20. Enhanced Volume Profile Zones**

Dynamic lookback: 5m = 150 candles (~2 days), 15m = 100 candles (~4 days), 1H = 50 candles (unchanged).
Recency weighting: Weight = max(0.3, 1.0 - (days_ago x 0.1)). Confluence detection: Volume cluster + VWAP
band at same level (within 0.3%) = +15 confidence. Computed from FYERS historical candle API.


# **PART V - API-FEATURE MAPPING (FYERS v3)**

## **21. Feature-to-API Endpoint Mapping**

Every feature in the system mapped to specific FYERS API v3 endpoints and methods.

|System Feature|FYERS API Endpoint / Method|Data Type|Frequency|
|---|---|---|---|
|Live Tick Data|data_ws.FyersDataSocket<br>(SymbolUpdate)|WebSocket Binary|Real-time continuous|
|Market Depth (5 level)|data_ws.FyersDataSocket<br>(DepthUpdate)|WebSocket Binary|Real-time continuous|
|TBT Feed (50-level DOM)|FyersTbtSocket (NFO only)|WebSocket<br>Protobuf|Real-time continuous|
|Historical Candles (OHLCV)|fyers.history(data={})|REST JSON|On candle close|
|Place Order|fyers.place_order(data={})|REST JSON|On signal|
|Modify Order (SL trail)|fyers.modify_order(data={})|REST JSON|On trailing SL trigger|
|Cancel Order|fyers.cancel_order(data={})|REST JSON|On dynamic exit|
|Multi-Order (batch)|fyers.place_basket_orders(data=[])|REST JSON|On partial profit|
|Exit Position|fyers.exit_positions(data={})|REST JSON|On kill switch / daily limit|
|Order Book|fyers.orderbook()|REST JSON|Periodic check|
|Positions|fyers.positions()|REST JSON|Continuous monitoring|
|Funds / Capital|fyers.funds()|REST JSON|Pre-market + on trade|
|Order Updates (live)|order_ws.FyersOrderSocket (OnOrders)|WebSocket|Real-time|
|Position Updates (live)|order_ws.FyersOrderSocket<br>(OnPositions)|WebSocket|Real-time|
|Trade Updates (live)|order_ws.FyersOrderSocket (OnTrades)|WebSocket|Real-time|
|Market Quotes|fyers.quotes(data={})|REST JSON|On demand|
|Option Chain|fyers.optionchain(data={})|REST JSON|Not needed for equity<br>intraday|
|User Profile|fyers.get_profile()|REST JSON|Session start|
|Instrument Master|FYERS symbol master CSV|CSV Download|Daily pre-market|


## **22. Data Sources for Non-API Features**






|Feature|Data Source|Method|Schedule|
|---|---|---|---|
|FII/DII Daily Data|nseindia.com/reports/fii-dii|Python requests +<br>BeautifulSoup scraper|Daily 7 PM IST|
|Market Cap Data|NSE Equity Bhavcopy / nsefin<br>package|CSV download or API call|Weekly update|
|Corporate Events|NSE Corporate Actions page|Scraper or manual calendar|Weekly update|
|F&O; Expiry Dates|NSE Circulars / Computed|Auto-calculated monthly|Monthly|
|RBI Policy Dates|RBI website|Manual input to PostgreSQL|Quarterly|
|VWAP Calculation|Computed from OHLCV +<br>Volume|Python: cumsum(price*vol)/cu<br>msum(vol)|Real-time per candle|


|Feature|Data Source|Method|Schedule|
|---|---|---|---|
|RSI / MACD / ADX /<br>ATR|Computed from OHLCV|Python: TA-Lib or custom<br>functions|Per candle close|
|EMA (9/20/50)|Computed from OHLCV|Python: pandas ewm() or<br>TA-Lib|Per candle close|
|Volume Profile|Computed from historical<br>candles|Price-volume histogram<br>binning|Dynamic per timeframe|
|Nifty 50 Index Data|FYERS WebSocket<br>(NSE:NIFTY50-INDEX)|WebSocket subscription|Real-time|
|Circuit Limit Status|FYERS getQuotes - check for<br>frozen status|REST API check before order|Pre-order validation|


## **23. WebSocket Architecture Plan**

The system requires 3 concurrent WebSocket connections to FYERS:






|Connection|Type|Purpose|Subscription|
|---|---|---|---|
|WS-1: Market Data|data_ws.FyersDataSocket|OHLCV ticks for all watchlist<br>stocks + Nifty 50 index|SymbolUpdate mode, 15-20 stocks<br>+ index|
|WS-2: Market Depth|data_ws.FyersDataSocket|5-level depth for OBI calculation<br>on active watchlist|DepthUpdate mode, same<br>symbols|
|WS-3: Order Updates|order_ws.FyersOrderSocket|Real-time order status, position<br>P&L;, trade confirmations|OnOrders + OnPositions +<br>OnTrades|



**Connection Management:** Auto-reconnect with exponential backoff. If WS disconnects > 10 seconds, trigger
alert + pause new trades. Market data WS is critical path - if down, all trading pauses. Order updates WS is
important but not critical (can poll REST API as fallback).

# **PART VI - DEPLOYMENT & ROADMAP**

## **24. Final Technology Stack**

|Layer|Technology|Version/Detail|
|---|---|---|
|Language|Python|3.11+|
|Primary Broker SDK|fyers_apiv3|Latest PyPI version|
|Secondary Broker SDK|kiteconnect|v4.x (for failover)|
|Database|PostgreSQL|15+ with daily backups|
|Technical Analysis|TA-Lib + pandas|ta-lib 0.4.x, pandas 2.x|
|Web Framework|FastAPI|Dashboard API backend|
|Frontend|React.js|Dashboard UI + kill switch|
|WebSocket Client|FYERS SDK built-in|data_ws, order_ws modules|
|Task Scheduler|APScheduler / Cron|Pre-market jobs, daily scraping|
|Process Manager|Systemd + Supervisor|Auto-restart, watchdog|
|Monitoring|Prometheus + Grafana|System health, latency metrics|
|Alerts|python-telegram-bot +<br>discord.py|Multi-channel notifications|
|Hosting|AWS Mumbai (ap-south-1)|Static IP, low latency|
|OS|Ubuntu 22.04 LTS|Stable, long-term support|
|Security|SSH key-only, UFW, fail2ban|Encrypted credentials|
|Scraping|requests + BeautifulSoup|NSE FII/DII, market cap data|


## **25. SEBI Compliance Checklist**


|Requirement|Implementation|Status|
|---|---|---|
|Static IP|AWS Mumbai VPS with dedicated static IP, whitelisted with FYERS +<br>Zerodha|Required|


|Requirement|Implementation|Status|
|---|---|---|
|API Key Security|Encrypted in PostgreSQL, rotated per broker policy|Required|
|2FA Authentication|TOTP-based at session start (FYERS + Zerodha both support)|Required|
|Daily Session Logout|Auto-logout at 11:59 PM IST|Required|
|Order Rate < 10 OPS|System designed for 3-5 OPS, throttle at 8 OPS|Required|
|Kill Switch|Dashboard red button + Telegram command|Required|
|Audit Trail (5 years)|Full PostgreSQL logging with archival policy|Required|
|Indian Hosting|AWS Mumbai (ap-south-1) region|Required|
|No Algo Registration|Personal use, under 10 OPS threshold|Compliant|


## **26. Implementation Roadmap (14 Weeks)**

|Phas<br>e|Timeline|Enhancement|Dev<br>Time|Impact|API Work|
|---|---|---|---|---|---|
|1|Week 1-2|Event Calendar|2-3 days|Prevents losses on<br>dangerous days|PostgreSQL + NSE scraper|
|2|Week 2-3|Market Regime Detection|4-5 days|Stops trading in bad<br>conditions|FYERS candle API (Nifty)|
|3|Week 3-4|Stock Selector + Cap<br>Filter|3-4 days|Better stock picks|FYERS history + NSE data|
|4|Week 4-5|Partial Profit Booking|2-3 days|Higher win rate|FYERS modify_order()|
|5|Week 5-6|FII/DII Integration|3-4 days|Institutional alignment|NSE scraper (7 PM job)|
|6|Week 6-7|Enhanced EMA + VWAP<br>Bands|3-4 days|Better trend detection|FYERS candle API + compute|
|7|Week 7-9|Dynamic Exits|5-6 days|Smart exit management|FYERS positions + modify_order|
|8|Week 9-10|ORB Strategy|4-5 days|New proven strategy|FYERS history (5m candles)|
|9|Week 10-12|Order Flow Integration|7-10<br>days|Strongest edge|FYERS DepthUpdate + TBT WS|
|10|Week 12-14|Enhanced Confidence<br>Engine|5-7 days|Unified 6-dim scoring|All components integrated|



**CRITICAL: Paper trade each phase for 2-4 weeks before deploying real capital. Track results per regime,**
**per pattern, per timeframe. Only deploy real capital after sustained paper profitability including all**
**transaction costs (STT, brokerage, GST, exchange charges).**

## **27. Monthly Cost Analysis**

|Item|FYERS Setup<br>(Primary)|Zerodha Setup (Alt)|Notes|
|---|---|---|---|
|API Access (Trading)|FREE|FREE (Personal)|Both free for personal use|
|API Access (Data)|FREE|Rs 500/month|FYERS saves Rs 6,000/year|
|Historical Data|FREE|Included in Rs 500|FYERS advantage|
|VPS Hosting (AWS<br>Mumbai)|~Rs 2,000-3,000/month|Same|t3.medium recommended|
|Static IP|Included with VPS|Included with VPS|Must whitelist with broker|
|Domain + SSL|~Rs 500/year|Same|For dashboard access|
|Telegram Bot|FREE|FREE|Bot API is free|
|PostgreSQL (managed)|~Rs 1,000-2,000/month|Same|Or self-hosted on VPS|
|Trading Brokerage|Rs 20/trade intraday|Rs 20/trade intraday|Same flat fee model|
|TOTAL MONTHLY<br>(approx)|Rs 3,000 - 5,000|Rs 3,500 - 5,500|FYERS saves Rs 500/month on API|



This document consolidates the complete product specification from v2.0 (foundation patterns & rules) and v3.0
(strategic enhancements), combined with comprehensive API research. FYERS API v3 is the recommended
primary platform based on superior market depth data, free pricing, TBT feed for order flow, refresh token for
automated auth, and sub-50ms execution latency.


Version 4.0 | February 21, 2026 | CONFIDENTIAL


