# Story 15.2: Frozen Logic Engine with Zero Lookahead Bias

Status: ready-for-dev

## Story

As a backtesting engine,
I want the exact production trading logic executed on historical data with zero lookahead,
So that backtest results are realistic and trustworthy.

## Acceptance Criteria

1. **Given** historical candles are loaded, **When** the backtest engine simulates trading, **Then** it processes candles sequentially (time-ordered, no peeking at future data)
2. **And** pattern detection, confidence scoring, entry/exit logic are identical to production code (shared modules)
3. **And** indicators (EMA, RSI, MACD, ATR) are calculated only using data available at that point in time
4. **And** WebSocket data (OBI, volume delta) is unavailable in backtest, so Order Flow dimension is excluded or mocked
5. **And** backtested trades are stored in `backtest_trades` table (separate from live trades)

## Tasks / Subtasks

- [ ] Task 1: Create `backtest_trades` database table and migration
- [ ] Task 2: Create BacktestTrade ORM model
- [ ] Task 3: Create frozen backtest engine that processes candles sequentially
- [ ] Task 4: Wire into backtest job execution from Story 15.1
- [ ] Task 5: Write tests

## Dev Notes

- Reuse existing production modules: confidence_engine, pattern_filter, risk_manager
- Order Flow dimension gets zero score in backtest (no WebSocket data)
- Process candles one at a time chronologically to prevent lookahead bias
