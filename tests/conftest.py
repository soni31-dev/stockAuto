"""
Pytest configuration and shared fixtures
"""

import pytest
import os
import asyncio
import asyncpg
import pytest_asyncio
from pathlib import Path
from dotenv import load_dotenv


@pytest.fixture(scope="session", autouse=True)
def load_environment():
    """Load environment variables from .env file if it exists."""
    env_path = Path("config/.env")
    if env_path.exists():
        load_dotenv(env_path)
    else:
        os.environ.setdefault("DB_HOST", "localhost")
        os.environ.setdefault("DB_PORT", "5432")
        os.environ.setdefault("DB_NAME", "stock_automation")
        os.environ.setdefault("DB_USER", "trading_user")
        os.environ.setdefault("DB_PASSWORD", "test_password_only")
        os.environ.setdefault("ENVIRONMENT", "development")


@pytest.fixture
def temp_env_file(tmp_path):
    """Create a temporary .env file for testing."""
    env_content = """
DB_HOST=localhost
DB_PORT=5432
DB_NAME=test_db
DB_USER=test_user
DB_PASSWORD=test_pass
FERNET_KEY=test_key_12345678901234567890123456789012
ENVIRONMENT=development
"""
    env_file = tmp_path / ".env"
    env_file.write_text(env_content)
    return env_file


@pytest_asyncio.fixture
async def db_connection():
    """Async database connection fixture for tests."""
    conn = await asyncpg.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        port=int(os.environ.get("DB_PORT", "5432")),
        database=os.environ.get("DB_NAME", "stock_automation"),
        user=os.environ.get("DB_USER", "trading_user"),
        password=os.environ.get("DB_PASSWORD", "test_password_only"),
    )
    yield conn
    await conn.close()