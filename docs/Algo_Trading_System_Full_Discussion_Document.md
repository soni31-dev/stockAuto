# Algo Trading System – Complete Discussion & Specification Document

## 1. Introduction

This document consolidates the entire discussion from the very first message till the end. It captures system architecture,
execution logic, risk management, alerts, backtesting, and very detailed candlestick pattern rules exactly as discussed.

## 2. Multi-Timeframe Trading Logic

Timeframes used:

- 5 Minute

- 15 Minute

- 1 Hour


All timeframes run simultaneously. Execution priority:
1 Hour > 15 Minute > 5 Minute.


If multiple signals appear at the same candle close, priority decides execution. After execution, the system resets and
starts scanning again.

## 3. Confidence Scoring Engine

Confidence score is derived from EMA, RSI, and MACD alignment. Trades are allowed only when confidence >= 70.


60–70: Moderate confidence (trade only if structure supports)
<60: No trade


Confidence drop during trade can trigger early exit.

## 4. Risk Management

Risk can be defined as percentage or fixed amount.


Position sizing:
Quantity = (Risk Amount) / (SL Distance)


Supports:

- Daily loss limit

- Per-stock capital allocation

- Trailing SL (80%)

- Time-based exits

## 5. Kill Switch & Crash Handling

Manual kill switch available on dashboard.
Automatic emergency square-off triggers on:

- API failure

- Engine crash

- Server restart


All open positions, SLs, and states are restored from database after restart.

## 6. Alerts & Notifications


Primary: Telegram Bot
Secondary: Discord


Alert Types:
RED – Critical errors
YELLOW – Trade events
GREEN – Informational logs


Bot name is configurable. Multiple accounts supported.

## 7. Database & History

PostgreSQL database used.


Stores:

- Candle data

- Detected patterns

- Trades taken / skipped with reasons

- Daily reports


History tab supports daily, weekly, and custom filters.

## 8. Backtesting Module (Frozen)

Backtest logic is identical to live logic.


Inputs:

- Stock(s)

- Date range

- Timeframe

- Risk settings

- Pattern selection


Outputs:

- Win rate

- Drawdown

- Profit factor

- Equity curve


Supports multi-stock and sensitivity testing.

## 9. Universal Candlestick Rules

- Previous candle must not cover more than 50% of entry candle (body + wick)

- Equal size candles = NO TRADE

- Wick allowed, strong body overlap not allowed

- Noise candles ignored

## 10. Doji Definition

Doji is the core of most patterns.


Body size:
5% – Pure Doji
10% – Small Doji
15% – Medium Doji
20% – Spinning Top (still Doji)


Doji wick must not exceed 50% of previous candle range.

## 11. Morning Star (Locked)

Strong Red → Doji → Strong Green


Entry: Last moment of Doji close
SL: Below Doji wick with buffer
Exit:

- 5m / 15m: 4 candles

- 1H: 2 candles

## 12. Hammer

Occurs only in downtrend.

- No upper wick

- Lower wick ≥ 3× body


Entry: Next candle closes above hammer high
SL: 50% of hammer
Exit: Max 6 candles

## 13. Hanging Man

Occurs at top of uptrend.
Entry: Breakdown below low
SL: 50%
Exit: 2 candles

## 14. Engulfing Patterns

Full body + wick engulf mandatory.
Entry after engulf close.
SL: 50% of engulf candle

## 15. Marubozu

No wick candle.
Entry: Candle close
SL: 30%
Target: 2 candles

## 16. Fake Breakout & Reversal

Breakout wick + Doji.
If Doji wick breaks fake breakout wick → reversal.
Entry: Doji body
SL: Doji wick

## 17. Support & Resistance

High-volume zones form support/resistance.
Patterns at these zones have highest confidence.

## 18. Final Notes


Every trade must have a recorded reason.
Every skipped trade must also log reason.
System is fully auditable and explainable.


