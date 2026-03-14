"""Performance tracking against 5 success criteria for go-live decision.

Story 17.2: Performance Tracking Against 5 Success Criteria

Success Criteria:
1. Win rate >= 55%
2. Sharpe ratio >= 1.5 (annualized)
3. Max drawdown <= 10%
4. Average profit per trade >= 1.5R
5. Total P&L positive for all 3 months (no losing month)
"""

import logging
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class CriterionStatus(str, Enum):
    MET = "green"         # Criterion met
    CLOSE = "yellow"      # Within 10% of threshold
    NOT_MET = "red"       # Criterion not met
    INSUFFICIENT = "gray" # Not enough data


@dataclass
class CriterionResult:
    """Result for a single success criterion."""

    name: str
    description: str
    threshold: float
    actual: float
    status: CriterionStatus
    unit: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "threshold": self.threshold,
            "actual": round(self.actual, 2),
            "status": self.status.value,
            "unit": self.unit,
        }


@dataclass
class PerformanceReport:
    """Complete performance report with all 5 criteria."""

    criteria: list[CriterionResult]
    all_met: bool
    recommendation: str
    account_id: int | None = None
    period_start: date | None = None
    period_end: date | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "criteria": [c.to_dict() for c in self.criteria],
            "all_met": self.all_met,
            "recommendation": self.recommendation,
            "account_id": self.account_id,
            "period_start": str(self.period_start) if self.period_start else None,
            "period_end": str(self.period_end) if self.period_end else None,
        }


def _classify(actual: float, threshold: float, higher_is_better: bool = True) -> CriterionStatus:
    """Classify a metric against its threshold."""
    if higher_is_better:
        if actual >= threshold:
            return CriterionStatus.MET
        elif actual >= threshold * 0.9:
            return CriterionStatus.CLOSE
        else:
            return CriterionStatus.NOT_MET
    else:
        # Lower is better (e.g., drawdown)
        if actual <= threshold:
            return CriterionStatus.MET
        elif actual <= threshold * 1.1:
            return CriterionStatus.CLOSE
        else:
            return CriterionStatus.NOT_MET


def evaluate_success_criteria(
    trades: list[dict[str, Any]],
    initial_capital: float = 100000.0,
    risk_per_trade_pct: float = 1.0,
    account_id: int | None = None,
) -> PerformanceReport:
    """Evaluate paper trading performance against 5 success criteria.

    Args:
        trades: List of closed trade dicts with 'pnl', 'entry_time', 'entry_price',
                'stop_loss', 'quantity' keys.
        initial_capital: Starting capital.
        risk_per_trade_pct: Risk per trade as percentage.
        account_id: Optional account identifier.

    Returns:
        PerformanceReport with all criteria evaluated.
    """
    criteria = []

    if not trades:
        for name, desc, thresh, unit in [
            ("Win Rate", "Win rate >= 55%", 55.0, "%"),
            ("Sharpe Ratio", "Annualized Sharpe >= 1.5", 1.5, ""),
            ("Max Drawdown", "Max drawdown <= 10%", 10.0, "%"),
            ("Avg Profit/R", "Avg profit per trade >= 1.5R", 1.5, "R"),
            ("Monthly P&L", "Positive P&L all 3 months", 3.0, "months"),
        ]:
            criteria.append(CriterionResult(
                name=name, description=desc, threshold=thresh,
                actual=0.0, status=CriterionStatus.INSUFFICIENT, unit=unit,
            ))
        return PerformanceReport(
            criteria=criteria, all_met=False,
            recommendation="Insufficient data - continue paper trading",
            account_id=account_id,
        )

    # 1. Win Rate >= 55%
    wins = sum(1 for t in trades if t.get("pnl", 0) > 0)
    win_rate = (wins / len(trades)) * 100
    criteria.append(CriterionResult(
        name="Win Rate",
        description="Win rate >= 55%",
        threshold=55.0,
        actual=win_rate,
        status=_classify(win_rate, 55.0, higher_is_better=True),
        unit="%",
    ))

    # 2. Sharpe Ratio >= 1.5
    pnl_values = [t.get("pnl", 0) for t in trades]
    if len(pnl_values) >= 2:
        avg_pnl = sum(pnl_values) / len(pnl_values)
        variance = sum((p - avg_pnl) ** 2 for p in pnl_values) / (len(pnl_values) - 1)
        std = math.sqrt(variance) if variance > 0 else 0.001
        daily_rf = 0.06 / 252  # 6% annual risk-free rate
        sharpe = ((avg_pnl - daily_rf) / std) * math.sqrt(252)
    else:
        sharpe = 0.0

    criteria.append(CriterionResult(
        name="Sharpe Ratio",
        description="Annualized Sharpe ratio >= 1.5",
        threshold=1.5,
        actual=sharpe,
        status=_classify(sharpe, 1.5, higher_is_better=True),
        unit="",
    ))

    # 3. Max Drawdown <= 10%
    equity = initial_capital
    peak = equity
    max_dd = 0.0
    for t in trades:
        equity += t.get("pnl", 0)
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak * 100 if peak > 0 else 0
        max_dd = max(max_dd, dd)

    criteria.append(CriterionResult(
        name="Max Drawdown",
        description="Max drawdown <= 10%",
        threshold=10.0,
        actual=max_dd,
        status=_classify(max_dd, 10.0, higher_is_better=False),
        unit="%",
    ))

    # 4. Average Profit per Trade >= 1.5R
    risk_amount = initial_capital * (risk_per_trade_pct / 100)
    avg_pnl_per_trade = sum(pnl_values) / len(pnl_values)
    avg_r_multiple = avg_pnl_per_trade / risk_amount if risk_amount > 0 else 0

    criteria.append(CriterionResult(
        name="Avg Profit per Trade",
        description="Average profit per trade >= 1.5R",
        threshold=1.5,
        actual=avg_r_multiple,
        status=_classify(avg_r_multiple, 1.5, higher_is_better=True),
        unit="R",
    ))

    # 5. Positive P&L all months
    monthly_pnl: dict[str, float] = defaultdict(float)
    for t in trades:
        entry_time = t.get("entry_time")
        if isinstance(entry_time, datetime):
            month_key = entry_time.strftime("%Y-%m")
        elif isinstance(entry_time, str):
            month_key = entry_time[:7]
        else:
            month_key = "unknown"
        monthly_pnl[month_key] += t.get("pnl", 0)

    positive_months = sum(1 for v in monthly_pnl.values() if v > 0)
    total_months = len(monthly_pnl)

    # Need at least 3 months of data
    if total_months >= 3:
        all_positive = all(v > 0 for v in monthly_pnl.values())
        status = CriterionStatus.MET if all_positive else CriterionStatus.NOT_MET
        if not all_positive and positive_months >= total_months - 1:
            status = CriterionStatus.CLOSE
    else:
        status = CriterionStatus.INSUFFICIENT

    criteria.append(CriterionResult(
        name="Monthly P&L",
        description=f"Positive P&L all months ({positive_months}/{total_months} positive)",
        threshold=float(total_months),
        actual=float(positive_months),
        status=status,
        unit="months",
    ))

    # Overall assessment
    all_met = all(c.status == CriterionStatus.MET for c in criteria)
    if all_met:
        recommendation = "All 5 success criteria met - RECOMMENDED for live trading"
    elif any(c.status == CriterionStatus.INSUFFICIENT for c in criteria):
        recommendation = "Insufficient data - continue paper trading for at least 3 months"
    else:
        met_count = sum(1 for c in criteria if c.status == CriterionStatus.MET)
        recommendation = f"{met_count}/5 criteria met - continue paper trading to improve metrics"

    report = PerformanceReport(
        criteria=criteria,
        all_met=all_met,
        recommendation=recommendation,
        account_id=account_id,
    )

    logger.info(
        "Performance evaluation: %s (account=%s, trades=%d)",
        recommendation, account_id, len(trades),
    )
    return report
