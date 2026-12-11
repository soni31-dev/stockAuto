"""Exchange-valid prices and net P&L."""

from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from backend.core.charges import ChargeRates, intraday_costs
from backend.core.live_executor import LiveTradeRequest, _build_sl_order
from backend.core.tick_size import round_stop, round_to_tick, tick_for


@pytest.mark.parametrize("price,tick", [
    (11.68, "0.05"), (500, "0.05"), (849, "0.05"),
    (900, "0.10"),      # near the 1000 edge: 0.10 is valid either side
    (1400, "0.10"), (6000, "0.50"), (12000, "1"), (25000, "5"),
])
def test_tick_bands(price, tick):
    assert tick_for(price) == D(tick)


@pytest.mark.parametrize("price", [11.683, 99.99, 512.37, 999.97, 1403.333, 4999.9, 10000.1])
def test_rounded_price_is_a_multiple_of_5_paise_and_its_tick(price):
    r = round_to_tick(price)
    assert r % D("0.05") == 0
    assert r % tick_for(price) == 0
    assert abs(r - D(str(price))) <= tick_for(price) / 2


def test_stop_never_rounds_tighter():
    assert round_stop(100.03, "LONG") == D("100.00")    # below the price
    assert round_stop(100.03, "SHORT") == D("100.05")   # above the price
    assert round_stop(100.05, "LONG") == round_stop(100.05, "SHORT") == D("100.05")


@pytest.mark.parametrize("direction,expected", [("LONG", 99.15), ("SHORT", 99.2)])
def test_live_sl_order_is_on_tick(direction, expected):
    req = LiveTradeRequest("a", "NSE:X-EQ", "15M", direction, 1, 100.0, 99.1749, "p", 80)
    assert _build_sl_order(req)["stopPrice"] == expected


def test_charges_hand_checked():
    # 100 @ 500 -> 510, long. buy 50,000 sell 51,000 turnover 101,000
    c = intraday_costs(500, 510, 100, "LONG", ChargeRates(slippage_per_side=D(0)))
    brokerage = D(15) + D("15.30")                       # 0.03% < Rs 20 on each leg
    exch, sebi = D(101000) * D("0.0000297"), D(101000) * D("0.000001")
    expected = (brokerage + exch + sebi) * D("1.18") + D(51000) * D("0.00025") + D(50000) * D("0.00003")
    assert c.charges == expected.quantize(D("0.01"))
    assert c.slippage == 0


def test_brokerage_is_capped_per_order():
    free = dict(stt_sell=D(0), exchange_txn=D(0), sebi=D(0), stamp_buy=D(0), gst=D(0))
    assert intraday_costs(1000, 1000, 1000, "LONG", ChargeRates(**free)).charges == D("40.00")


def test_short_pays_stt_on_entry_leg():
    free = dict(brokerage_flat=D(0), exchange_txn=D(0), sebi=D(0), stamp_buy=D(0))
    assert intraday_costs(200, 100, 100, "SHORT", ChargeRates(**free)).charges == D("5.00")
    assert intraday_costs(200, 100, 100, "LONG", ChargeRates(**free)).charges == D("2.50")


def test_net_pnl_fields():
    from backend.api.routes.paper_trading import _net_pnl_fields
    p = SimpleNamespace(status="CLOSED", exit_price=510.0, entry_price=500.0,
                        quantity=100, direction="LONG", pnl=1000.0)
    f = _net_pnl_fields(p)
    assert f["gross_pnl"] == 1000.0
    assert f["net_pnl"] == round(1000.0 - f["charges"] - f["slippage_cost"], 2) < 1000.0
    p.status = "OPEN"
    assert _net_pnl_fields(p)["net_pnl"] is None
