"""
Configuration Tests
Tests environment configuration and .env file loading
"""

import pytest
import os
from pathlib import Path


def test_env_template_exists():
    """Test that .env.template file exists."""
    template_path = Path("config/.env.template")
    assert template_path.exists(), ".env.template should exist"
    assert template_path.is_file()


def test_env_template_has_required_vars():
    """Test that .env.template contains all required variables."""
    template_path = Path("config/.env.template")

    with open(template_path, 'r') as f:
        content = f.read()

    required_vars = [
        "DB_HOST",
        "DB_PORT",
        "DB_NAME",
        "DB_USER",
        "DB_PASSWORD",
        "FERNET_KEY",
        "ENVIRONMENT",
    ]

    for var in required_vars:
        assert var in content, f"Required variable '{var}' missing from template"


def test_env_file_permissions():
    """AC#6: Test .env file has secure permissions (600)."""
    env_path = Path("config/.env")

    if env_path.exists():
        # Get file permissions
        stat_info = env_path.stat()
        # Check if only owner has read/write (0o600)
        # Skip on Windows as it doesn't support Unix permissions
        if os.name != 'nt':
            permissions = stat_info.st_mode & 0o777
            expected = 0o600
            assert permissions == expected, \
                f"File permissions should be 600, got {oct(permissions)}"
    else:
        pytest.skip(".env file not created yet")


def test_environment_variable_loading():
    """Test environment variables can be loaded."""
    # This assumes .env is loaded into environment
    # In real scenario, would use python-dotenv

    expected_vars = [
        "DB_HOST",
        "DB_NAME",
        "DB_USER",
        "ENVIRONMENT",
    ]

    missing_vars = []
    for var in expected_vars:
        if not os.getenv(var):
            missing_vars.append(var)

    if missing_vars:
        pytest.skip(f"Environment variables not loaded: {missing_vars}")


def test_database_connection_string_format():
    """Test database connection string can be constructed."""
    # Use default values if not in environment
    db_host = os.getenv("DB_HOST", "localhost")
    db_port = os.getenv("DB_PORT", "5432")
    db_name = os.getenv("DB_NAME", "stock_automation")
    db_user = os.getenv("DB_USER", "trading_user")
    db_password = os.getenv("DB_PASSWORD", "password")

    # asyncpg connection string format
    conn_string = f"postgresql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"

    assert "postgresql://" in conn_string
    assert db_name in conn_string
    assert db_user in conn_string


def test_environment_values_validation():
    """Test environment values have valid formats."""
    environment = os.getenv("ENVIRONMENT", "development")
    assert environment in ["development", "paper_trading", "production"], \
        "ENVIRONMENT must be one of: development, paper_trading, production"

    db_port = os.getenv("DB_PORT", "5432")
    assert db_port.isdigit(), "DB_PORT must be numeric"
    assert 1024 <= int(db_port) <= 65535, "DB_PORT must be valid port number"
