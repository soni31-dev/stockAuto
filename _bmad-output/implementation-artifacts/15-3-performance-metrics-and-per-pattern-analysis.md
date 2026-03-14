# Story 15.3: Performance Metrics and Per-Pattern Analysis

Status: ready-for-dev

## Story

As a trader,
I want comprehensive backtest performance metrics including per-pattern statistics,
So that I can identify which patterns and timeframes perform best.

## Acceptance Criteria

1. Overall metrics: Total trades, Win rate (%), Total P&L, Average P&L per trade, Max drawdown (%), Sharpe ratio (annualized), Max consecutive wins/losses
2. Per-pattern stats: Win rate, Avg P&L, Trade count for each pattern type
3. Per-timeframe stats: Win rate, Avg P&L, Trade count for 5M, 15M, 1H
4. Equity curve: cumulative P&L over time (chart data)
5. Results returned via `/api/v1/backtest/{job_id}/results` endpoint
