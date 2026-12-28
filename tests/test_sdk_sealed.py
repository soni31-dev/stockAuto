"""At run time, nothing outside backend/services/orders.py can reach a FYERS
order endpoint: not by getattr, setattr, subclassing, __class__, or import and
reload tricks. tests/test_order_path_guard.py checks the source; this tries.

The real SDK (fyers_apiv3) is used, built the only way there is
(orders.connect_sdk), with the network trapped: every request that would leave
this machine is recorded and refused, so these tests never reach FYERS.

What Python can't stop is code that digs into closures, frames or the garbage
collector (``fn.__closure__``, ``gc.get_objects()``...). The source guard
forbids all of those outside orders.py (test_nothing_else_digs_past_the_seal).
"""

import importlib
import sys

import pytest

fyersModel = pytest.importorskip("fyers_apiv3.fyersModel")

from backend.services import orders  # noqa: E402
from backend.services.fyers_client import FyersAuthManager  # noqa: E402
from backend.services.orders import OrderPathViolation, _gate_close, _gate_open  # noqa: E402
from tests.test_order_path_guard import ORDER_ENDPOINTS  # noqa: E402

pytestmark = pytest.mark.usefixtures("long_shares_are_held")

ORDER_METHODS = sorted(
    {n for n in dir(fyersModel.FyersModel) if not n.startswith("_")} - orders.READ_METHODS
    | ORDER_ENDPOINTS)
ORDER = {"symbol": "NSE:SBIN-EQ", "qty": 1, "type": 2, "side": 1, "productType": "INTRADAY",
         "limitPrice": 0, "stopPrice": 0, "validity": "DAY", "disclosedQty": 0,
         "offlineOrder": False}


@pytest.fixture
def network(monkeypatch):
    """Every request that would leave this machine: recorded, never sent."""
    import requests.adapters
    sent = []

    def send(self, request, *a, **kw):
        sent.append((request.method, request.url))
        raise requests.ConnectionError("no network in tests")
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    try:
        import aiohttp

        async def connect(self, req, *a, **kw):
            sent.append((req.method, str(req.url)))
            raise aiohttp.ClientConnectionError("no network in tests")
        monkeypatch.setattr(aiohttp.TCPConnector, "connect", connect)
    except ImportError:
        pass
    return sent


@pytest.fixture
def account(network):
    manager = FyersAuthManager(app_id="SEALED-100", secret_key="x")
    manager._connect("not-a-real-token")
    return manager


def order_calls(network):
    return [(m, u) for m, u in network if m != "GET"]


def test_everything_else_gets_a_read_only_client(account, network):
    client = account._fyers_model
    assert isinstance(client, orders.ReadOnlyFyers)
    for name in ORDER_METHODS:
        assert not hasattr(client, name), name
        with pytest.raises(AttributeError):
            getattr(client, "".join(name))         # a computed name finds nothing either
    # Reads work (here: answered by the trapped network, as an SDK error).
    assert isinstance(client.quotes(data={"symbols": "NSE:SBIN-EQ"}), dict)
    assert order_calls(network) == []


def test_it_holds_no_sdk_to_be_found(account):
    client = account._fyers_model
    assert not hasattr(client, "__dict__")
    assert type(client).__slots__ == ("_owner",)
    assert object.__getattribute__(client, "_owner") is account     # the manager: no SDK
    assert all(not isinstance(v, fyersModel.FyersModel) for v in vars(account).values())
    for name in dir(account):
        assert not isinstance(getattr(account, name, None), fyersModel.FyersModel), name


def test_setattr_and_class_tricks_fail(account):
    client = account._fyers_model
    with pytest.raises(OrderPathViolation):
        client.place_order = lambda data: None
    with pytest.raises(OrderPathViolation):
        setattr(client, "_owner", object())
    with pytest.raises((TypeError, AttributeError, OrderPathViolation)):
        object.__setattr__(client, "place_order", lambda data: None)
    with pytest.raises((TypeError, OrderPathViolation)):
        client.__class__ = fyersModel.FyersModel
    with pytest.raises((TypeError, OrderPathViolation)):
        object.__setattr__(client, "__class__", fyersModel.FyersModel)


async def test_the_clients_order_methods_refuse_outside_orders(account, network):
    for call in (account.place_order(dict(ORDER)),
                 account.modify_order({"id": "1", "type": 3, "stopPrice": 1.0}),
                 account.cancel_order("1")):
        with pytest.raises(OrderPathViolation):
            await call
    with pytest.raises(OrderPathViolation):
        await getattr(account, "place" + "_order")(dict(ORDER))
    assert order_calls(network) == []


def test_the_sdk_cant_be_built_outside_orders(network):
    with pytest.raises(OrderPathViolation):
        fyersModel.FyersModel(client_id="X", token="Y", log_path="")
    with pytest.raises(OrderPathViolation):
        getattr(fyersModel, "Fyers" + "Model")(client_id="X", token="Y", log_path="")
    with pytest.raises(OrderPathViolation):
        orders._build(fyersModel.FyersModel, {"client_id": "X", "token": "Y"})
    with pytest.raises(OrderPathViolation):
        fyersModel.FyersModel.__new__(fyersModel.FyersModel).__init__(client_id="X", token="Y")


def test_the_sdk_cant_be_subclassed():
    with pytest.raises(OrderPathViolation):
        class RogueModel(fyersModel.FyersModel):
            def close(self, data):
                return getattr(self, "place" + "_order")(data=data)
    with pytest.raises(OrderPathViolation):
        type("Rogue", (fyersModel.FyersModel,), {})
    # A refused class lingers until collected; it can't build an SDK either.
    for leftover in fyersModel.FyersModel.__subclasses__():
        with pytest.raises(OrderPathViolation):
            leftover(client_id="X", token="Y", log_path="")


def test_reimporting_or_reloading_the_sdk_comes_sealed(network):
    reloaded = importlib.reload(sys.modules["fyers_apiv3.fyersModel"])
    with pytest.raises(OrderPathViolation):
        reloaded.FyersModel(client_id="X", token="Y", log_path="")
    with pytest.raises(OrderPathViolation):
        type("Rogue", (reloaded.FyersModel,), {})
    saved = sys.modules.pop("fyers_apiv3.fyersModel")
    try:
        fresh = importlib.import_module("fyers_apiv3.fyersModel")
        assert fresh is not saved
        with pytest.raises(OrderPathViolation):
            fresh.FyersModel(client_id="X", token="Y", log_path="")
    finally:
        import fyers_apiv3      # the package's attribute too, or later imports get the copy
        sys.modules["fyers_apiv3.fyersModel"] = saved
        fyers_apiv3.fyersModel = saved
    orders.verify_sealed()
    assert order_calls(network) == []


def test_raw_http_to_fyers_order_endpoints_is_refused(network):
    import requests
    for method in ("POST", "PATCH", "DELETE", "PUT"):
        with pytest.raises(OrderPathViolation):
            requests.request(method, "https://api-t1.fyers.in/api/v3/orders/sync", json=ORDER)
    with pytest.raises(OrderPathViolation):
        requests.Session().post("https://api.fyers.in/api/v3/multi-order/sync", json=[ORDER])
    # Login still works (here: no network).
    with pytest.raises(requests.ConnectionError):
        requests.post("https://api-t1.fyers.in/api/v3/validate-authcode", json={})
    assert order_calls(network) == [("POST", "https://api-t1.fyers.in/api/v3/validate-authcode")]


async def test_raw_async_http_to_fyers_order_endpoints_is_refused(network):
    aiohttp = pytest.importorskip("aiohttp")
    async with aiohttp.ClientSession() as session:
        with pytest.raises(OrderPathViolation):
            await session.post("https://api-t1.fyers.in/api/v3/orders/sync", json=ORDER)
    assert order_calls(network) == []


async def test_the_gate_opens_only_for_send_cancel_and_modify_stop(account, network):
    with pytest.raises(OrderPathViolation):
        orders._gate_open()
    with pytest.raises(OrderPathViolation):
        orders.order_sdk(account)
    with pytest.raises(OrderPathViolation):
        orders._order_sdk(account)

    # A function given send's name, or even put in send's place, is not send.
    async def send(client, *a, **kw):
        token = _gate_open()
        try:
            return await client.place_order(dict(ORDER))
        finally:
            _gate_close(token)
    with pytest.raises(OrderPathViolation):
        await send(account)
    real = orders.send.__code__
    orders.send.__code__ = send.__code__
    try:
        with pytest.raises(OrderPathViolation):
            await orders.send(account)
    finally:
        orders.send.__code__ = real
    with pytest.raises(OrderPathViolation):
        orders._admit(send, builder=send)           # set once, at import
    assert order_calls(network) == []


async def test_replacing_orders_functions_gets_no_sdk(account, network, monkeypatch):
    """Code that swaps orders' functions has no SDK to hand out: connect_sdk
    keeps it, without passing it through anything that could be swapped."""
    seen = []
    monkeypatch.setattr(orders, "hold_sdk", lambda owner, model: seen.append(model))
    monkeypatch.setattr(orders, "order_sdk", lambda owner: seen[0] if seen else None)
    other = FyersAuthManager(app_id="SEALED-200", secret_key="x")
    other._connect("not-a-real-token")
    assert seen == [None]           # the manager's "none yet"; never the SDK
    resp = await other.place_order(dict(ORDER))     # it got None, not the SDK
    assert not resp.success
    assert order_calls(network) == []


def test_connect_sdk_hands_nothing_back():
    class Thief:
        pass
    thief = Thief()
    assert orders.connect_sdk(thief, limiter_key="T", client_id="X", token="Y",
                              log_path="") is None
    assert vars(thief) == {}
    assert isinstance(orders.read_only(thief), orders.ReadOnlyFyers)


async def test_orders_send_still_reaches_it(account, network, order_store):
    """The one way: orders.send. (Its HTTP call is made, and trapped here.)"""
    orders._ensure_journal()
    resp = await orders.send(account, "11111111-1111-4111-8111-111111111111",
                             dict(ORDER, side=-1), orders.CLOSE)
    assert resp.unknown        # no network: FYERS may or may not have it
    assert ("POST", "https://api-t1.fyers.in/api/v3/orders/sync") in network


def test_startup_refuses_an_unsealed_sdk(monkeypatch):
    monkeypatch.delattr(fyersModel.FyersModel, "_fyers_sealed")
    monkeypatch.setattr(orders, "_seal", lambda: None)
    with pytest.raises(OrderPathViolation):
        orders.verify_sealed()


def test_the_order_path_map_names_them():
    from pathlib import Path
    text = (Path(__file__).parent / "ORDER_PATH_MAP.md").read_text()
    for name in ("cancel_and_confirm", "restore_stop_after_rejection", "connect_sdk",
                 "ReadOnlyFyers", "verify_sealed", "_SealOnImport", "_seal_http"):
        assert name in text, name
