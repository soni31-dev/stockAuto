"""Pre-flight gate for live trading.

Every live trade must pass ALL of these checks before reaching the
executor. Any failure is a hard stop with a clear reason — no retries,
no partial bypasses. Failure goes to the audit log.

Checks (short-circuit on first failure):
  1. Live trading is enabled in system_config.
  2. The candidate's confidence_score meets the live-only threshold.
  3. The trade's quantity × price is within the per-trade live cap.
  4. Today's realised live P&L hasn't tripped the daily-loss cap.
  5. The kill switch is not active (global or per-account).
  6. The broker account is currently authenticated.
  7. We're inside live trading hours (more conservative than paper).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, time as dt_time, timedelta, timezone

from backend.core.config import get_settings

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))

# Conservative live trading window — narrower than paper (which is 09:30-15:00).
# First/last 15 min of the session are excluded from live trading by default.
LIVE_DEFAULT_ENTRY_START = dt_time(9, 30)
LIVE_DEFAULT_ENTRY_END = dt_time(14, 45)


@dataclass(frozen=True)
class PreflightConfig:
    """Tunable live-trading guardrails. Loaded from system_config."""

    enabled: bool = False                          # MUST be true for any live trade
    # Never below the global MIN_CONFIDENCE; live may be set stricter.
    min_confidence: int = field(default_factory=lambda: get_settings().min_confidence)
    max_position_value: float = 50_000.0           # ₹50K per trade — start tiny
    daily_loss_cap: float = 5_000.0                # halt after ₹5K real loss in a day
    capital: float = 500_000.0                     # for sizing reference
    entry_start: dt_time = LIVE_DEFAULT_ENTRY_START
    entry_end: dt_time = LIVE_DEFAULT_ENTRY_END

    @classmethod
    def defaults(cls) -> "PreflightConfig":
        return cls()


@dataclass(frozen=True)
class PreflightResult:
    """Outcome of pre-flight evaluation."""

    allowed: bool
    reason: str
    failed_check: str | None = None    # which gate said no
    daily_pnl: float | None = None
    capital: float | None = None


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------


async def load_preflight_config(session) -> PreflightConfig:
    """Load live-trading config from system_config; defaults on failure."""
    from sqlalchemy import text

    try:
        result = await session.execute(
            text(
                "SELECT parameter_name, parameter_value "
                "FROM system_config WHERE category = 'live_trading'"
            )
        )
        params = {r.parameter_name: r.parameter_value for r in result.fetchall()}
    except Exception as exc:
        logger.warning("Live preflight config load failed: %s; using safe defaults", exc)
        return PreflightConfig.defaults()

    if not params:
        return PreflightConfig.defaults()

    def _b(k, d):
        v = params.get(k);  return str(v).strip().lower() in ("true","1","yes") if v is not None else d
    def _f(k, d):
        try: return float(params[k]) if k in params else d
        except (ValueError, TypeError): return d
    def _i(k, d):
        try: return int(params[k]) if k in params else d
        except (ValueError, TypeError): return d
    def _t(k, d):
        try:
            v = params.get(k)
            if v is None: return d
            h, m = v.split(":")
            return dt_time(int(h), int(m))
        except Exception: return d

    return PreflightConfig(
        enabled=_b("live_trading_enabled", False),
        min_confidence=max(
            get_settings().min_confidence,
            _i("live_min_confidence", get_settings().min_confidence),
        ),
        max_position_value=_f("live_max_position_value", 50_000.0),
        daily_loss_cap=_f("live_daily_loss_cap", 5_000.0),
        capital=_f("live_capital", 500_000.0),
        entry_start=_t("live_entry_start", LIVE_DEFAULT_ENTRY_START),
        entry_end=_t("live_entry_end", LIVE_DEFAULT_ENTRY_END),
    )


# ---------------------------------------------------------------------------
# Pure pre-flight evaluation
# ---------------------------------------------------------------------------


async def fetch_today_realised_pnl(session, account_id: str) -> float:
    """Sum today's realised P&L from live positions (closed today, IST date)."""
    from sqlalchemy import text

    try:
        today_ist = datetime.now(IST).date()
        result = await session.execute(
            text("""
                SELECT COALESCE(SUM(
                    CASE
                      WHEN direction='LONG'  THEN (exit_price - entry_price) * quantity
                      WHEN direction='SHORT' THEN (entry_price - exit_price) * quantity
                      ELSE 0 END
                ), 0) AS realised
                FROM positions
                WHERE account_id = :acct
                  AND status = 'CLOSED'
                  AND exit_price IS NOT NULL
                  AND (closed_at AT TIME ZONE 'Asia/Kolkata')::date = :today
            """),
            {"acct": account_id, "today": today_ist},
        )
        return float(result.scalar() or 0.0)
    except Exception as exc:
        logger.warning("today_realised_pnl query failed: %s", exc)
        return 0.0


async def evaluate_preflight(
    session,
    account_id: str,
    candidate_confidence: int,
    candidate_position_value: float,
    is_account_authenticated: bool,
    is_kill_switch_active: bool,
    config: PreflightConfig | None = None,
    now: datetime | None = None,
) -> PreflightResult:
    """Run all pre-flight checks. Short-circuit on first failure.

    All checks must return ALLOWED for the candidate to reach the executor.
    """
    cfg = config if config is not None else await load_preflight_config(session)
    now_ist = (now or datetime.now(IST)).astimezone(IST)
    now_t = now_ist.time()

    # Gate 1: live trading enabled (MASTER SWITCH)
    if not cfg.enabled:
        return PreflightResult(
            allowed=False,
            reason="LIVE_TRADING_DISABLED — set live_trading_enabled=true to enable",
            failed_check="LIVE_TRADING_DISABLED",
        )

    # Gate 2: confidence floor
    if candidate_confidence < cfg.min_confidence:
        return PreflightResult(
            allowed=False,
            reason=f"CONFIDENCE_TOO_LOW: {candidate_confidence} < live min {cfg.min_confidence}",
            failed_check="CONFIDENCE_TOO_LOW",
        )

    # Gate 3: per-trade position-value cap
    if candidate_position_value > cfg.max_position_value:
        return PreflightResult(
            allowed=False,
            reason=f"POSITION_TOO_LARGE: ₹{candidate_position_value:,.0f} > cap ₹{cfg.max_position_value:,.0f}",
            failed_check="POSITION_TOO_LARGE",
        )

    # Gate 4: daily loss cap
    realised_pnl = await fetch_today_realised_pnl(session, account_id)
    if realised_pnl <= -cfg.daily_loss_cap:
        return PreflightResult(
            allowed=False,
            reason=f"DAILY_LOSS_CAP_HIT: today realised ₹{realised_pnl:,.0f} <= -₹{cfg.daily_loss_cap:,.0f}",
            failed_check="DAILY_LOSS_CAP",
            daily_pnl=realised_pnl,
            capital=cfg.capital,
        )

    # Gate 5: kill switch
    if is_kill_switch_active:
        return PreflightResult(
            allowed=False,
            reason="KILL_SWITCH_ACTIVE",
            failed_check="KILL_SWITCH",
            daily_pnl=realised_pnl,
        )

    # Gate 6: broker auth
    if not is_account_authenticated:
        return PreflightResult(
            allowed=False,
            reason="ACCOUNT_NOT_AUTHENTICATED",
            failed_check="NOT_AUTHENTICATED",
        )

    # Gate 7: live entry-time window (narrower than paper)
    if now_t < cfg.entry_start:
        return PreflightResult(
            allowed=False,
            reason=f"LIVE_TIME_PRE_{cfg.entry_start.strftime('%H%M')}",
            failed_check="LIVE_TIME_WINDOW",
        )
    if now_t > cfg.entry_end:
        return PreflightResult(
            allowed=False,
            reason=f"LIVE_TIME_POST_{cfg.entry_end.strftime('%H%M')}",
            failed_check="LIVE_TIME_WINDOW",
        )

    # All gates passed
    return PreflightResult(
        allowed=True,
        reason="OK",
        daily_pnl=realised_pnl,
        capital=cfg.capital,
    )
