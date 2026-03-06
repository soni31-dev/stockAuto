# **Algorithmic Trading System – Detailed Functional** **Specification**

## **1. System Overview**

The system is a multi-timeframe, multi-account algorithmic trading platform
designed for equity intraday trading. It includes strategy engine, regime detection,
confidence scoring, risk management, execution engine, crash handling, and multi-account
support.

## **2. Timeframe Architecture**


- 1 Hour: Context / Observation (No direct automation execution)

- 15 Minute: Regime Detection & Bias Engine

- 5 Minute: Entry & Execution Engine

## **3. Strategy Engine Components**


- Daily Bias Engine (Pre-market stock filtering)

- Candlestick Pattern Engine (Reversal + Continuation patterns)

- Regime Detection (Direction + Strength + Volatility)

- Confidence Scoring (EMA, RSI, MACD, ADX weighted model)

## **4. Candlestick Patterns Included**


Reversal:

- Morning Star

- Evening Star

- Hammer

- Shooting Star


Continuation:

- Bullish Engulfing

- Bearish Engulfing

- Inside Bar Breakout

- Micro Continuation Pattern


## **5. Regime Detection Logic**


- Direction: EMA 7 vs EMA 20 alignment

- Strength: ADX thresholds (>25 strong, <20 sideways)

- Volatility: ATR expansion model

## **6. Confidence Scoring Engine (100 Point Model)**


- EMA Alignment (25 points)

- RSI Momentum (25 points)

- MACD Fresh Crossover + Histogram Expansion (25 points)

- ADX Strength (25 points)


Execution Rules:

- >=70: High Confidence (Trade Allowed)

- 60–70: Moderate (Selective)

- <60: No Trade

## **7. Risk Management Engine**


- Risk Mode: Percentage or Fixed Amount

- Position Sizing: Risk Amount / SL Distance

- Stop Loss Mandatory

- Daily Loss Limit

- Daily Profit Target

- Max Trades Per Day

- Cooldown After Loss

## **8. Hybrid Trailing Model**


- Initial Structure-based SL

- At 1R: Move SL to Breakeven

- Post 1R: Trail previous 5-minute candle low/high

- SL never moves backward

## **9. Execution Engine**


- Order Placement via Broker API


- Retry Logic (Max 2 retries)

- SL Validation Post Entry

- Emergency Market Square-off if SL not placed

- No naked positions allowed

## **10. Multi-Account Support**


- Dynamic Add Account (+ Button)

- Separate API per account

- Separate Capital Allocation

- Separate Risk & Daily Limits

- Independent Start/Stop per account

## **11. Crash Handling & Kill Switch**


Crash Sources:

- Strategy Engine Failure

- Execution Engine Failure

- Broker API Failure

- Server Restart / Power Failure


Recovery Logic:

- Open positions stored in database

- On restart, sync with broker

- If SL missing → Immediate market protection

- Manual Global Kill Switch available

## **12. Emergency Protocol**


- If critical bug detected → Market square-off immediately

- Halt trading

- Log error

- Manual restart required


