"""The "Partial exit at 1R" setting: the filter and the exits must agree."""

from dataclasses import replace
from datetime import datetime
from decimal import Decimal as D

import pytest

from backend.core.charges import costs_with_exits, intraday_costs
from backend.core.trade_gate import Skip, TradePlan, outcome_at_target
from backend.core.trading_settings import InvalidSettings, parse_settings
from tests.market_sim import ACCOUNT_ID, IST, SETTINGS, SimulatedDay, reset_db, synthetic_candles
from tests.test_trade_gate import S, plan

LOOSE = replace(S, min_net_rr=D("1.0"))
ON = replace(LOOSE, partial_exit_1r=True)


class TestChargeFilter:
    def test_off_is_the_whole_position_to_the_target(self):
        p = plan(LOOSE)
        assert (p.quantity, p.charges, p.net_profit) == (100, D("10.86"), D("389.14"))

    def test_on_is_half_at_1r_and_half_at_the_target(self):
        p = plan(ON)
        # 50 @ +2 and 50 @ +4 = 300 gross. Buy 10,000; sell 5,100 + 5,200.
        # Brokerage 3 + 1.53 + 1.56 = 6.09; exchange 20,300 x 0.00297% = 0.60291;
        # STT 2.575; SEBI 0.0203; stamp 0.30; GST 18% x 6.69291 = 1.2047 -> 10.79.
        assert (p.quantity, p.charges, p.net_profit) == (100, D("10.79"), D("289.21"))

    def test_three_orders_pay_brokerage_three_times(self):
        """Visible once orders are big enough for the flat Rs 20."""
        three = costs_with_exits(100, [(102, 5000), (104, 5000)], "LONG").charges
        two = intraday_costs(100, 103, 10000, "LONG").charges
        assert three - two == D("23.60")     # one more Rs 20 + 18% GST

    def test_the_filter_charges_for_all_three(self):
        _, charges, _ = outcome_at_target("LONG", 100, 98, 10000, True)
        assert charges == costs_with_exits(100, [(102, 5000), (104, 5000)], "LONG").charges
        assert charges != intraday_costs(100, 103, 10000, "LONG").charges

    def test_passes_with_off_but_fails_with_on(self):
        for field, value, code in (("min_net_profit", D(300), "net_profit"),
                                   ("min_net_rr", D("1.5"), "net_rr")):
            assert isinstance(plan(replace(LOOSE, **{field: value})), TradePlan)
            result = plan(replace(ON, **{field: value}))
            assert isinstance(result, Skip) and (result.stage, result.code) == ("charges", code)

    def test_reward_risk_uses_the_same_basis(self):
        off, on = plan(LOOSE), plan(ON)
        assert off.net_loss == on.net_loss      # a loser is stopped out whole
        assert off.net_rr == (off.net_profit / off.net_loss).quantize(D("0.01"))
        assert on.net_rr == (on.net_profit / on.net_loss).quantize(D("0.01"))
        assert on.net_rr < D("1.5") < off.net_rr

    def test_short(self):
        gross, charges, net = outcome_at_target("SHORT", 100, 102, 100, True)
        assert gross == 300 and net == gross - charges

    @pytest.mark.parametrize("qty,gross", [(1, 4), (2, 6), (3, 10)])
    def test_odd_quantities(self, qty, gross):
        """The smaller half goes at 1R; one share can't be split."""
        assert outcome_at_target("LONG", 100, 98, qty, True)[0] == gross


class TestSetting:
    def test_default_off(self):
        assert parse_settings(SETTINGS).partial_exit_1r is False

    @pytest.mark.parametrize("value,expected", [(True, True), (False, False), ("true", True), ("False", False)])
    def test_values(self, value, expected):
        assert parse_settings({**SETTINGS, "partial_exit_1r": value}).partial_exit_1r is expected

    @pytest.mark.parametrize("bad", ["maybe", 2, None, ""])
    def test_bad(self, bad):
        with pytest.raises(InvalidSettings) as exc:
            parse_settings({**SETTINGS, "partial_exit_1r": bad})
        assert set(exc.value.errors) == {"partial_exit_1r"}


@pytest.mark.database
class TestSaved:
    async def test_per_profile_and_audited(self, db):
        from tests.test_trading_settings import CONFIRM, call
        path = f"/{ACCOUNT_ID}/PAPER"
        r = await call("PUT", path, {"values": {**SETTINGS, "partial_exit_1r": True}})
        assert r.status_code == 200 and r.json()["partial_exit_1r"] is True
        r = await call("PUT", f"/{ACCOUNT_ID}/LIVE", {"values": SETTINGS, "confirm": CONFIRM})
        assert r.json()["partial_exit_1r"] is False
        saved = (await call("GET")).json()["accounts"]
        mine = next(a for a in saved if a["account_id"] == ACCOUNT_ID)
        assert (mine["paper"]["partial_exit_1r"], mine["live"]["partial_exit_1r"]) == (True, False)

        await call("PUT", path, {"values": {**SETTINGS, "partial_exit_1r": False}})
        changes = (await call("GET", f"/{ACCOUNT_ID}/audit")).json()["changes"]
        assert (changes[0]["field"], changes[0]["old_value"], changes[0]["new_value"]) == (
            "partial_exit_1r", "True", "False")


@pytest.mark.database
class TestPaperExits:
    """Through the real scan."""

    @pytest.fixture
    async def sim(self, monkeypatch):
        from backend.database import close_engine
        from backend.services.stock_universe import EXPANDED_UNIVERSE
        await reset_db()
        day = SimulatedDay({s: synthetic_candles(s, 1) for s in EXPANDED_UNIVERSE[:20]})
        day.install(monkeypatch)
        yield day
        await reset_db()
        await close_engine()

    async def _at(self, sim, r, partial):
        """A position now ``r`` times its risk in profit, after a scan."""
        from backend.database import get_async_session
        from backend.models.paper_position import PaperPosition
        from tests.market_sim import paper_rows
        symbol = sim.symbols[0]
        sim.now = sim.now.replace(hour=15)
        ltp = sim.fyers.quotes({"symbols": symbol})["d"][0]["v"]["lp"]
        entry = ltp / (1 + 0.02 * r)        # 1R is 2%
        async with get_async_session() as s:
            s.add(PaperPosition(
                owner_account_id=ACCOUNT_ID, symbol=symbol, timeframe="15M", direction="LONG",
                quantity=10, entry_price=entry, current_price=entry, stop_loss=entry * 0.98,
                target_price=entry * 1.04, status="OPEN", slippage_applied=0.05,
                entry_time=datetime.now(IST), partial_exit_1r=partial))
            await s.commit()
        await sim.scan_at(15, 0)            # past the cutoff: manages positions only
        return await paper_rows()

    async def test_off_sells_nothing_at_1r(self, sim):
        [row] = await self._at(sim, 1.2, partial=False)
        assert row.quantity == 10 and row.exit_reason != "PARTIAL_1R"

    async def test_on_sells_half_at_1r(self, sim):
        rest, half = await self._at(sim, 1.2, partial=True)
        assert (half.exit_reason, half.quantity, half.status) == ("PARTIAL_1R", 5, "CLOSED")
        assert rest.quantity == 5 and rest.stop_loss >= rest.entry_price

    @pytest.mark.parametrize("partial", [True, False])
    async def test_below_1r_nothing_happens(self, sim, partial):
        [row] = await self._at(sim, 0.9, partial)
        assert row.quantity == 10

    @pytest.mark.parametrize("partial", [True, False])
    async def test_all_of_it_goes_at_the_target(self, sim, partial):
        [row] = await self._at(sim, 2.0, partial)
        assert (row.quantity, row.exit_reason) == (10, "TARGET_2R")

    async def test_new_trades_remember_the_setting_they_were_opened_with(self, sim, monkeypatch):
        from types import SimpleNamespace
        from backend.core.dimension_integration_engine import DimensionIntegrationEngine
        from tests.market_sim import paper_rows
        monkeypatch.setattr(DimensionIntegrationEngine, "integrate",
                            lambda self, **kw: SimpleNamespace(final_score=90))
        await reset_db({**SETTINGS, "partial_exit_1r": True, "min_net_rr": 1})
        await sim.scan_at(11, 0)
        trades = await paper_rows()
        assert trades and all(r.partial_exit_1r for r in trades)


from tests.test_trading_settings import db  # noqa: E402, F401  (fixture)
