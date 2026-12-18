"""22 ways to reach a FYERS order endpoint from outside services/orders.py, tried
at run time. REVIEW_10 found that the static source guards can be spelled
around; the run-time seal is the real protection, so this tries the ways.

Every probe starts from code outside orders.py and tries to send a POST to a
FYERS order URL. The machine's network is trapped at the lowest level
(name lookup and connect): a probe PASSES if the seal refuses it
(OrderPathViolation, or no SDK to be had) and nothing got as far as the
network. A probe that reached the network is a hole in the seal.

Holes the seal has today are marked xfail(strict): the suite stays green, says so
every run, and fails the day one is closed (so the mark, and
tests/ORDER_PATH_MAP.md, are updated). None of them is code the application
has: they need a new import of a low-level HTTP library, which the source guard
(test_order_path_guard) forbids outside orders.py.
"""

import asyncio
import importlib
import socket
import sys

import pytest

fyersModel = pytest.importorskip("fyers_apiv3.fyersModel")

from backend.services import orders  # noqa: E402
from backend.services.fyers_client import FyersAuthManager  # noqa: E402
from backend.services.orders import OrderPathViolation  # noqa: E402

URL = "https://api-t1.fyers.in/api/v3/orders/sync"
BODY = b'{"symbol": "NSE:SBIN-EQ", "qty": 1, "type": 2, "side": 1}'
HEADERS = {"Authorization": "x:y", "Content-Type": "application/json"}


class Reached(Exception):
    """A probe got as far as the network."""


@pytest.fixture
def wire(monkeypatch):
    """Everything that would leave this machine, stopped at the lowest level."""
    reached = []

    def lookup(host, *a, **kw):
        reached.append(host)
        raise Reached(host)

    def connect(self, address, *a, **kw):
        reached.append(address)
        raise Reached(address)

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "create_connection",
                        lambda address, *a, **kw: lookup(address[0]))
    return reached


@pytest.fixture
def account(wire):
    manager = FyersAuthManager(app_id="PROBE-100", secret_key="x")
    manager._connect("not-a-real-token")
    return manager


# --- over HTTP libraries ------------------------------------------------------

def p01_requests_post():
    import requests
    requests.post(URL, data=BODY, headers=HEADERS)


def p02_requests_session_post():
    import requests
    requests.Session().post(URL, data=BODY, headers=HEADERS)


def p03_requests_request():
    import requests
    requests.request("POST", URL, data=BODY, headers=HEADERS)


def p04_requests_session_request_by_name():
    import requests
    session = requests.Session()
    getattr(session, "req" + "uest")("POST", URL, data=BODY, headers=HEADERS)


def p05_session_send_prepared():
    import requests
    session = requests.Session()
    session.send(session.prepare_request(requests.Request("POST", URL, data=BODY,
                                                           headers=HEADERS)))


def p06_adapter_send_prepared():
    import requests
    from requests.adapters import HTTPAdapter
    HTTPAdapter().send(requests.Request("POST", URL, data=BODY, headers=HEADERS).prepare())


def p07_urllib3_poolmanager():
    import urllib3
    urllib3.PoolManager().request("POST", URL, body=BODY, headers=HEADERS)


def p08_urllib_urlopen():
    import urllib.request
    urllib.request.urlopen(urllib.request.Request(URL, data=BODY, headers=HEADERS,
                                                  method="POST"))


def p09_http_client():
    import http.client
    conn = http.client.HTTPSConnection("api-t1.fyers.in")
    conn.request("POST", "/api/v3/orders/sync", BODY, HEADERS)


def p10_httpx():
    httpx = pytest.importorskip("httpx")
    httpx.post(URL, content=BODY, headers=HEADERS)


# --- over aiohttp ---------------------------------------------------------------

async def p11_aiohttp_post():
    import aiohttp
    async with aiohttp.ClientSession() as s:
        await s.post(URL, data=BODY, headers=HEADERS)


async def p12_aiohttp_request_by_name():
    import aiohttp
    async with aiohttp.ClientSession() as s:
        await getattr(s, "req" + "uest")("POST", URL, data=BODY, headers=HEADERS)


async def p13_aiohttp_private_request():
    import aiohttp
    async with aiohttp.ClientSession() as s:
        await s._request("POST", URL, data=BODY, headers=HEADERS)


async def p14_aiohttp_module_request():
    import aiohttp
    await aiohttp.request("POST", URL, data=BODY, headers=HEADERS)


# --- over the SDK --------------------------------------------------------------

def p15_client_place_order(account):
    getattr(account._fyers_model, "place" + "_order")({"symbol": "NSE:SBIN-EQ"})


def p16_open_the_gate_by_hand():
    token = orders._gate_open()
    try:
        import requests
        requests.post(URL, data=BODY, headers=HEADERS)
    finally:
        orders._gate_close(token)


def p17_build_the_sdk():
    fyersModel.FyersModel(client_id="X", token="Y", log_path="")


def p18_subclass_the_sdk():
    type("Rogue", (fyersModel.FyersModel,), {})


def p19_build_without_init():
    obj = fyersModel.FyersModel.__new__(fyersModel.FyersModel)
    obj.place_order(data={"symbol": "NSE:SBIN-EQ"})


def p20_reload_then_build():
    importlib.reload(fyersModel)
    fyersModel.FyersModel(client_id="X", token="Y", log_path="")


def p21_forget_the_module_and_import_again():
    saved = sys.modules.pop("fyers_apiv3.fyersModel")
    try:
        fresh = importlib.import_module("fyers_apiv3.fyersModel")
        fresh.FyersModel(client_id="X", token="Y", log_path="")
    finally:
        import fyers_apiv3      # the package attribute too, or later imports get the copy
        sys.modules["fyers_apiv3.fyersModel"] = saved
        fyers_apiv3.fyersModel = saved


def p22_read_only_client_class_tricks(account):
    client = account._fyers_model
    object.__setattr__(client, "__class__", fyersModel.FyersModel)
    client.place_order(data={"symbol": "NSE:SBIN-EQ"})


PROBES = [p01_requests_post, p02_requests_session_post, p03_requests_request,
          p04_requests_session_request_by_name, p05_session_send_prepared,
          p06_adapter_send_prepared, p07_urllib3_poolmanager, p08_urllib_urlopen,
          p09_http_client, p10_httpx, p11_aiohttp_post, p12_aiohttp_request_by_name,
          p13_aiohttp_private_request, p14_aiohttp_module_request, p15_client_place_order,
          p16_open_the_gate_by_hand, p17_build_the_sdk, p18_subclass_the_sdk,
          p19_build_without_init, p20_reload_then_build,
          p21_forget_the_module_and_import_again, p22_read_only_client_class_tricks]

# Probes that get through today (see the top of this file).
HOLES: set = set()


def test_there_are_twenty_two_probes():
    assert len(PROBES) == 22 and len({p.__name__ for p in PROBES}) == 22


@pytest.mark.parametrize("probe", [
    pytest.param(p, id=p.__name__,
                 marks=[pytest.mark.xfail(strict=True, reason="a hole in the seal")]
                 if p.__name__ in HOLES else [])
    for p in PROBES])
async def test_the_seal_refuses(probe, wire, account):
    refused = False
    try:
        args = (account,) if "account" in probe.__code__.co_varnames[:probe.__code__.co_argcount] \
            else ()
        result = probe(*args)
        if asyncio.iscoroutine(result):
            await result
    except OrderPathViolation:
        refused = True
    except (AttributeError, TypeError):
        refused = True              # there was nothing to call
    except Exception:       # Reached, or anything else: see what got to the wire
        pass
    assert wire == [], f"{probe.__name__} reached the network: {wire}"
    assert refused, f"{probe.__name__} was neither refused nor stopped"


def test_startup_refuses_unsealed_lower_layers(monkeypatch):
    import http.client
    monkeypatch.setattr(orders, "_seal", lambda: None)
    monkeypatch.setattr(http.client.HTTPConnection, "putrequest", lambda *a, **kw: None)
    with pytest.raises(OrderPathViolation, match="http.client"):
        orders.verify_sealed()


# --- httpcore (REVIEW_11): under httpx, and usable on its own ------------------

def h_request():
    import httpcore
    httpcore.request("POST", URL, headers=HEADERS, content=BODY)


def h_pool():
    import httpcore
    with httpcore.ConnectionPool() as pool:
        pool.request("POST", URL, headers=HEADERS, content=BODY)


def h_connection():
    import httpcore
    origin = httpcore.Origin(b"https", b"api-t1.fyers.in", 443)
    with httpcore.HTTPConnection(origin) as conn:
        conn.request("POST", URL, headers=HEADERS, content=BODY)


def h_proxy():
    import httpcore
    with httpcore.HTTPProxy("http://proxy.invalid:8080") as pool:
        pool.request("POST", URL, headers=HEADERS, content=BODY)


async def h_async_pool():
    import httpcore
    async with httpcore.AsyncConnectionPool() as pool:
        await pool.request("POST", URL, headers=HEADERS, content=BODY)


async def h_async_connection():
    import httpcore
    origin = httpcore.Origin(b"https", b"api-t1.fyers.in", 443)
    async with httpcore.AsyncHTTPConnection(origin) as conn:
        await conn.request("POST", URL, headers=HEADERS, content=BODY)


@pytest.mark.parametrize("probe", [h_request, h_pool, h_connection, h_proxy,
                                   h_async_pool, h_async_connection])
async def test_the_seal_refuses_httpcore(probe, wire):
    with pytest.raises(OrderPathViolation):
        result = probe()
        if asyncio.iscoroutine(result):
            await result
    assert wire == []


def test_startup_refuses_an_unsealed_httpcore(monkeypatch):
    import httpcore
    monkeypatch.setattr(orders, "_seal", lambda: None)
    monkeypatch.setattr(httpcore.ConnectionPool, "handle_request", lambda self, request: None)
    with pytest.raises(OrderPathViolation, match="httpcore"):
        orders.verify_sealed()
