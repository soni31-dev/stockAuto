"""Gradual capital deployment manager.

Story 17.3: Gradual Capital Deployment (20% -> 40% -> 70% -> 100%)

Phase progression:
- Phase 1 (Week 1-2): 20% capital, max 1 position
- Phase 2 (Week 3-4): 40% capital, max 2 positions
- Phase 3 (Week 5-8): 70% capital, max 3 positions
- Phase 4 (Week 9+):  100% capital, max 3 positions

Advancement requires:
1. Current phase is profitable
2. Manual approval via Dashboard
"""

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.deployment_phase import DeploymentPhase

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

# Phase configurations
PHASES = {
    1: {"capital_pct": 20.0, "max_positions": 1, "min_weeks": 2},
    2: {"capital_pct": 40.0, "max_positions": 2, "min_weeks": 2},
    3: {"capital_pct": 70.0, "max_positions": 3, "min_weeks": 4},
    4: {"capital_pct": 100.0, "max_positions": 3, "min_weeks": 0},  # Final phase
}


@dataclass
class DeploymentStatus:
    """Current deployment status for an account."""

    account_id: str
    current_phase: int
    capital_pct: float
    max_positions: int
    phase_start_date: date
    phase_pnl: float
    is_profitable: bool
    can_advance: bool
    advance_reason: str
    days_in_phase: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "current_phase": self.current_phase,
            "capital_pct": self.capital_pct,
            "max_positions": self.max_positions,
            "phase_start_date": str(self.phase_start_date),
            "phase_pnl": round(self.phase_pnl, 2),
            "is_profitable": self.is_profitable,
            "can_advance": self.can_advance,
            "advance_reason": self.advance_reason,
            "days_in_phase": self.days_in_phase,
        }


async def get_deployment_status(
    db: AsyncSession, account_id: str
) -> DeploymentStatus:
    """Get current deployment phase status for an account."""
    result = await db.execute(
        select(DeploymentPhase).where(DeploymentPhase.account_id == account_id)
    )
    phase = result.scalar_one_or_none()

    if not phase:
        # Create default Phase 1 record
        phase = DeploymentPhase(
            account_id=account_id,
            current_phase=1,
            capital_pct=PHASES[1]["capital_pct"],
            max_positions=PHASES[1]["max_positions"],
        )
        db.add(phase)
        await db.commit()
        await db.refresh(phase)

    today = datetime.now(IST).date()
    days_in_phase = (today - phase.phase_start_date).days if phase.phase_start_date else 0
    min_weeks = PHASES.get(phase.current_phase, {}).get("min_weeks", 0)
    min_days = min_weeks * 7

    can_advance = False
    advance_reason = ""

    if phase.current_phase >= 4:
        advance_reason = "Already at maximum phase"
    elif not phase.is_profitable:
        advance_reason = "Current phase is not profitable"
    elif days_in_phase < min_days:
        advance_reason = f"Need {min_days - days_in_phase} more days in current phase"
    else:
        can_advance = True
        advance_reason = "Eligible for advancement - awaiting manual approval"

    return DeploymentStatus(
        account_id=account_id,
        current_phase=phase.current_phase,
        capital_pct=phase.capital_pct,
        max_positions=phase.max_positions,
        phase_start_date=phase.phase_start_date or today,
        phase_pnl=phase.phase_pnl,
        is_profitable=phase.is_profitable,
        can_advance=can_advance,
        advance_reason=advance_reason,
        days_in_phase=days_in_phase,
    )


async def advance_phase(
    db: AsyncSession, account_id: str, approved_by: str
) -> DeploymentStatus:
    """Advance an account to the next deployment phase.

    Requires manual approval. Only advances if current phase is profitable
    and minimum time has elapsed.
    """
    status = await get_deployment_status(db, account_id)

    if not status.can_advance:
        raise ValueError(f"Cannot advance: {status.advance_reason}")

    next_phase = status.current_phase + 1
    if next_phase not in PHASES:
        raise ValueError(f"No phase {next_phase} defined")

    result = await db.execute(
        select(DeploymentPhase).where(DeploymentPhase.account_id == account_id)
    )
    phase = result.scalar_one()

    phase.current_phase = next_phase
    phase.capital_pct = PHASES[next_phase]["capital_pct"]
    phase.max_positions = PHASES[next_phase]["max_positions"]
    phase.phase_start_date = datetime.now(IST).date()
    phase.phase_pnl = 0.0
    phase.is_profitable = False
    phase.approved_by = approved_by
    phase.approved_at = datetime.now(IST)

    await db.commit()

    logger.info(
        "Account %d advanced to Phase %d (%.0f%% capital, %d max positions) by %s",
        account_id, next_phase, PHASES[next_phase]["capital_pct"],
        PHASES[next_phase]["max_positions"], approved_by,
    )

    return await get_deployment_status(db, account_id)


async def revert_phase(
    db: AsyncSession, account_id: str, reason: str = "unprofitable"
) -> DeploymentStatus:
    """Revert an account to the previous deployment phase.

    Called automatically when current phase becomes unprofitable.
    """
    result = await db.execute(
        select(DeploymentPhase).where(DeploymentPhase.account_id == account_id)
    )
    phase = result.scalar_one_or_none()

    if not phase or phase.current_phase <= 1:
        logger.warning("Account %d already at Phase 1, cannot revert", account_id)
        return await get_deployment_status(db, account_id)

    prev_phase = phase.current_phase - 1
    phase.current_phase = prev_phase
    phase.capital_pct = PHASES[prev_phase]["capital_pct"]
    phase.max_positions = PHASES[prev_phase]["max_positions"]
    phase.phase_start_date = datetime.now(IST).date()
    phase.phase_pnl = 0.0
    phase.is_profitable = False
    phase.approved_by = None
    phase.approved_at = None

    await db.commit()

    logger.info(
        "Account %d reverted to Phase %d (reason: %s)",
        account_id, prev_phase, reason,
    )

    return await get_deployment_status(db, account_id)


async def update_phase_pnl(
    db: AsyncSession, account_id: str, trade_pnl: float
) -> None:
    """Update the cumulative P&L for the current deployment phase.

    Called after each trade closes to track phase profitability.
    """
    result = await db.execute(
        select(DeploymentPhase).where(DeploymentPhase.account_id == account_id)
    )
    phase = result.scalar_one_or_none()

    if not phase:
        return

    phase.phase_pnl += trade_pnl
    phase.is_profitable = phase.phase_pnl > 0

    await db.commit()

    # Auto-revert if phase drawdown exceeds 5% of allocated capital
    if phase.auto_revert and not phase.is_profitable and phase.current_phase > 1:
        # Revert threshold = 5% of the capital allocated to this phase
        # e.g., Phase 1 (20% of 100K = 20K) → revert if P&L < -1000 (5% of 20K)
        allocated_capital = 100000.0 * (phase.capital_pct / 100)  # approximate
        revert_threshold = -(allocated_capital * 0.05)
        if phase.phase_pnl < revert_threshold:
            await revert_phase(db, account_id, reason="auto_revert_unprofitable")
