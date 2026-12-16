"""One test of "in doubt", used everywhere (REVIEW_9).

Whether FYERS may still have an order that we can't account for is decided in
one place, ``orders.in_doubt`` (and ``orders.IN_DOUBT_SQL``): an order that is
UNKNOWN, or ACCEPTED with a cancel nobody confirmed. A guard that spells the
test out for itself will, sooner or later, miss one of the two (that was
REVIEW_9: the banner, Resolve, replacement stops and modify_stop all missed the
second). So no code outside services/orders.py may

  * compare anything with UNKNOWN (``orders.UNKNOWN``, ``"UNKNOWN"``),
  * read an order's ``cancel_unconfirmed`` flag, or
  * write either one into SQL.

Writing is fine: ``orders.learn(intent, orders.UNKNOWN)`` records a fact, and
``store.cancel_unconfirmed(...)`` is how the flag is set. Only reading decides.
"""

import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
OWNER = BACKEND / "services" / "orders.py"


def _names_unknown(node) -> bool:
    return any((isinstance(n, ast.Attribute) and n.attr == "UNKNOWN")
               or (isinstance(n, ast.Name) and n.id == "UNKNOWN")
               or (isinstance(n, ast.Constant) and n.value == "UNKNOWN")
               for n in ast.walk(node))


def violations(source: str, where: str = "<code>") -> list[str]:
    tree = ast.parse(source)
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and _names_unknown(node):
            found.append(f"{where}:{node.lineno}: compares with UNKNOWN: use orders.in_doubt()")
        elif (isinstance(node, ast.Attribute) and node.attr == "cancel_unconfirmed"
              and id(node) not in called):
            found.append(f"{where}:{node.lineno}: reads cancel_unconfirmed: "
                         f"use orders.in_doubt()")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and (
                "cancel_unconfirmed" in node.value or "'UNKNOWN'" in node.value):
            found.append(f"{where}:{node.lineno}: SQL names UNKNOWN / cancel_unconfirmed: "
                         f"use orders.IN_DOUBT_SQL")
    return found


def test_nothing_outside_orders_py_decides_in_doubt_itself():
    bad = []
    for path in sorted(BACKEND.rglob("*.py")):
        if path == OWNER:
            continue
        bad += violations(path.read_text(), str(path.relative_to(BACKEND.parent)))
    assert not bad, "\n".join(bad)


class TestTheGuardSeesIt:
    """The scan itself: each way of spelling the test is caught, each way of
    writing the state is not."""

    def test_comparisons_with_unknown(self):
        for code in ("x.status == orders.UNKNOWN", "x.status != 'UNKNOWN'",
                     "x.status in (orders.CREATED, orders.UNKNOWN)",
                     "x.status not in {UNKNOWN}"):
            assert violations(code), code

    def test_reading_the_cancel_flag(self):
        for code in ("not intent.cancel_unconfirmed", "if i.cancel_unconfirmed: pass",
                     "bool(x.cancel_unconfirmed)"):
            assert violations(code), code

    def test_sql_spelling_it_out(self):
        assert violations('text("SELECT 1 FROM order_intents WHERE status = \'UNKNOWN\'")')
        assert violations('text("... AND NOT cancel_unconfirmed")')

    def test_writing_is_not_reading(self):
        for code in ("await orders.learn(intent, orders.UNKNOWN)",
                     "await orders.store.cancel_unconfirmed(a, o, True)",
                     "symbol = position.get('symbol', 'UNKNOWN')"):
            assert not violations(code), code

    def test_the_one_function_is_not_flagged(self):
        assert not violations("orders.in_doubt(intent) or orders.awaiting_resolve(i)")
