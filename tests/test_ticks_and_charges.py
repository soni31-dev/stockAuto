"""Exchange-valid prices and net P&L."""

from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from backend.services import symbol_master
from backend.core.charges import intraday_costs
from backend.core.live_executor import LiveTradeRequest, _build_sl_order
from backend.core.tick_size import round_stop, round_to_tick, set_ticks, tick_for


@pytest.fixture(autouse=True)
def no_symbol_master():
    set_ticks({})
    yield
    set_ticks({})


# Real rows from NSE_CM.csv, 2026-12-10.
MASTER = """\
101000000014366,VODAFONE IDEA LIMITED,0,1,0.01,INE669E01016,0915-1540|1815-1915:,2026-12-10,,NSE:IDEA-EQ,10,10,14366,IDEA,14366,-1.0,XX,101000000014366,None,1,2.8
101000000010999,MARUTI SUZUKI INDIA LTD.,0,1,1.0,INE585B01010,0915-1540|1815-1915:,2026-12-10,,NSE:MARUTI-EQ,10,10,10999,MARUTI,10999,-1.0,XX,101000000010999,None,1,3.6
10100000003045,STATE BANK OF INDIA,0,1,0.1,INE062A01020,0915-1540|1815-1915:,2026-12-10,,NSE:SBIN-EQ,10,10,3045,SBIN,3045,-1.0,XX,10100000003045,None,1,3.7
"""


class TestSymbolMaster:
    def test_parse_real_rows(self):
        assert symbol_master.parse(MASTER) == {
            "NSE:IDEA-EQ": D("0.01"), "NSE:MARUTI-EQ": D("1"), "NSE:SBIN-EQ": D("0.1")}

    @pytest.mark.parametrize("tick", ["", "abc", "0", "-0.05", "NaN", "Infinity"])
    def test_unusable_ticks_skipped(self, tick):
        assert symbol_master.parse(MASTER.replace(",0.01,", f",{tick},")).keys() == {
            "NSE:MARUTI-EQ", "NSE:SBIN-EQ"}

    def test_junk_is_not_a_symbol_master(self):
        assert symbol_master.parse("<html>blocked</html>") == {}

    async def _load(self, monkeypatch, download):
        monkeypatch.setattr(symbol_master, "_download", download)
        monkeypatch.setattr(symbol_master, "_MIN_SYMBOLS", 3)
        monkeypatch.setattr(symbol_master, "_RETRY_SECONDS", 0)
        return await symbol_master.load_symbol_master()

    async def test_loaded_tick_beats_the_price_tier(self, monkeypatch, caplog):
        async def ok():
            return MASTER
        assert await self._load(monkeypatch, ok) is True
        # SBIN at 900 would be 0.05 by tier; the master says 0.10.
        assert tick_for("NSE:SBIN-EQ", 900) == D("0.1")
        assert round_to_tick("NSE:SBIN-EQ", 900.04) == D("900.0")
        assert "NSE tier" not in caplog.text

    async def test_retries_then_succeeds(self, monkeypatch):
        calls = []

        async def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise OSError("timeout")
            return MASTER
        assert await self._load(monkeypatch, flaky) is True and len(calls) == 3

    @pytest.mark.parametrize("body", [MASTER.splitlines()[0], "", "<html></html>"])
    async def test_bad_download_keeps_previous_ticks(self, monkeypatch, body):
        set_ticks({"NSE:X-EQ": D("0.5")})

        async def bad():
            return body
        assert await self._load(monkeypatch, bad) is False
        assert tick_for("NSE:X-EQ", 100) == D("0.5")


class TestTierFallback:
    @pytest.mark.parametrize("price,tick", [
        (11.68, "0.01"), (249.99, "0.01"), (250, "0.05"), (1000, "0.05"),
        (1000.1, "0.10"), (6000, "0.50"), (12000, "1"), (25000, "5"),
    ])
    def test_tiers(self, price, tick):
        assert tick_for("NSE:X-EQ", price) == D(tick)

    def test_warns_once_per_symbol_until_reload(self, caplog):
        for _ in range(3):
            tick_for("NSE:X-EQ", 100)
        assert caplog.text.count("NSE:X-EQ") == 1
        tick_for("NSE:Y-EQ", 100)
        assert "NSE:Y-EQ" in caplog.text


def test_stop_never_rounds_tighter():
    set_ticks({"X": D("0.05")})
    assert round_stop("X", 100.03, "LONG") == D("100.00")    # below the price
    assert round_stop("X", 100.03, "SHORT") == D("100.05")   # above the price
    assert round_stop("X", 100.05, "LONG") == round_stop("X", 100.05, "SHORT") == D("100.05")


@pytest.mark.parametrize("direction,expected", [("LONG", 99.1), ("SHORT", 99.2)])
def test_live_sl_order_uses_the_symbols_tick(direction, expected):
    set_ticks({"NSE:X-EQ": D("0.1")})
    req = LiveTradeRequest("a", "NSE:X-EQ", "15M", direction, 1, 100.0, 99.1749, "p", 80)
    assert _build_sl_order(req)["stopPrice"] == expected


class TestCharges:
    """Expected values worked out by hand, not with the code under test."""

    def test_brokerage_below_the_cap(self):
        # Long 100 @ 500 -> 510. Buy 50,000; sell 51,000; turnover 101,000.
        #   brokerage  0.03%: 15.00 + 15.30            = 30.30
        #   STT        0.025% of 51,000                = 12.75
        #   exchange   0.00297% of 101,000             =  2.9997
        #   SEBI       Rs 10/crore of 101,000          =  0.101
        #   stamp      0.003% of 50,000                =  1.50
        #   GST        18% of (30.30 + 2.9997)         =  5.993946
        #                                        total = 53.644646
        assert intraday_costs(500, 510, 100, "LONG").charges == D("53.64")

    def test_brokerage_capped_at_20_per_order(self):
        # Long 1000 @ 1000 -> 1010. Buy 10,00,000; sell 10,10,000; turnover 20,10,000.
        #   brokerage  20 + 20 = 40; STT 252.50; exchange 59.697; SEBI 2.01;
        #   stamp 30; GST 18% of 99.697 = 17.94546           total = 402.15246
        assert intraday_costs(1000, 1010, 1000, "LONG").charges == D("402.15")

    def test_short_swaps_buy_and_sell_sides(self):
        # Short 100 @ 510 -> 500 has the same buy and sell values as the first case.
        assert intraday_costs(510, 500, 100, "SHORT").charges == D("53.64")
        # Short 100 @ 500 -> 510: sell 50,000 (STT 12.50), buy 51,000 (stamp 1.53)
        #   30.30 + 12.50 + 2.9997 + 0.101 + 1.53 + 5.993946 = 53.424646
        assert intraday_costs(500, 510, 100, "SHORT").charges == D("53.42")

    def test_slippage_is_separate(self):
        assert intraday_costs(500, 510, 100, "LONG").slippage == D("50.50")  # 0.05% of 1,01,000

    def test_rates_come_from_config(self, monkeypatch):
        from backend.core.config import Settings
        monkeypatch.setenv("CHARGE_BROKERAGE_FLAT", "0")
        monkeypatch.setenv("CHARGE_GST_PCT", "0")
        # 53.644646 - 30.30 brokerage - 5.993946 GST = 17.3507
        rates = Settings(_env_file=None)
        assert intraday_costs(500, 510, 100, "LONG", rates).charges == D("17.35")


def test_closed_trades_record_charges_and_net_pnl():
    from backend.core.charges import record_closed_trade_costs
    p = SimpleNamespace(status="OPEN", exit_price=None, entry_price=500.0, quantity=100,
                        direction="LONG", pnl=1000.0, charges=None, net_pnl=None)
    record_closed_trade_costs(p)
    assert p.charges is None
    p.status, p.exit_price = "CLOSED", 510.0
    record_closed_trade_costs(p)
    assert (p.charges, p.net_pnl) == (53.64, 946.36)


class TestMissingSymbols:
    async def test_warns_about_each_one(self, caplog):
        from backend.services.stock_universe import EXPANDED_UNIVERSE
        listed = dict.fromkeys(EXPANDED_UNIVERSE, D("0.05"))
        del listed["NSE:SBIN-EQ"]
        missing = await symbol_master.warn_missing_symbols(listed)
        assert missing == ["NSE:SBIN-EQ"]
        assert "NSE:SBIN-EQ is not in the FYERS symbol master" in caplog.text

    async def test_runs_on_every_load(self, monkeypatch, caplog):
        async def ok():
            return MASTER
        monkeypatch.setattr(symbol_master, "_download", ok)
        monkeypatch.setattr(symbol_master, "_MIN_SYMBOLS", 3)
        assert await symbol_master.load_symbol_master()
        assert "NSE:TCS-EQ is not in the FYERS symbol master" in caplog.text

    def test_dead_symbols_replaced(self):
        from backend.services.stock_universe import EXPANDED_UNIVERSE
        assert not {"NSE:TATAMOTORS-EQ", "NSE:LTIM-EQ"} & set(EXPANDED_UNIVERSE)
        assert {"NSE:TMPV-EQ", "NSE:TMCV-EQ", "NSE:LTM-EQ"} <= set(EXPANDED_UNIVERSE)
