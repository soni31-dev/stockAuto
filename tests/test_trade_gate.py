"""Sizing and the after-charges filter: every rule that can reject a trade."""

from dataclasses import replace
from decimal import Decimal as D

import pytest

from backend.core.charges import intraday_costs
from backend.core.trade_gate import AccountState, Skip, TradePlan, net_pnl, plan_trade
from backend.core.trading_settings import TradingSettings

S = TradingSettings(
    total_capital=D(30000), max_capital_per_trade=D(10000), min_trade_value=D(2000),
    daily_loss_limit=D(1000), max_risk_per_trade=D(300), max_open_positions=3,
    max_trades_per_day=10, min_net_profit=D(50), min_net_rr=D("1.5"), confidence_threshold=70,
)
FRESH = AccountState()


def plan(settings=S, state=FRESH, direction="LONG", entry=100, stop=98, confidence=80, **kw):
    return plan_trade(settings, state, direction=direction, entry=entry, stop=stop,
                      confidence=confidence, **kw)


def code(result):
    assert isinstance(result, Skip), result
    return result.code


class TestGoodTrade:
    def test_plan(self):
        p = plan()
        assert isinstance(p, TradePlan)
        assert (p.quantity, p.target) == (100, D(104))     # 10,000 / 100; 2R
        # By hand: buy 10,000, sell 10,400. Brokerage 3 + 3.12 = 6.12;
        # exchange 20,400 x 0.00297% = 0.60588; STT 2.60; SEBI 0.0204; stamp 0.30;
        # GST 18% x 6.72588 = 1.2106584 -> 10.8569 -> 10.86.
        assert p.charges == D("10.86")
        assert p.net_profit == D("389.14")
        assert p.net_loss == D(200) + intraday_costs(100, 98, 100, "LONG").charges

    def test_short(self):
        p = plan(direction="SHORT", entry=100, stop=102)
        assert (p.quantity, p.target) == (100, D(96))
        assert p.net_profit > 0 and p.net_loss > 200


class TestSizing:
    def test_never_over_max_capital_per_trade(self):
        p = plan(entry=333, stop=328)
        assert p.quantity * 333 <= 10000 < (p.quantity + 1) * 333

    def test_never_over_the_capital_left(self):
        p = plan(state=replace(FRESH, capital_used=D(25000)))
        assert p.quantity == 50

    def test_shrinks_until_the_stop_loss_fits_max_risk(self):
        p = plan(stop=95)                       # 5 a share: 100 shares would risk 500+
        assert p.net_loss <= S.max_risk_per_trade
        _, _, bigger = net_pnl("LONG", 100, 95, p.quantity + 1)
        assert -bigger > S.max_risk_per_trade   # and no smaller than it has to be

    def test_risk_includes_charges(self):
        # 100 shares x 2 = exactly 200 gross; charges push it over.
        assert plan(replace(S, max_risk_per_trade=D(200))).quantity < 100

    def test_event_size_multiplier(self):
        assert plan(size_multiplier=0.5).quantity == 50


class TestAccountLimits:
    @pytest.mark.parametrize("state,expected", [
        (replace(FRESH, halted=True), "halted"),
        (replace(FRESH, pnl_known=False), "pnl_unknown"),
        (replace(FRESH, open_positions=3), "max_positions"),
        (replace(FRESH, trades_today=10), "max_trades"),
        (replace(FRESH, capital_used=D(29000)), "too_small"),
        (replace(FRESH, capital_used=D(40000)), "too_small"),
    ])
    def test_blocked(self, state, expected):
        assert code(plan(state=state)) == expected

    @pytest.mark.parametrize("state", [
        replace(FRESH, open_positions=2), replace(FRESH, trades_today=9),
        replace(FRESH, capital_used=D(28000)),
    ])
    def test_just_inside_is_allowed(self, state):
        assert isinstance(plan(state=state, stop=97), TradePlan)

    @pytest.mark.parametrize("confidence,ok", [(69, False), (70, True), (71, True)])
    def test_confidence_boundary(self, confidence, ok):
        assert isinstance(plan(confidence=confidence), TradePlan) is ok

    @pytest.mark.parametrize("direction,stop", [("LONG", 100), ("LONG", 101), ("SHORT", 100), ("SHORT", 99)])
    def test_price_already_past_the_stop(self, direction, stop):
        assert code(plan(direction=direction, stop=stop)) == "stop_passed"

    def test_one_share_dearer_than_the_cap(self):
        assert code(plan(entry=12000, stop=11900)) == "too_small"


class TestChargeFilter:
    def test_profitable_before_charges_but_loses_after(self):
        """The trade the filter exists for."""
        gross, charges, net = net_pnl("LONG", 100, "100.10", 100)
        assert gross > 0 > net
        result = plan(stop="99.95")        # target 100.10
        assert result.stage == "charges" and code(result) == "net_profit"

    def test_reason_reads_like_the_spec(self):
        assert plan(stop="99.70").reason.startswith("net profit ₹")
        assert "charges < min ₹50" in plan(stop="99.70").reason

    def test_min_net_profit_boundary(self):
        profit = plan().net_profit
        assert isinstance(plan(replace(S, min_net_profit=profit)), TradePlan)
        assert code(plan(replace(S, min_net_profit=profit + D("0.01")))) == "net_profit"

    def test_min_reward_risk_boundary(self):
        p = plan()
        ratio = p.net_profit / p.net_loss
        assert ratio < 2                   # 2:1 before charges, less after
        assert isinstance(plan(replace(S, min_net_rr=ratio - D("0.001"))), TradePlan)
        assert code(plan(replace(S, min_net_rr=ratio + D("0.001")))) == "net_rr"

    def test_risk_too_big_even_at_the_minimum_size(self):
        result = plan(replace(S, max_risk_per_trade=D(30)))
        assert (result.stage, result.code) == ("charges", "risk")

    def test_trade_value_bounds(self):
        assert code(plan(replace(S, min_trade_value=D("10000.01"), max_capital_per_trade=D(10000)))) == "too_small"
        assert isinstance(plan(replace(S, min_trade_value=D(10000))), TradePlan)


class TestLossLimitLookahead:
    """A new trade is assumed to hit its stop."""

    def test_boundary(self):
        loss = plan().net_loss
        # Reaching the limit exactly is a breach.
        at = replace(FRESH, net_pnl=-(S.daily_loss_limit - loss))
        assert (plan(state=at).stage, code(plan(state=at))) == ("loss_limit", "loss_limit")
        assert isinstance(plan(state=replace(at, net_pnl=at.net_pnl + D("0.01"))), TradePlan)

    def test_todays_profit_gives_room(self):
        assert isinstance(plan(state=replace(FRESH, net_pnl=D(500))), TradePlan)
