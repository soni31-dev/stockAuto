"""Scan wiring fixes: FII/DII into scoring, watchlist priority, 4H window,
NSE-dated FII/DII rows, limiter reserve, manual watchlist refresh route."""

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from backend.core.fii_dii_bias import (
    FIIDIIBias,
    FIIDIIBiasClassifier,
    FIIDIIBiasConfig,
    resolve_effective_bias,
)


def _rows(nets):
    start = date(2026, 11, 2)
    return [
        SimpleNamespace(data_date=start + timedelta(days=i),
                        fii_net_cr=Decimal(str(f)), dii_net_cr=Decimal(str(d)))
        for i, (f, d) in enumerate(nets)
    ]


class TestResolveEffectiveBias:
    def test_insufficient_history(self):
        assert resolve_effective_bias(_rows([(100, 100)] * 3)) is None

    def test_persistent_bias_is_confirmed(self):
        # Steady strong two-sided buying for many days -> same combined bias
        # each day, so the persistence rule (2 days) confirms it.
        res = resolve_effective_bias(_rows([(2000, 1500)] * 10))
        assert res.is_confirmed is True
        assert res.effective_bias == res.combined_bias
        assert res.effective_bias in (FIIDIIBias.BULLISH, FIIDIIBias.BULLISH_STRONG)

    def test_fresh_classifier_alone_would_never_confirm(self):
        # The bug this replay fixes: one classify() call on a new classifier.
        rows = _rows([(2000, 1500)] * 10)
        single = FIIDIIBiasClassifier(FIIDIIBiasConfig.defaults()).classify(rows[-5:])
        assert single.is_confirmed is False
        assert single.effective_bias == FIIDIIBias.NEUTRAL

    def test_bias_change_on_last_day_is_not_yet_confirmed(self):
        nets = [(2000, 1500)] * 9 + [(-9000, -9000)]
        res = resolve_effective_bias(_rows(nets))
        assert res.is_confirmed is False
        assert res.effective_bias == FIIDIIBias.NEUTRAL


class TestFiiDiiPoints:
    def test_none_bias_means_dimension_missing(self):
        from backend.api.routes.paper_trading import _fii_dii_points
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster
        assert _fii_dii_points(None, FIIDIIAdjuster(), "LONG") is None

    def test_aligned_and_counter(self):
        from backend.api.routes.paper_trading import _fii_dii_points
        from backend.core.fii_dii_adjustment import FIIDIIAdjuster
        adj = FIIDIIAdjuster()
        assert _fii_dii_points(FIIDIIBias.BULLISH_STRONG, adj, "LONG") > 0
        assert _fii_dii_points(FIIDIIBias.BULLISH_STRONG, adj, "SHORT") < 0
        assert _fii_dii_points(FIIDIIBias.NEUTRAL, adj, "LONG") == 0

    def test_integrate_uses_six_dimensions(self):
        from backend.core.dimension_integration_engine import DimensionIntegrationEngine
        eng = DimensionIntegrationEngine()
        kw = dict(order_flow=20, ema=18, rsi=14, macd=14, sr_vwap=8)
        five = eng.integrate("X", "5M", **kw)
        six = eng.integrate("X", "5M", **kw, fii_dii=10)
        assert five.dimensions_available == 5
        assert six.dimensions_available == 6
        assert six.final_score > five.final_score  # strong alignment lifts


class TestNseDate:
    def test_parse(self):
        from backend.services.fii_dii_scraper import _parse_nse_date
        assert _parse_nse_date("11-Mar-2026") == date(2026, 3, 11)
        assert _parse_nse_date("") is None
        assert _parse_nse_date("2026-03-11") is None

    def test_row_uses_nse_date_not_run_date(self):
        from backend.services.fii_dii_scraper import FIIDIIScraper, FIIDIIScraperConfig
        scraper = FIIDIIScraper(FIIDIIScraperConfig.defaults())
        data = [
            {"category": "FII/FPI *", "date": "05-Dec-2026",
             "buyValue": 1, "sellValue": 2, "netValue": -1},
            {"category": "DII *", "date": "05-Dec-2026",
             "buyValue": 3, "sellValue": 1, "netValue": 2},
        ]
        # Run on Sunday the 7th: the row must still be dated Friday the 5th.
        res = scraper._parse_response(data, date(2026, 12, 7))
        assert res.success is True
        assert res.data_date == date(2026, 12, 5)


class TestWatchlistPriority:
    def test_picks_first_then_rest_in_order(self):
        from backend.api.routes.paper_trading import order_by_priority
        universe = ["A", "B", "C", "D", "E"]
        assert order_by_priority(universe, ["D", "B"]) == ["D", "B", "A", "C", "E"]

    def test_unknown_and_duplicate_picks_ignored(self):
        from backend.api.routes.paper_trading import order_by_priority
        assert order_by_priority(["A", "B"], ["Z", "B", "B"]) == ["B", "A"]

    def test_nothing_added_or_dropped(self):
        from backend.api.routes.paper_trading import order_by_priority
        universe = [f"S{i}" for i in range(74)]
        out = order_by_priority(universe, ["S70", "S3", "X"])
        assert sorted(out) == sorted(universe)


class TestFourHourWindow:
    def test_4h_window_supports_20_bar_ema(self):
        from backend.api.routes.paper_trading import SCAN_TF_WINDOWS
        minutes, days = SCAN_TF_WINDOWS["4H"]
        assert minutes == 240
        # ~2 bars per session; 30 calendar days ~ 20+ sessions -> 40+ bars.
        assert days >= 30


class TestLimiterReserve:
    def test_bulk_stops_short_leaving_room_for_event_loop(self):
        from backend.services.fyers_rate_limiter import SlidingWindowLimiter
        lim = SlidingWindowLimiter(40)
        for _ in range(30):
            assert lim.try_acquire(limit=30) == 0.0
        assert lim.try_acquire(limit=30) > 0       # bulk must wait
        assert lim.try_acquire() == 0.0            # event loop still gets a slot


class TestWatchlistRefreshRoute:
    def test_route_registered(self):
        from backend.api.routes.watchlist import router
        assert any(
            r.path == "/watchlist/refresh" and "POST" in r.methods for r in router.routes
        )
