"""Tests for performance tracking against 5 success criteria.

Story 17.2: Performance Tracking Against 5 Success Criteria
"""

from datetime import datetime, timedelta, timezone

import pytest

from backend.core.performance_tracker import (
    CriterionStatus,
    evaluate_success_criteria,
)

IST = timezone(timedelta(hours=5, minutes=30))


def _make_trade(pnl: float, month_offset: int = 0) -> dict:
    """Create a trade dict for testing."""
    entry_time = datetime(2024, 1 + month_offset, 15, 10, 0, tzinfo=IST)
    return {
        "pnl": pnl,
        "entry_time": entry_time,
        "entry_price": 100.0,
        "stop_loss": 99.0,
        "quantity": 10,
    }


class TestEvaluateSuccessCriteria:
    def test_empty_trades(self):
        report = evaluate_success_criteria([])
        assert report.all_met is False
        assert all(c.status == CriterionStatus.INSUFFICIENT for c in report.criteria)

    def test_all_criteria_met(self):
        # Create strongly profitable trades over 3 months
        trades = []
        for month in range(3):
            for _ in range(10):
                trades.append(_make_trade(2000.0, month_offset=month))
            for _ in range(3):
                trades.append(_make_trade(-500.0, month_offset=month))

        report = evaluate_success_criteria(
            trades, initial_capital=100000.0, risk_per_trade_pct=1.0
        )
        # Check win rate criterion
        wr = next(c for c in report.criteria if c.name == "Win Rate")
        assert wr.actual > 55.0
        assert wr.status == CriterionStatus.MET

    def test_low_win_rate_red(self):
        trades = [_make_trade(-100.0) for _ in range(8)]
        trades.append(_make_trade(100.0))

        report = evaluate_success_criteria(trades)
        wr = next(c for c in report.criteria if c.name == "Win Rate")
        assert wr.status == CriterionStatus.NOT_MET

    def test_max_drawdown_tracked(self):
        # Losing streak to create drawdown
        trades = [_make_trade(-5000.0) for _ in range(5)]
        report = evaluate_success_criteria(trades, initial_capital=100000.0)
        dd = next(c for c in report.criteria if c.name == "Max Drawdown")
        assert dd.actual > 0

    def test_monthly_pnl_insufficient_data(self):
        # Only 1 month of data
        trades = [_make_trade(100.0, month_offset=0) for _ in range(5)]
        report = evaluate_success_criteria(trades)
        monthly = next(c for c in report.criteria if c.name == "Monthly P&L")
        assert monthly.status == CriterionStatus.INSUFFICIENT

    def test_monthly_pnl_all_positive(self):
        trades = []
        for m in range(3):
            trades.extend([_make_trade(500.0, month_offset=m) for _ in range(5)])
        report = evaluate_success_criteria(trades)
        monthly = next(c for c in report.criteria if c.name == "Monthly P&L")
        assert monthly.status == CriterionStatus.MET

    def test_monthly_pnl_one_negative(self):
        trades = []
        trades.extend([_make_trade(500.0, month_offset=0) for _ in range(5)])
        trades.extend([_make_trade(-500.0, month_offset=1) for _ in range(5)])
        trades.extend([_make_trade(500.0, month_offset=2) for _ in range(5)])
        report = evaluate_success_criteria(trades)
        monthly = next(c for c in report.criteria if c.name == "Monthly P&L")
        assert monthly.status != CriterionStatus.MET

    def test_per_account_tracking(self):
        trades = [_make_trade(100.0) for _ in range(5)]
        report = evaluate_success_criteria(trades, account_id=42)
        assert report.account_id == 42

    def test_report_to_dict(self):
        trades = [_make_trade(100.0) for _ in range(5)]
        report = evaluate_success_criteria(trades)
        d = report.to_dict()
        assert "criteria" in d
        assert "all_met" in d
        assert "recommendation" in d
        assert len(d["criteria"]) == 5


class TestClassification:
    def test_green_when_above_threshold(self):
        trades = []
        for m in range(3):
            trades.extend([_make_trade(3000.0, month_offset=m) for _ in range(10)])
        report = evaluate_success_criteria(trades)
        wr = next(c for c in report.criteria if c.name == "Win Rate")
        assert wr.status == CriterionStatus.MET
