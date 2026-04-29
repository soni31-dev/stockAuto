"""Volume profile — price-level histogram with POC, VAH, VAL.

Builds a histogram of how much volume traded at each price bucket over a
window of candles. Identifies:

  - POC (Point of Control) : price bucket with the maximum volume
  - VAH (Value Area High)  : upper boundary of the 70% value area
  - VAL (Value Area Low)   : lower boundary of the 70% value area

These act as natural support/resistance. The trading filter uses them to
detect "fake breakouts into high-volume rejection zones":

  - LONG entry whose 1R target lands inside a higher HVN → likely to fail
    (strong supply waiting). Block or penalize.
  - LONG entry with clear void above (low-volume runway) → can run freely.

Pure algorithmic module. Unit-testable without DB.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VolumeProfileConfig:
    """Configuration for volume-profile filter."""

    enabled: bool = True
    bucket_size_pct: float = 0.001          # 0.1% of price per bucket
    value_area_pct: float = 0.70            # 70% of total volume
    hvn_threshold_multiplier: float = 1.5   # bucket >= 1.5× avg = HVN
    rejection_zone_pct: float = 0.005       # 0.5% above target counts as "near HVN"

    @classmethod
    def defaults(cls) -> "VolumeProfileConfig":
        return cls()


@dataclass(frozen=True)
class VolumeProfile:
    """Computed profile: histogram + POC/VAH/VAL."""

    poc_price: float
    vah_price: float
    val_price: float
    total_volume: int
    bucket_size: float
    histogram: list[tuple[float, int]]   # sorted (price, volume) ascending

    def is_high_volume_node(
        self, price: float, config: VolumeProfileConfig | None = None,
    ) -> bool:
        """Return True if a price level coincides with a high-volume node."""
        if not self.histogram:
            return False
        cfg = config if config is not None else VolumeProfileConfig.defaults()
        avg_vol = self.total_volume / len(self.histogram)
        threshold = avg_vol * cfg.hvn_threshold_multiplier
        # Find the closest bucket
        for bp, bv in self.histogram:
            if abs(price - bp) <= self.bucket_size:
                return bv >= threshold
        return False


@dataclass(frozen=True)
class VolumeProfileDecision:
    """Decision for a candidate trade based on its 1R target landing zone."""

    allowed: bool
    confidence_delta: int
    reason: str
    poc_distance_pct: float | None = None
    target_in_hvn: bool = False


def build_profile(
    candles: list,
    config: VolumeProfileConfig | None = None,
) -> VolumeProfile | None:
    """Build a volume profile from a list of candle-like objects.

    Each candle must expose: high, low, close, volume.
    Distributes each candle's volume uniformly across its high-low range.

    Returns None if input is empty / invalid.
    """
    cfg = config if config is not None else VolumeProfileConfig.defaults()
    if not candles:
        return None

    # Determine bucket size from the most recent close
    last_close = float(getattr(candles[-1], "close", 0))
    if last_close <= 0:
        return None
    bucket_size = last_close * cfg.bucket_size_pct
    if bucket_size <= 0:
        return None

    # Build histogram
    histogram: dict[float, int] = {}
    total = 0
    for c in candles:
        try:
            h = float(getattr(c, "high"))
            low = float(getattr(c, "low"))
            v = int(getattr(c, "volume") or 0)
        except (AttributeError, ValueError, TypeError):
            continue
        if v <= 0 or h <= 0 or low <= 0 or h < low:
            continue

        # Number of buckets the candle range covers
        n_buckets = max(1, int((h - low) / bucket_size) + 1)
        per_bucket = v / n_buckets
        # Distribute volume across the buckets in [low, h]
        price = low
        for _ in range(n_buckets):
            bucket = round(price / bucket_size) * bucket_size
            histogram[bucket] = histogram.get(bucket, 0) + int(per_bucket)
            price += bucket_size
        total += v

    if not histogram or total == 0:
        return None

    # Sort histogram by price
    sorted_hist = sorted(histogram.items(), key=lambda kv: kv[0])

    # POC = highest-volume bucket
    poc_price, _ = max(sorted_hist, key=lambda kv: kv[1])

    # Value area = expand from POC until cumulative volume >= 70%
    value_target = total * cfg.value_area_pct
    poc_idx = next(i for i, (p, _) in enumerate(sorted_hist) if p == poc_price)
    cum_vol = sorted_hist[poc_idx][1]
    lo_idx = hi_idx = poc_idx

    while cum_vol < value_target and (lo_idx > 0 or hi_idx < len(sorted_hist) - 1):
        next_below = sorted_hist[lo_idx - 1][1] if lo_idx > 0 else -1
        next_above = sorted_hist[hi_idx + 1][1] if hi_idx < len(sorted_hist) - 1 else -1
        if next_above >= next_below and hi_idx < len(sorted_hist) - 1:
            hi_idx += 1
            cum_vol += sorted_hist[hi_idx][1]
        elif lo_idx > 0:
            lo_idx -= 1
            cum_vol += sorted_hist[lo_idx][1]
        else:
            break

    val_price = sorted_hist[lo_idx][0]
    vah_price = sorted_hist[hi_idx][0]

    return VolumeProfile(
        poc_price=poc_price, vah_price=vah_price, val_price=val_price,
        total_volume=total, bucket_size=bucket_size,
        histogram=sorted_hist,
    )


def evaluate_target_zone(
    direction: str,
    entry_price: float,
    target_price: float,
    profile: VolumeProfile | None,
    config: VolumeProfileConfig | None = None,
) -> VolumeProfileDecision:
    """Decide whether a trade's 1R target lies in a high-volume rejection zone.

    Used as a soft signal: returns confidence_delta in [-10, +5]:
      - target inside an HVN  : -10 (likely to be rejected at the wall)
      - target near POC       : -5  (POC magnet)
      - target in clear void  : +5  (clean runway)
      - profile unavailable   :  0
    """
    cfg = config if config is not None else VolumeProfileConfig.defaults()
    if not cfg.enabled or profile is None:
        return VolumeProfileDecision(True, 0, "PROFILE_UNAVAILABLE")

    direction_u = direction.upper()
    if direction_u not in ("LONG", "SHORT"):
        return VolumeProfileDecision(True, 0, "INVALID_DIRECTION")

    if entry_price <= 0 or target_price <= 0:
        return VolumeProfileDecision(True, 0, "INVALID_PRICES")

    poc_distance_pct = abs(target_price - profile.poc_price) / target_price

    target_in_hvn = profile.is_high_volume_node(target_price, cfg)
    if target_in_hvn:
        return VolumeProfileDecision(
            True, -10,
            f"TARGET_IN_HVN: target={target_price:.2f} hits high-volume node",
            poc_distance_pct=poc_distance_pct, target_in_hvn=True,
        )

    # Target near POC (within 0.3%) — magnet effect
    if poc_distance_pct < 0.003:
        return VolumeProfileDecision(
            True, -5,
            f"NEAR_POC: target {poc_distance_pct*100:.2f}% from POC ₹{profile.poc_price:.2f}",
            poc_distance_pct=poc_distance_pct, target_in_hvn=False,
        )

    # Clean void check: is the area between entry and target low-volume?
    if direction_u == "LONG" and target_price > entry_price:
        # Check if target is above VAH (in low-volume territory)
        if target_price > profile.vah_price:
            return VolumeProfileDecision(
                True, +5,
                f"CLEAR_VOID_ABOVE: target above VAH ₹{profile.vah_price:.2f}",
                poc_distance_pct=poc_distance_pct, target_in_hvn=False,
            )
    elif direction_u == "SHORT" and target_price < entry_price:
        if target_price < profile.val_price:
            return VolumeProfileDecision(
                True, +5,
                f"CLEAR_VOID_BELOW: target below VAL ₹{profile.val_price:.2f}",
                poc_distance_pct=poc_distance_pct, target_in_hvn=False,
            )

    return VolumeProfileDecision(
        True, 0, "TARGET_IN_VALUE_AREA",
        poc_distance_pct=poc_distance_pct, target_in_hvn=False,
    )
