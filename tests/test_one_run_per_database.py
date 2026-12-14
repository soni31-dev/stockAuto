"""Two test runs on one database fail each other at random (REVIEW_7 #5: one
run's reset_db deletes the other's rows mid-test). So each run holds it."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.database
def test_a_second_run_on_the_same_database_is_refused():
    """This run holds the database (it has database tests): another can't."""
    child = subprocess.run(
        [sys.executable, "-c", "import tests.conftest as c; c.hold_test_database()"],
        cwd=ROOT, env=os.environ.copy(), capture_output=True, text=True, timeout=60)
    assert child.returncode != 0
    assert "Another test run" in child.stderr + child.stdout
