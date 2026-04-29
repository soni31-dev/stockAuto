"""Single-query loader for the Week 1-3 trade-quality filter config.

Loads all `trade_quality` rows from system_config and returns dataclass
instances for each filter module. Falls back to module defaults on any
parse error so the scan never crashes due to bad config.
"""

from __future__ import annotations

import logging

from backend.core.adaptive_blocklist import BlocklistConfig
from backend.core.daily_drawdown import DrawdownConfig
from backend.core.mtf_confirmation import MTFConfig
from backend.core.regime_pattern_score import RegimePatternConfig
from backend.core.sector_limits import SectorLimitConfig
from backend.core.smart_time_stop import SmartTimeStopConfig
from backend.core.symbol_cooldown import SymbolCooldownConfig
from backend.core.time_filter import TimeFilterConfig

logger = logging.getLogger(__name__)


def _b(params: dict, key: str, default: bool) -> bool:
    raw = params.get(key)
    if raw is None:
        return default
    return str(raw).strip().lower() in ("true", "1", "yes", "on")


def _i(params: dict, key: str, default: int) -> int:
    raw = params.get(key)
    if raw is None:
        return default
    try:
        return int(raw)
    except (ValueError, TypeError):
        logger.warning("Bad int for %s=%r, using %s", key, raw, default)
        return default


def _f(params: dict, key: str, default: float) -> float:
    raw = params.get(key)
    if raw is None:
        return default
    try:
        return float(raw)
    except (ValueError, TypeError):
        logger.warning("Bad float for %s=%r, using %s", key, raw, default)
        return default


def _s(params: dict, key: str, default: str) -> str:
    raw = params.get(key)
    if raw is None:
        return default
    return str(raw)


class TradeQualityConfig:
    """Aggregate config loaded from DB once per scan."""

    def __init__(
        self,
        blocklist: BlocklistConfig,
        time_filter: TimeFilterConfig,
        symbol_cooldown: SymbolCooldownConfig,
        smart_time_stop: SmartTimeStopConfig,
        drawdown: DrawdownConfig,
        mtf: MTFConfig,
        regime_pattern: RegimePatternConfig,
        sector: SectorLimitConfig,
    ) -> None:
        self.blocklist = blocklist
        self.time_filter = time_filter
        self.symbol_cooldown = symbol_cooldown
        self.smart_time_stop = smart_time_stop
        self.drawdown = drawdown
        self.mtf = mtf
        self.regime_pattern = regime_pattern
        self.sector = sector

    @classmethod
    def defaults(cls) -> "TradeQualityConfig":
        return cls(
            blocklist=BlocklistConfig.defaults(),
            time_filter=TimeFilterConfig.defaults(),
            symbol_cooldown=SymbolCooldownConfig.defaults(),
            smart_time_stop=SmartTimeStopConfig.defaults(),
            drawdown=DrawdownConfig.defaults(),
            mtf=MTFConfig.defaults(),
            regime_pattern=RegimePatternConfig.defaults(),
            sector=SectorLimitConfig.defaults(),
        )


async def load_trade_quality_config(session) -> TradeQualityConfig:
    """Load all trade_quality rows in a single query."""
    from sqlalchemy import text

    try:
        result = await session.execute(
            text(
                "SELECT parameter_name, parameter_value "
                "FROM system_config WHERE category = 'trade_quality'"
            )
        )
        params = {r.parameter_name: r.parameter_value for r in result.fetchall()}
    except Exception as exc:
        logger.warning("Failed to load trade_quality config (%s); using defaults", exc)
        return TradeQualityConfig.defaults()

    if not params:
        return TradeQualityConfig.defaults()

    blocklist = BlocklistConfig(
        enabled=_b(params, "adaptive_blocklist_enabled", True),
        lookback_trades=_i(params, "adaptive_blocklist_lookback_trades", 20),
        min_sample=_i(params, "adaptive_blocklist_min_sample", 10),
        min_winrate_pct=_f(params, "adaptive_blocklist_min_winrate_pct", 40.0),
        cooldown_days=_i(params, "adaptive_blocklist_cooldown_days", 5),
    )

    time_filter = TimeFilterConfig.from_strings(
        enabled=_b(params, "time_filter_enabled", True),
        entry_start_str=_s(params, "time_filter_entry_start", "09:30"),
        entry_end_str=_s(params, "time_filter_entry_end", "14:30"),
    )

    cooldown = SymbolCooldownConfig(
        enabled=_b(params, "symbol_cooldown_enabled", True),
        loss_r_threshold=_f(params, "symbol_cooldown_loss_r", 1.5),
        loss_pct_of_capital=_f(params, "symbol_cooldown_loss_pct", 0.01),
        cooldown_days=_i(params, "symbol_cooldown_days", 3),
    )

    smart_ts = SmartTimeStopConfig(
        enabled=_b(params, "smart_time_stop_enabled", True),
        min_candles_open=_i(params, "smart_time_stop_min_candles_open", 2),
        pnl_band_r=_f(params, "smart_time_stop_pnl_band_r", 0.5),
    )

    drawdown = DrawdownConfig(
        enabled=_b(params, "daily_drawdown_enabled", True),
        daily_loss_pct=_f(params, "daily_drawdown_loss_pct", 0.015),
        daily_warning_pct=_f(params, "daily_drawdown_warning_pct", 0.010),
    )

    mtf = MTFConfig(
        enabled=_b(params, "mtf_confirmation_enabled", True),
        min_1h_confidence=_i(params, "mtf_confirmation_min_1h_confidence", 60),
    )

    regime = RegimePatternConfig(
        enabled=_b(params, "regime_pattern_score_enabled", True),
        trending_breakout=_i(params, "regime_trending_breakout", 10),
        trending_continuation=_i(params, "regime_trending_continuation", 5),
        trending_reversal=_i(params, "regime_trending_reversal", -10),
        ranging_reversal=_i(params, "regime_ranging_reversal", 10),
        ranging_continuation=_i(params, "regime_ranging_continuation", -5),
        ranging_breakout=_i(params, "regime_ranging_breakout", -15),
        volatile_any=_i(params, "regime_volatile_any", -10),
    )

    sector = SectorLimitConfig(
        enabled=_b(params, "sector_limit_enabled", True),
        max_per_sector=_i(params, "sector_limit_max_per_sector", 1),
        max_per_direction=_i(params, "sector_limit_max_per_direction", 2),
    )

    return TradeQualityConfig(
        blocklist=blocklist,
        time_filter=time_filter,
        symbol_cooldown=cooldown,
        smart_time_stop=smart_ts,
        drawdown=drawdown,
        mtf=mtf,
        regime_pattern=regime,
        sector=sector,
    )
