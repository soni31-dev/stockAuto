"""Per-sector FII flow alignment.

Soft signal: nudge a trade's confidence based on whether its direction
agrees with the dominant institutional flow in that sector today.

Looks up the most recent fii_sector_flow row for the candidate's sector.
  - Strong positive flow + LONG  → +5 confidence
  - Strong positive flow + SHORT → -5 confidence (counter-flow)
  - Strong negative flow + SHORT → +5
  - Strong negative flow + LONG  → -5
  - Weak flow / no data           →  0

"Strong" threshold defaults to ₹500 crore net for the day. Configurable.

Pure decision logic; DB helper at the bottom.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from backend.core.sector_limits import get_sector

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SectorFlowConfig:
    """Configuration for sector-flow alignment gate."""

    enabled: bool = True
    strong_threshold_cr: float = 500.0       # ₹500 cr net = "strong" flow
    aligned_bonus: int = 5                   # +5 confidence if aligned
    counter_penalty: int = -5                # -5 confidence if counter-flow
    max_age_days: int = 2                    # ignore data older than 2 days

    @classmethod
    def defaults(cls) -> "SectorFlowConfig":
        return cls()


@dataclass(frozen=True)
class SectorFlowAdjustment:
    """Result of sector-flow lookup for a candidate trade."""

    sector: str
    flow_cr: float | None
    direction: str
    delta: int
    reason: str


def compute_adjustment(
    symbol: str,
    direction: str,
    sector_flow_cr: float | None,
    config: SectorFlowConfig | None = None,
) -> SectorFlowAdjustment:
    """Pure scoring: given the most recent flow value, return confidence delta.

    flow_cr: net FII crores for this symbol's sector. None = no recent data.
    """
    cfg = config if config is not None else SectorFlowConfig.defaults()
    sector = get_sector(symbol)
    direction_u = direction.upper()

    if not cfg.enabled:
        return SectorFlowAdjustment(sector, sector_flow_cr, direction_u, 0, "DISABLED")

    if sector_flow_cr is None:
        return SectorFlowAdjustment(sector, None, direction_u, 0, "NO_DATA")

    if abs(sector_flow_cr) < cfg.strong_threshold_cr:
        return SectorFlowAdjustment(
            sector, sector_flow_cr, direction_u, 0, "FLOW_BELOW_THRESHOLD",
        )

    flow_dir = "LONG" if sector_flow_cr > 0 else "SHORT"
    if direction_u == flow_dir:
        return SectorFlowAdjustment(
            sector, sector_flow_cr, direction_u,
            cfg.aligned_bonus,
            f"ALIGNED with {sector} flow ₹{sector_flow_cr:+.0f}cr",
        )

    return SectorFlowAdjustment(
        sector, sector_flow_cr, direction_u,
        cfg.counter_penalty,
        f"COUNTER-FLOW vs {sector} flow ₹{sector_flow_cr:+.0f}cr",
    )


# ---------------------------------------------------------------------------
# DB helper — fetch latest sector flow for a symbol
# ---------------------------------------------------------------------------


async def fetch_latest_sector_flow(
    session,
    symbol: str,
    config: SectorFlowConfig | None = None,
) -> float | None:
    """Return today's (or recent) net FII crores for the symbol's sector.

    Returns None if no data or data is older than max_age_days.
    """
    from sqlalchemy import text

    cfg = config if config is not None else SectorFlowConfig.defaults()
    sector = get_sector(symbol)

    try:
        result = await session.execute(
            text("""
                SELECT fii_net_cr, flow_date
                FROM fii_sector_flow
                WHERE sector = :sector
                  AND flow_date >= CURRENT_DATE - make_interval(days => :max_age)
                ORDER BY flow_date DESC
                LIMIT 1
            """),
            {"sector": sector, "max_age": cfg.max_age_days},
        )
        row = result.first()
        if row is None:
            return None
        return float(row.fii_net_cr or 0)
    except Exception as exc:
        logger.debug("Sector-flow query failed for %s: %s", sector, exc)
        return None
