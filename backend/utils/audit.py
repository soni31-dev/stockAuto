"""
Audit trail utility for logging trading decisions to the database.

Provides async function to write audit records. Failures are logged
as warnings and never crash the trading system.
"""

import logging
from typing import Optional

from backend.database import get_async_session
from backend.models.audit_log import AuditLog

logger = logging.getLogger(__name__)


async def audit_trade_decision(
    event_type: str,
    event_description: str,
    decision_reasoning: Optional[str] = None,
    pattern_detected: Optional[str] = None,
    confidence_score: Optional[int] = None,
    all_dimension_scores: Optional[dict] = None,
    trade_executed: bool = False,
    symbol: Optional[str] = None,
    timeframe: Optional[str] = None,
    account_id: Optional[str] = None,
    scope: str = "ACCOUNT",
) -> bool:
    """
    Insert an audit trail record for a trading decision.

    On failure, logs a WARNING but does not raise - the trading system
    must never crash due to audit write failure. Returns whether it was
    written, so a caller that must not lose the record can say so.
    """
    try:
        async with get_async_session() as session:
            audit_entry = AuditLog(
                event_type=event_type,
                event_description=event_description,
                decision_reasoning=decision_reasoning,
                pattern_detected=pattern_detected,
                confidence_score=confidence_score,
                all_dimension_scores=all_dimension_scores,
                trade_executed=trade_executed,
                symbol=symbol,
                timeframe=timeframe,
                account_id=account_id,
                scope=scope,
            )
            session.add(audit_entry)
            await session.commit()
        return True
    except Exception as e:
        logger.warning("Failed to write audit trail record: %s", e)
        return False
