"""No order reaches FYERS except through backend/services/orders.py.

orders.send (new orders: saved intent, forward-only states, journal, one
active close per position, ALLOW_LIVE_TRADING and the kill switch for
entries), orders.cancel and orders.modify_stop (journaled, one attempt) are
the only code that may call an order endpoint. Everything else calls them.

These checks read the source, so any new code that talks to FYERS' order
endpoints some other way fails here. The call map is tests/ORDER_PATH_MAP.md.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "backend"

# Every FYERS order endpoint, as the SDK (fyers_apiv3.FyersModel) and our
# client name them. Anything that places, changes, cancels, exits or converts.
ORDER_ENDPOINTS = frozenset({
    "place_order", "modify_order", "update_order", "cancel_order",
    "exit_positions", "exit_position", "convert_position",
    "place_basket_orders", "modify_basket_orders", "cancel_basket_orders",
    "place_multileg_order", "place_gtt_order", "modify_gtt_order", "cancel_gtt_order",
})

# (file, endpoint, the function it is used in): the only uses allowed.
ALLOWED = {
    # The guarded functions, calling our client.
    ("services/orders.py", "place_order", "send"),
    ("services/orders.py", "cancel_order", "cancel"),
    ("services/orders.py", "modify_order", "modify_stop"),
    # Our client, calling the SDK: one method per endpoint, one attempt each.
    ("services/fyers_client.py", "place_order", "place_order"),
    ("services/fyers_client.py", "update_order", "modify_order"),
    ("services/fyers_client.py", "cancel_order", "cancel_order"),
}

# Names only, for the rate limiter's "never delay an order call" list.
NAME_ONLY = {"services/fyers_rate_limiter.py"}


def _sources():
    for path in sorted(ROOT.rglob("*.py")):
        yield path.relative_to(ROOT).as_posix(), path.read_text()


def _uses(tree):
    """(endpoint, enclosing function, line) for every attribute access."""
    found = []

    def visit(node, function):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
        if isinstance(node, ast.Attribute) and node.attr in ORDER_ENDPOINTS:
            found.append((node.attr, function, node.lineno))
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(tree, None)
    return found


def test_order_endpoints_are_used_only_by_the_guarded_functions():
    used = set()
    stray = []
    for name, source in _sources():
        for endpoint, function, line in _uses(ast.parse(source)):
            if (name, endpoint, function) in ALLOWED:
                used.add((name, endpoint, function))
            else:
                stray.append(f"backend/{name}:{line} {endpoint} (in {function})")
    assert stray == [], "order endpoint called outside orders.py:\n" + "\n".join(stray)
    assert used == ALLOWED, f"expected uses gone (moved?): {ALLOWED - used}"


def test_no_order_endpoint_is_reached_by_name():
    """getattr(client, "place_order") and the like."""
    stray = []
    for name, source in _sources():
        if name in NAME_ONLY:
            continue
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Constant) and node.value in ORDER_ENDPOINTS:
                stray.append(f"backend/{name}:{node.lineno} {node.value!r}")
    assert stray == [], "\n".join(stray)


def test_the_rate_limiter_only_names_them():
    source = (ROOT / "services/fyers_rate_limiter.py").read_text()
    assert [u for u in _uses(ast.parse(source))] == []


def test_our_client_has_no_other_order_method():
    from backend.services.fyers_client import FyersAuthManager
    methods = {m for m in ORDER_ENDPOINTS if hasattr(FyersAuthManager, m)}
    assert methods == {"place_order", "modify_order", "cancel_order"}


def test_no_raw_http_to_fyers_order_urls():
    """Only login (fyers_auto_login.py) and the symbol list talk HTTP to FYERS."""
    http = re.compile(r"^\s*(import|from)\s+(requests|httpx|aiohttp|urllib3?|http\.client)\b",
                      re.M)
    order_url = re.compile(r"/(orders?|positions|trades?|gtt|multileg|basket|convert)\b", re.I)
    allowed_fyers_urls = {
        "services/fyers_auto_login.py": re.compile(
            r"/(send_login_otp|verify_otp|verify_pin|token)\b|^https://api-t1\.fyers\.in/api/v3$"
            r"|^https://api-t2\.fyers\.in/vagator/v2$"),
        "services/symbol_master.py": re.compile(r"/sym_details/"),
    }
    stray = []
    for name, source in _sources():
        tree = ast.parse(source)
        strings = [(n.lineno, n.value) for n in ast.walk(tree)
                   if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        fstrings = [(n.lineno, "".join(v.value for v in n.values
                                       if isinstance(v, ast.Constant)))
                    for n in ast.walk(tree) if isinstance(n, ast.JoinedStr)]
        for line, text in strings + fstrings:
            if "fyers.in" in text or (http.search(source) and order_url.search(text)
                                      and text.startswith(("http", "/", "{"))):
                rule = allowed_fyers_urls.get(name)
                if rule is None or not rule.search(text):
                    stray.append(f"backend/{name}:{line} {text[:80]!r}")
    assert stray == [], "HTTP to a FYERS URL outside login:\n" + "\n".join(stray)


def test_the_sdk_is_built_in_one_place():
    """Its FyersModel is only made by the account manager, and wrapped there
    in the rate limiter: nothing else holds an order-capable client."""
    stray = []
    for name, source in _sources():
        if re.search(r"\bFyersModel\(", source) and name not in (
                "services/account_auth_manager.py", "services/fyers_client.py"):
            stray.append(name)
    assert stray == []


def test_guard_rejects_computed_getattr_on_an_sdk_subclass():
    """Adversarial source: concatenate the method name to evade literal scans."""
    source = '''
class RogueModel(FyersModel):
    def close(self, data):
        method = "place" + "_order"
        return getattr(self, method)(data=data)
'''
    tree = ast.parse(source)
    attributes = _uses(tree)
    constants = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)}
    violations = bool(attributes or "place_order" in constants
                      or re.search(r"\bFyersModel\(", source))
    assert violations, "computed getattr + FyersModel subclass bypassed the guard"


def test_send_keeps_its_guards():
    """The single function every new order goes through still does all of it."""
    source = (ROOT / "services/orders.py").read_text()
    tree = ast.parse(source)
    [send] = [n for n in ast.walk(tree)
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "send"]
    body = ast.get_source_segment(source, send)
    order = [body.index(s) for s in (
        "new_orders_blocked(",          # ALLOW_LIVE_TRADING + kill switch, for entries
        "store.record(",                # saved first (one-active-close index on CLOSE)
        "store.attempted(",             # CREATED -> SENDING, never twice
        "_journal(tag)",                # journaled, fsynced
        "client.place_order(",          # only then
    )]
    assert order == sorted(order), "a guard moved after the order is sent"
    # Both journal writes (database down, and the normal one) come before it.
    journal = [m.start() for m in re.finditer(r"_journal\(tag\)", body)]
    assert len(journal) == 2 and max(journal) < body.index("client.place_order("), (
        "an order could be sent before it is journaled")
    for name in ("cancel", "modify_stop"):
        [fn] = [n for n in ast.walk(tree)
                if isinstance(n, ast.AsyncFunctionDef) and n.name == name]
        text = ast.get_source_segment(source, fn)
        assert text.index("_journal_call(") < text.index("client."), name
