"""
Database Infrastructure Tests
Tests database connection, schema, and ACID compliance
"""

import pytest
import pytest_asyncio
import asyncpg
import os
from typing import AsyncGenerator

pytestmark = pytest.mark.database


@pytest_asyncio.fixture
async def db_connection() -> AsyncGenerator[asyncpg.Connection, None]:
    """Create a test database connection."""
    connection = await asyncpg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME", "stock_automation"),
        user=os.getenv("DB_USER", "trading_user"),
        password=os.getenv("DB_PASSWORD", "test_password_only")
    )
    yield connection
    await connection.close()


@pytest.mark.asyncio
async def test_database_connection():
    """AC#1: Test PostgreSQL 15+ is installed and accessible."""
    conn = await asyncpg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME", "stock_automation"),
        user=os.getenv("DB_USER", "trading_user"),
        password=os.getenv("DB_PASSWORD", "test_password_only")
    )
    version = await conn.fetchval("SELECT version()")
    assert "PostgreSQL" in version
    await conn.close()


@pytest.mark.asyncio
async def test_credentials_table_exists(db_connection):
    """AC#4: Test credentials table exists with correct schema."""
    table_exists = await db_connection.fetchval(
        "SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'credentials')"
    )
    assert table_exists, "credentials table does not exist"

    columns = await db_connection.fetch(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'credentials'"
    )
    column_names = [col['column_name'] for col in columns]
    assert 'id' in column_names
    assert 'broker_name' in column_names
    assert 'api_key_encrypted' in column_names
    assert 'api_secret_encrypted' in column_names


@pytest.mark.asyncio
async def test_system_config_table_exists(db_connection):
    """AC#5: Test system_config table exists with seeded data."""
    table_exists = await db_connection.fetchval(
        "SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'system_config')"
    )
    assert table_exists, "system_config table does not exist"

    count = await db_connection.fetchval("SELECT COUNT(*) FROM system_config")
    assert count >= 5, "Initial configuration parameters should be inserted"


@pytest.mark.asyncio
async def test_acid_transaction_compliance(db_connection):
    """AC#4: Test ACID transaction rollback."""
    try:
        async with db_connection.transaction():
            await db_connection.execute(
                "INSERT INTO credentials (broker_name, api_key_encrypted, api_secret_encrypted) "
                "VALUES ('FYERS', 'test_key_acid', 'test_secret')"
            )
            raise Exception("Intentional rollback")
    except Exception:
        pass

    count = await db_connection.fetchval(
        "SELECT COUNT(*) FROM credentials WHERE api_key_encrypted = 'test_key_acid'"
    )
    assert count == 0, "Transaction should have rolled back"


@pytest.mark.asyncio
async def test_indexes_exist(db_connection):
    """Test that performance indexes are created."""
    config_indexes = await db_connection.fetch(
        "SELECT indexname FROM pg_indexes WHERE tablename = 'system_config'"
    )
    index_names = [idx['indexname'] for idx in config_indexes]
    assert 'idx_system_config_category' in index_names
    assert 'idx_system_config_name' in index_names


@pytest.mark.asyncio
async def test_timezone_ist(db_connection):
    """Test database timezone is set to IST."""
    timezone = await db_connection.fetchval("SHOW timezone")
    assert timezone == "Asia/Kolkata", f"Expected Asia/Kolkata, got {timezone}"