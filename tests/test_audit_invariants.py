"""Regression contracts for trading-safety issues found during the audit.

These tests intentionally fail against the current implementation. They are
kept as executable acceptance criteria for the corresponding fixes.
"""

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _function_source(path: Path, function_name: str) -> str:
    source = path.read_text()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == function_name:
                return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"Function {function_name} not found in {path}")


def test_scan_only_evaluates_completed_candles():
    """The current [-1] candle is still forming and cannot create a signal."""
    source = _function_source(
        ROOT / "backend/api/routes/paper_trading.py", "_execute_paper_scan"
    )
    assert "idx = len(tf_candles) - 2 - offset" in source


def test_paper_scan_uses_the_configured_70_point_trade_floor():
    """Signals below the advertised 70-point threshold must not be traded."""
    source = _function_source(
        ROOT / "backend/api/routes/paper_trading.py", "_execute_paper_scan"
    )
    assert "paper_threshold = 70" in source


def test_live_position_closure_never_falls_back_to_another_account_client():
    """A missing account client must not send a close order via another account."""
    source = _function_source(
        ROOT / "backend/api/routes/paper_trading.py", "_execute_auto_squareoff"
    )
    assert "next(iter(all_live_clients.values()), None)" not in source

