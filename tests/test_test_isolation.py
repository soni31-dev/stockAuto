"""The suite must not be able to reach real credentials or databases."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.safety import UnsafeTestEnvironment, check_safe, env_from_url

ROOT = Path(__file__).resolve().parents[1]
SAFE = {"ENVIRONMENT": "development", "DB_HOST": "localhost", "DB_NAME": "x_test"}


@pytest.mark.parametrize("override", [
    {"ENVIRONMENT": "production"},
    {"DB_HOST": "db.example.com"},
    {"DB_HOST": ""},
    {"DB_NAME": "stock_automation"},
    {"FYERS_SECRET_KEY": "x"},
    {"TELEGRAM_BOT_TOKEN": "x"},
])
def test_unsafe_settings_refused(override):
    check_safe(SAFE)
    with pytest.raises(UnsafeTestEnvironment):
        check_safe({**SAFE, **override})


def test_running_settings_are_the_test_ones():
    from backend.core.config import Settings, get_settings
    assert Settings.model_config["env_file"] == os.environ["APP_ENV_FILE"]
    assert Settings.model_config["env_file"].endswith("config/.env.test")
    assert get_settings().db_name.endswith("_test")


def test_url_parsing():
    env = env_from_url("postgresql://u:p@127.0.0.1:55432/a_test")
    assert env["DB_HOST"] == "127.0.0.1" and env["DB_NAME"] == "a_test"


def test_pytest_aborts_on_production_database_url():
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_ticks_and_charges.py", "-q",
         "-p", "no:cacheprovider"],
        cwd=ROOT, capture_output=True, text=True,
        env={**os.environ, "TEST_DATABASE_URL": "postgresql://u@db.example.com/stock_automation"},
    )
    assert proc.returncode != 0
    assert "passed" not in proc.stdout
    assert "Refusing to run tests" in proc.stdout + proc.stderr


def test_shell_exported_production_values_are_overridden():
    proc = subprocess.run(
        [sys.executable, "-c",
         "import tests.conftest, os; from backend.core.config import get_settings as g; "
         "print(g().db_host, g().environment)"],
        cwd=ROOT, capture_output=True, text=True,
        env={**os.environ, "TEST_DATABASE_URL": "", "DB_HOST": "db.example.com",
             "ENVIRONMENT": "production"},
    )
    assert proc.stdout.split() == ["localhost", "development"], proc.stderr
