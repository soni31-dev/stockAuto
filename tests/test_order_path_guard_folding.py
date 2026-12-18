"""The source guard's own checks, one by one: each way of naming an order
endpoint at run time is resolved, and an SDK subclass is flagged by itself."""

import ast

import pytest

from tests.test_order_path_guard import DYNAMIC, SUBCLASS, _uses


@pytest.mark.parametrize("expression", [
    '"place" + "_order"',
    'f"place_{kind}"',
    '"_".join(["place", "order"])',
    '"%s_order" % "place"',
    '"{}_order".format("place")',
    '"PLACE_ORDER".lower()',
])
@pytest.mark.parametrize("use", [
    "getattr(client, NAME)(data)",
    "setattr(client, NAME, None)",
    "operator.methodcaller(NAME, data)(client)",
    "client.__dict__[NAME](data)",
    "vars(client)[NAME](data)",
    "object.__getattribute__(client, NAME)(data)",
])
def test_names_built_from_constants_are_resolved(expression, use):
    source = f"""
def rogue(client, data):
    kind = "order"
    name = {expression}
    return {use.replace("NAME", "name")}
"""
    found = _uses(ast.parse(source))
    assert ("place_order", "rogue", 5) in found, found


def test_a_name_that_cant_be_worked_out_is_flagged():
    found = _uses(ast.parse("def f(c, n):\n    return getattr(c, n)()\n"))
    assert found == [(DYNAMIC, "f", 2)]


@pytest.mark.parametrize("base", ["FyersModel", "fyersModel.FyersModel",
                                  "fyers_apiv3.fyersModel.FyersModel"])
def test_an_sdk_subclass_is_flagged_on_its_own(base):
    found = _uses(ast.parse(f"class Quiet({base}):\n    pass\n"))
    assert found == [(SUBCLASS, "Quiet", 1)]


def test_plain_attribute_use_is_still_found():
    assert _uses(ast.parse("def f(c):\n    c.cancel_order({})\n")) == [
        ("cancel_order", "f", 2)]
