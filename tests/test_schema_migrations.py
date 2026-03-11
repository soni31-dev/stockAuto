"""
Tests for database schema migration SQL files (Story 3A.4).

Validates migration files exist, are idempotent, and contain
required SQL operations for adding account_id columns.
"""

import os
from pathlib import Path

import pytest

MIGRATIONS_DIR = os.path.join(
    os.path.dirname(__file__), "..", "database", "schemas", "migrations"
)


class TestAuditLogMigration:
    """Tests for 001_add_account_id_to_audit_log.sql."""

    def test_migration_file_exists(self):
        """Migration SQL file for audit_log should exist."""
        path = os.path.join(MIGRATIONS_DIR, "001_add_account_id_to_audit_log.sql")
        assert os.path.isfile(path), f"Migration file not found: {path}"

    def test_migration_adds_account_id_column(self):
        """Migration should contain ALTER TABLE to add account_id."""
        path = os.path.join(MIGRATIONS_DIR, "001_add_account_id_to_audit_log.sql")
        content = Path(path).read_text()
        assert "ALTER TABLE audit_log ADD COLUMN account_id UUID" in content

    def test_migration_backfills_default_account(self):
        """Migration should backfill existing rows with primary account."""
        path = os.path.join(MIGRATIONS_DIR, "001_add_account_id_to_audit_log.sql")
        content = Path(path).read_text()
        assert "account_name = 'primary'" in content
        assert "UPDATE audit_log" in content

    def test_migration_adds_fk_constraint(self):
        """Migration should add FK constraint to accounts.id."""
        path = os.path.join(MIGRATIONS_DIR, "001_add_account_id_to_audit_log.sql")
        content = Path(path).read_text()
        assert "FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE SET NULL" in content

    def test_migration_adds_index(self):
        """Migration should add index on account_id."""
        path = os.path.join(MIGRATIONS_DIR, "001_add_account_id_to_audit_log.sql")
        content = Path(path).read_text()
        assert "idx_audit_log_account_id" in content

    def test_migration_is_idempotent(self):
        """Migration should use IF NOT EXISTS for safe re-runs."""
        path = os.path.join(MIGRATIONS_DIR, "001_add_account_id_to_audit_log.sql")
        content = Path(path).read_text()
        assert "IF NOT EXISTS" in content


class TestOrbRangesMigration:
    """Tests for 002_add_account_id_to_orb_ranges.sql."""

    def test_migration_file_exists(self):
        """Migration SQL file for orb_ranges should exist."""
        path = os.path.join(MIGRATIONS_DIR, "002_add_account_id_to_orb_ranges.sql")
        assert os.path.isfile(path), f"Migration file not found: {path}"

    def test_migration_adds_account_id_column(self):
        """Migration should contain ALTER TABLE to add account_id."""
        path = os.path.join(MIGRATIONS_DIR, "002_add_account_id_to_orb_ranges.sql")
        content = Path(path).read_text()
        assert "ALTER TABLE orb_ranges ADD COLUMN account_id UUID" in content

    def test_migration_backfills_default_account(self):
        """Migration should backfill existing rows with primary account."""
        path = os.path.join(MIGRATIONS_DIR, "002_add_account_id_to_orb_ranges.sql")
        content = Path(path).read_text()
        assert "account_name = 'primary'" in content
        assert "UPDATE orb_ranges" in content

    def test_migration_adds_fk_constraint(self):
        """Migration should add FK constraint to accounts.id."""
        path = os.path.join(MIGRATIONS_DIR, "002_add_account_id_to_orb_ranges.sql")
        content = Path(path).read_text()
        assert "FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE SET NULL" in content

    def test_migration_adds_index(self):
        """Migration should add index on account_id."""
        path = os.path.join(MIGRATIONS_DIR, "002_add_account_id_to_orb_ranges.sql")
        content = Path(path).read_text()
        assert "idx_orb_ranges_account_id" in content

    def test_migration_is_idempotent(self):
        """Migration should use IF NOT EXISTS for safe re-runs."""
        path = os.path.join(MIGRATIONS_DIR, "002_add_account_id_to_orb_ranges.sql")
        content = Path(path).read_text()
        assert "IF NOT EXISTS" in content

    def test_migration_preserves_existing_unique_constraint(self):
        """Migration should NOT modify existing UNIQUE(symbol, trade_date)."""
        path = os.path.join(MIGRATIONS_DIR, "002_add_account_id_to_orb_ranges.sql")
        content = Path(path).read_text()
        assert "DROP CONSTRAINT" not in content
