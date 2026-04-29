"""Multi-timeframe (MTF) confirmation gate.

For lower-timeframe (5M, 15M) entries, require confirmation from the 1H
timeframe. A 5M LONG that disagrees with the 1H trend is the kind of
counter-trend trade that often produces our AUTO_SQUAREOFF drift losers.

Confirmation rules (any-of):
  - 1H EMA alignment matches direction (EMA fast > EMA slow for LONG;
    fast < slow for SHORT).
  - 1H confidence score (provided by caller) >= `min_1h_confidence`.

If neither holds, the trade is blocked.

For 1H trades themselves, MTF is a no-op (always allowed).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MTFConfig:
    """Configuration for multi-timeframe confirmation."""

    enabled: bool = True
    min_1h_confidence: int = 60
    require_for_timeframes: tuple[str, ...] = ("5M", "15M")

    @classmethod
    def defaults(cls) -> "MTFConfig":
        return cls()


@dataclass(frozen=True)
class MTFResult:
    """Result of MTF confirmation check."""

    allowed: bool
    reason: str


def check_mtf_confirmation(
    timeframe: str,
    direction: str,
    one_h_ema_fast: float | None,
    one_h_ema_slow: float | None,
    one_h_confidence: int | None,
    config: MTFConfig | None = None,
) -> MTFResult:
    """Decide if the trade has MTF confirmation.

    Args:
        timeframe: The candidate trade's timeframe ("5M", "15M", "1H").
        direction: "LONG" or "SHORT".
        one_h_ema_fast / one_h_ema_slow: latest 1H EMA values (e.g. 9 and 20).
        one_h_confidence: latest 6-dim confidence score on the 1H of this symbol.
    """
    cfg = config if config is not None else MTFConfig.defaults()

    if not cfg.enabled:
        return MTFResult(True, "MTF_DISABLED")

    if timeframe.upper() not in {tf.upper() for tf in cfg.require_for_timeframes}:
        # 1H trades and any other timeframes not in the gated list pass through
        return MTFResult(True, "MTF_NOT_REQUIRED")

    direction_u = direction.upper()
    if direction_u not in ("LONG", "SHORT"):
        return MTFResult(False, "INVALID_DIRECTION")

    # Path 1: EMA alignment confirmation
    ema_ok = False
    if one_h_ema_fast is not None and one_h_ema_slow is not None:
        if direction_u == "LONG" and one_h_ema_fast > one_h_ema_slow:
            ema_ok = True
        elif direction_u == "SHORT" and one_h_ema_fast < one_h_ema_slow:
            ema_ok = True

    # Path 2: 1H confidence threshold
    conf_ok = (
        one_h_confidence is not None
        and one_h_confidence >= cfg.min_1h_confidence
    )

    if ema_ok or conf_ok:
        reason_bits = []
        if ema_ok:
            reason_bits.append("ema_aligned")
        if conf_ok:
            reason_bits.append(f"1h_conf={one_h_confidence}")
        return MTFResult(True, f"MTF_OK({','.join(reason_bits)})")

    return MTFResult(
        False,
        f"MTF_DISAGREE: 1H EMA fast={one_h_ema_fast}, slow={one_h_ema_slow}, "
        f"conf={one_h_confidence} < {cfg.min_1h_confidence}",
    )
