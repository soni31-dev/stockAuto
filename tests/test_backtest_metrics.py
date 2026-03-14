"""Tests for backtest performance metrics calculator.

Story 15.3: Performance Metrics and Per-Pattern Analysis
"""

import pytest

from backend.core.backtest_metrics import (
    calculate_max_consecutive,
    calculate_max_drawdown,
    calculate_sharpe_ratio,
    compute_backtest_metrics,
)


class TestSharpeRatio:
    def test_positive_returns(self):
        pnl = [100, 200, 150, 300, 50]
        sharpe = calculate_sharpe_ratio(pnl)
        assert sharpe > 0

    def test_all_zero(self):
        assert calculate_sharpe_ratio([0, 0, 0]) == 0.0

    def test_single_value(self):
        assert calculate_sharpe_ratio([100]) == 0.0

    def test_empty(self):
        assert calculate_sharpe_ratio([]) == 0.0


class TestMaxConsecutive:
    def test_normal_sequence(self):
        wins, losses = calculate_max_consecutive(
            [True, True, True, False, False, True, False]
        )
        assert wins == 3
        assert losses == 2

    def test_all_wins(self):
        wins, losses = calculate_max_consecutive([True, True, True])
        assert wins == 3
        assert losses == 0

    def test_all_losses(self):
        wins, losses = calculate_max_consecutive([False, False, False])
        assert wins == 0
        assert losses == 3

    def test_empty(self):
        assert calculate_max_consecutive([]) == (0, 0)


class TestMaxDrawdown:
    def test_no_drawdown(self):
        curve = [{"equity": 100}, {"equity": 110}, {"equity": 120}]
        assert calculate_max_drawdown(curve) == 0.0

    def test_drawdown(self):
        curve = [
            {"equity": 100},
            {"equity": 120},  # peak
            {"equity": 100},  # 16.67% drawdown
            {"equity": 110},
        ]
        dd = calculate_max_drawdown(curve)
        assert dd > 16.0
        assert dd < 17.0

    def test_empty(self):
        assert calculate_max_drawdown([]) == 0.0


class TestComputeBacktestMetrics:
    def test_empty_trades(self):
        metrics = compute_backtest_metrics([])
        assert metrics["overall"]["total_trades"] == 0
        assert metrics["per_pattern"] == {}
        assert metrics["per_timeframe"] == {}

    def test_with_trades(self):
        trades = [
            {"pnl": 500, "pattern_name": "hammer", "timeframe": "5M"},
            {"pnl": -200, "pattern_name": "hammer", "timeframe": "5M"},
            {"pnl": 300, "pattern_name": "engulfing", "timeframe": "15M"},
            {"pnl": -100, "pattern_name": "engulfing", "timeframe": "15M"},
            {"pnl": 400, "pattern_name": "hammer", "timeframe": "1H"},
        ]
        metrics = compute_backtest_metrics(trades, initial_capital=100000)

        overall = metrics["overall"]
        assert overall["total_trades"] == 5
        assert overall["winning_trades"] == 3
        assert overall["losing_trades"] == 2
        assert overall["win_rate"] == 60.0
        assert overall["total_pnl"] == 900.0
        assert overall["final_capital"] == 100900.0

    def test_per_pattern_stats(self):
        trades = [
            {"pnl": 500, "pattern_name": "hammer", "timeframe": "5M"},
            {"pnl": -200, "pattern_name": "hammer", "timeframe": "5M"},
            {"pnl": 300, "pattern_name": "engulfing", "timeframe": "15M"},
        ]
        metrics = compute_backtest_metrics(trades)

        assert "hammer" in metrics["per_pattern"]
        assert metrics["per_pattern"]["hammer"]["trade_count"] == 2
        assert metrics["per_pattern"]["hammer"]["win_count"] == 1

        assert "engulfing" in metrics["per_pattern"]
        assert metrics["per_pattern"]["engulfing"]["trade_count"] == 1
        assert metrics["per_pattern"]["engulfing"]["win_rate"] == 100.0

    def test_per_timeframe_stats(self):
        trades = [
            {"pnl": 500, "pattern_name": "hammer", "timeframe": "5M"},
            {"pnl": -200, "pattern_name": "hammer", "timeframe": "5M"},
            {"pnl": 300, "pattern_name": "engulfing", "timeframe": "15M"},
        ]
        metrics = compute_backtest_metrics(trades)

        assert "5M" in metrics["per_timeframe"]
        assert metrics["per_timeframe"]["5M"]["trade_count"] == 2
        assert "15M" in metrics["per_timeframe"]
        assert metrics["per_timeframe"]["15M"]["trade_count"] == 1

    def test_profit_factor(self):
        trades = [
            {"pnl": 1000, "pattern_name": "a", "timeframe": "5M"},
            {"pnl": -500, "pattern_name": "a", "timeframe": "5M"},
        ]
        metrics = compute_backtest_metrics(trades)
        assert metrics["overall"]["profit_factor"] == 2.0

    def test_with_equity_curve(self):
        trades = [{"pnl": 100, "pattern_name": "a", "timeframe": "5M"}]
        curve = [{"equity": 100000}, {"equity": 100100}]
        metrics = compute_backtest_metrics(trades, equity_curve=curve)
        assert len(metrics["equity_curve"]) == 2
