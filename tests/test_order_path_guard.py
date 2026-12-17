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

import pytest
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
    ("services/fyers_client.py", "modify_order", "modify_order"),
    ("services/fyers_client.py", "cancel_order", "cancel_order"),
}

# Names only, for the rate limiter's "never delay an order call" list.
NAME_ONLY = {"services/fyers_rate_limiter.py"}

# Attributes reached by a name worked out at run time, each reviewed: none of
# them can be an order-capable object. (file, function) -> why.
DYNAMIC_REVIEWED = {
    ("api/routes/events.py", "update_event"): "fields of an event row",
    ("api/routes/positions.py", "get_positions"): "recorded fields of a Position row",
    ("core/dimension_integration_engine.py", "get_weight"): "the engine's own weights",
    ("core/exit_manager.py", "evaluate"): "the exit manager's own check methods",
    ("services/trading_account.py", "save_settings"): "fields of a settings object",
    ("utils/logging.py", "filter"): "fields of a log record",
    ("services/order_recovery.py", "fyers_snapshot"):
        "orderbook/tradebook/positions on the read-only client, which has no order method",
    ("services/fyers_rate_limiter.py", "__getattr__"):
        "the rate limiter's proxy; it is held only by orders.py",
    ("services/fyers_rate_limiter.py", "__setattr__"): "the same proxy",
    ("services/orders.py", "read"): "the read-only client: READ_METHODS only, checked",
}


def _sources():
    for path in sorted(ROOT.rglob("*.py")):
        yield path.relative_to(ROOT).as_posix(), path.read_text()


# Reaching an attribute by a name computed at run time.
_BY_NAME = {"getattr", "setattr", "delattr", "hasattr", "attrgetter", "methodcaller",
            "__getattribute__", "__getattr__"}
DYNAMIC, SUBCLASS = "<attribute by computed name>", "<FyersModel subclass>"


def _strings(node, env) -> set[str] | None:
    """Every string ``node`` can be, if it is built from constants (through
    +, f-strings, "".join, %, .format and simple variables); None if not."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        left, right = _strings(node.left, env), _strings(node.right, env)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Add):
            return {a + b for a in left for b in right}
        out = set()
        for a in left:
            for b in right:
                try:
                    out.add(a % b)
                except (TypeError, ValueError):
                    return None
        return out
    if isinstance(node, ast.JoinedStr):
        out = {""}
        for part in node.values:
            value = part.value if isinstance(part, ast.FormattedValue) else part
            options = _strings(value, env)
            if options is None:
                return None
            out = {a + b for a in out for b in options}
        return out
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        base = _strings(node.func.value, env)
        if base is None:
            return None
        if node.func.attr == "join" and len(node.args) == 1 and isinstance(
                node.args[0], (ast.List, ast.Tuple)):
            parts = [_strings(e, env) for e in node.args[0].elts]
            if any(p is None for p in parts):
                return None
            out = {""}
            for i, options in enumerate(parts):
                out = {a + (sep if i else "") + b for a in out for b in options for sep in base}
            return out
        if node.func.attr == "format":
            args = [_strings(a, env) for a in node.args]
            if any(a is None for a in args):
                return None
            return {b.format(*[next(iter(a)) for a in args]) for b in base}
        if node.func.attr in ("lower", "upper", "strip"):
            return {getattr(b, node.func.attr)() for b in base}
    return None


def _assigned(scope) -> dict[str, set[str]]:
    """name -> the strings assigned to it in this scope (when all are known)."""
    env: dict[str, set[str] | None] = {}
    for node in ast.walk(scope):
        targets, value = [], None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and node.value is not None:
            targets, value = [node.target], node.value
        for target in targets:
            if isinstance(target, ast.Name):
                options = _strings(value, {k: v for k, v in env.items() if v})
                if isinstance(node, ast.AugAssign) and options is not None:
                    before = env.get(target.id)
                    options = None if not before else {a + b for a in before for b in options}
                if target.id in env and env[target.id] is not None and options is not None:
                    options = env[target.id] | options
                env[target.id] = options if target.id not in env or env[target.id] is not None \
                    else None
    return {k: v for k, v in env.items() if v}


def _uses(tree):
    """(endpoint, enclosing function, line) for every use of an order endpoint:
    as an attribute, or by a name built at run time from constants (getattr,
    setattr, operator.methodcaller, __dict__[...], ...). Also (DYNAMIC, ...)
    for any attribute reached by a name that can't be worked out, and
    (SUBCLASS, ...) for any subclass of the FYERS SDK's FyersModel."""
    found = []
    module_env = _assigned(tree)

    def name_of(func):
        return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)

    def check_name(node, function, env):
        options = _strings(node, env)
        if options is None:
            found.append((DYNAMIC, function, node.lineno))
        else:
            found.extend((o, function, node.lineno) for o in options if o in ORDER_ENDPOINTS)

    def visit(node, function, env):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
            env = {**env, **_assigned(node)}
        if isinstance(node, ast.ClassDef):
            for base in node.bases:
                if "FyersModel" in {getattr(n, "id", None) for n in ast.walk(base)} | {
                        getattr(n, "attr", None) for n in ast.walk(base)}:
                    found.append((SUBCLASS, node.name, node.lineno))
        if isinstance(node, ast.Attribute) and node.attr in ORDER_ENDPOINTS:
            found.append((node.attr, function, node.lineno))
        if isinstance(node, ast.Call) and name_of(node.func) in _BY_NAME:
            which = name_of(node.func)
            if which == "methodcaller" or which == "attrgetter":
                for arg in node.args[:1 if which == "methodcaller" else None]:
                    check_name(arg, function, env)
            elif which in ("__getattribute__", "__getattr__"):
                if node.args:
                    check_name(node.args[-1] if len(node.args) == 2 else node.args[0],
                               function, env)
            elif len(node.args) >= 2:
                check_name(node.args[1], function, env)
        if isinstance(node, ast.Subscript) and (
                (isinstance(node.value, ast.Attribute) and node.value.attr == "__dict__")
                or (isinstance(node.value, ast.Call) and name_of(node.value.func) == "vars")):
            check_name(node.slice, function, env)
        for child in ast.iter_child_nodes(node):
            visit(child, function, env)

    visit(tree, None, module_env)
    return found


def test_order_endpoints_are_used_only_by_the_guarded_functions():
    used = set()
    stray = []
    for name, source in _sources():
        for endpoint, function, line in _uses(ast.parse(source)):
            if (name, endpoint, function) in ALLOWED:
                used.add((name, endpoint, function))
            elif endpoint == DYNAMIC and (name, function) in DYNAMIC_REVIEWED:
                pass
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
    assert [u for u in _uses(ast.parse(source)) if not (
        u[0] == DYNAMIC and ("services/fyers_rate_limiter.py", u[1]) in DYNAMIC_REVIEWED)] == []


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
        # The HTTP seal: the hosts it refuses order calls to, outside the gate.
        "services/orders.py": re.compile(r"^\.?fyers\.in$"),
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
    """The SDK's FyersModel is named in code only by orders.py, which builds
    it (connect_sdk) and keeps it: nothing else holds an order-capable client."""
    stray = []
    for name, source in _sources():
        for node in ast.walk(ast.parse(source)):
            if (isinstance(node, ast.Name) and node.id == "FyersModel") or (
                    isinstance(node, ast.Attribute) and node.attr == "FyersModel"):
                if name != "services/orders.py":
                    stray.append(f"backend/{name}:{node.lineno}")
    assert stray == []


# Python can't stop code that digs into closures, frames or the garbage
# collector, or reloads modules: so nothing outside orders.py may.
INTROSPECTION = re.compile(
    r"__closure__|cell_contents|\bgc\.|\bctypes\b|_getframe|\bf_locals\b|\bf_globals\b"
    r"|\btb_frame\b|\bf_back\b|\breload\(|__subclasses__|__wrapped__|getclosurevars"
    r"|sys\.modules\[|meta_path|__code__|\.__class__\s*=|__dict__\[")


def test_nothing_else_digs_past_the_seal():
    stray = []
    allowed = {"services/orders.py"}
    for name, source in _sources():
        if name in allowed:
            continue
        for number, line in enumerate(source.splitlines(), 1):
            if INTROSPECTION.search(line.split("#")[0]):
                stray.append(f"backend/{name}:{number} {line.strip()[:70]}")
    assert stray == [], "\n".join(stray)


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


# The run-time seal wraps these libraries' request methods. App code outside
# orders.py may not import the low-level ones, reach into their internals, or
# assign to anything of theirs (which is how a seal would be undone).
SEALED_LIBRARIES = {"http", "urllib3", "httpx", "httpcore", "requests", "aiohttp"}
BANNED_IMPORTS = ("http.client", "urllib3", "httpcore", "socket", "subprocess")


def _library_violations(source: str) -> list[str]:
    tree = ast.parse(source)
    found, names = [], set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [(a.name, a.asname or a.name.split(".")[0]) for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules = [(f"{node.module}.{a.name}", a.asname or a.name) for a in node.names]
        else:
            continue
        for module, bound in modules:
            if any(module == b or module.startswith(b + ".") for b in BANNED_IMPORTS):
                found.append(f"{node.lineno}: imports {module}")
            if module.split(".")[0] in SEALED_LIBRARIES:
                names.add(bound)
                if any(part.startswith("_") for part in module.split(".")):
                    found.append(f"{node.lineno}: imports the internal {module}")

    def root(node):
        while isinstance(node, (ast.Attribute, ast.Subscript)):
            node = node.value
        return node.id if isinstance(node, ast.Name) else None

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and root(node) in names:
            if node.attr.startswith("_"):
                found.append(f"{node.lineno}: touches the internal .{node.attr}")
            if isinstance(node.ctx, (ast.Store, ast.Del)):
                found.append(f"{node.lineno}: assigns to .{node.attr}")
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in ("setattr", "delattr") and node.args
                and root(node.args[0]) in names):
            found.append(f"{node.lineno}: {node.func.id} on a sealed library")
    return found


def test_app_code_keeps_its_hands_off_the_sealed_libraries():
    stray = [f"backend/{name}:{v}" for name, source in _sources()
             if name != "services/orders.py" for v in _library_violations(source)]
    assert stray == [], "\n".join(stray)


@pytest.mark.parametrize("source", [
    "import http.client", "from http import client", "import urllib3",
    "from urllib3 import PoolManager", "import httpcore", "import socket",
    "import subprocess", "from subprocess import run",
    "import httpx\nhttpx._client.Client.send", "from httpx._client import Client",
    "import requests\nrequests.Session.request = None",
    "import aiohttp as a\na.ClientSession._request",
    "import httpx\nsetattr(httpx.Client, 'send', None)",
    "import requests\ndel requests.Session.request",
])
def test_the_library_guard_catches(source):
    assert _library_violations(source)


def test_the_library_guard_allows_ordinary_use():
    assert _library_violations(
        "import requests\nimport httpx\nrequests.post('u')\nhttpx.get('u')") == []
