"""Regression contracts for trading-safety issues found during the audit.

Two original tests matched source text ("len(tf_candles) - 2 - offset" and
"paper_threshold = 70") and contradicted the agreed fixes. With Codex's review
(branch codex/review-fixes) they were replaced by behaviour tests:

- completed candles only: test_closed_candles.py, and test_simulated_day.py
  test_detector_never_sees_an_unfinished_candle
- 70-point floor: test_min_confidence.py, and test_simulated_day.py
  test_scan_confidence_boundary (69/70/71 on the real paper scan)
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


def test_live_position_closure_never_falls_back_to_another_account_client():
    """A missing account client must not send a close order via another account."""
    source = _function_source(
        ROOT / "backend/api/routes/paper_trading.py", "_execute_auto_squareoff"
    )
    assert "next(iter(all_live_clients.values()), None)" not in source

