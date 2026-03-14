# Story 17.1: Paper Trading Mode with Realistic Fills and Slippage

Status: ready-for-dev

## Story

As a trader,
I want a paper trading mode with simulated order fills per account,
So that I can validate the system across multiple accounts without risking real capital.

## Acceptance Criteria

1. System configurabe with `PAPER_TRADING_MODE = True`
2. Entry/exit orders simulated (not sent to broker)
3. Fill price = limit price +/- slippage (0.05% liquid, 0.15% illiquid)
4. Fill latency simulated (500ms-2s)
5. Paper positions in `paper_positions` table
6. P&L tracked exactly as live trading
7. Per-account paper trading support
