"""
Tests for AuditLog model and audit utility functions (Story 1.7).
"""

import logging
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import inspect

from backend.models.audit_log import AuditLog
from backend.models.base import Base
from backend.utils.audit import audit_trade_decision


class TestAuditLogModel:
    """Tests for AuditLog SQLAlchemy model."""

    def test_audit_log_model_creation_with_all_fields(self):
        """AuditLog model should be instantiable with all fields."""
        log_entry = AuditLog(
            event_type="trade_decision",
            event_description="Buy signal detected for RELIANCE",
            decision_reasoning="EMA crossover with high confidence",
            pattern_detected="bullish_engulfing",
            confidence_score=85,
            all_dimension_scores={"ema": 90, "rsi": 75, "volume": 80},
            trade_executed=True,
            symbol="RELIANCE",
            timeframe="5m",
        )
        assert log_entry.event_type == "trade_decision"
        assert log_entry.event_description == "Buy signal detected for RELIANCE"
        assert log_entry.decision_reasoning == "EMA crossover with high confidence"
        assert log_entry.pattern_detected == "bullish_engulfing"
        assert log_entry.confidence_score == 85
        assert log_entry.all_dimension_scores == {"ema": 90, "rsi": 75, "volume": 80}
        assert log_entry.trade_executed is True
        assert log_entry.symbol == "RELIANCE"
        assert log_entry.timeframe == "5m"

    def test_audit_log_model_defaults(self):
        """AuditLog should have trade_executed=False and server_default for logged_at."""
        log_entry = AuditLog(
            event_type="pattern_detection",
            event_description="Hammer pattern detected",
        )
        assert log_entry.trade_executed is False
        # logged_at uses server_default, so it's None until persisted
        assert log_entry.logged_at is None

    def test_audit_log_table_has_indexes(self):
        """AuditLog table should have indexes on event_type, symbol, logged_at."""
        table = AuditLog.__table__
        index_columns = set()
        for index in table.indexes:
            for col in index.columns:
                index_columns.add(col.name)

        assert "event_type" in index_columns, "event_type should be indexed"
        assert "symbol" in index_columns, "symbol should be indexed"
        assert "logged_at" in index_columns, "logged_at should be indexed"

    def test_audit_log_tablename(self):
        """AuditLog should use 'audit_log' as table name."""
        assert AuditLog.__tablename__ == "audit_log"

    def test_audit_log_extends_base(self):
        """AuditLog should extend the SQLAlchemy Base."""
        assert issubclass(AuditLog, Base)


class TestAuditLogAccountId:
    """Tests for account_id field on AuditLog model (Story 3A.4)."""

    def test_audit_log_has_account_id_column(self):
        """AuditLog table should have an account_id column."""
        table = AuditLog.__table__
        assert "account_id" in table.columns, "audit_log must have account_id column"

    def test_audit_log_account_id_is_uuid_fk(self):
        """account_id should be a UUID foreign key to accounts.id."""
        col = AuditLog.__table__.columns["account_id"]
        fk_targets = [fk.target_fullname for fk in col.foreign_keys]
        assert "accounts.id" in fk_targets, "account_id must FK to accounts.id"

    def test_audit_log_account_id_nullable(self):
        """account_id should be nullable for backward compatibility."""
        col = AuditLog.__table__.columns["account_id"]
        assert col.nullable is True, "account_id must be nullable for backward compat"

    def test_audit_log_account_id_indexed(self):
        """account_id should be indexed for query performance."""
        table = AuditLog.__table__
        index_columns = set()
        for index in table.indexes:
            for col in index.columns:
                index_columns.add(col.name)
        assert "account_id" in index_columns, "account_id should be indexed"

    def test_audit_log_creation_with_account_id(self):
        """AuditLog should accept account_id parameter."""
        log_entry = AuditLog(
            event_type="trade_decision",
            event_description="Buy signal for RELIANCE",
            account_id="test-account-uuid",
        )
        assert log_entry.account_id == "test-account-uuid"

    def test_audit_log_creation_without_account_id(self):
        """AuditLog should work without account_id (backward compat)."""
        log_entry = AuditLog(
            event_type="trade_decision",
            event_description="Buy signal for RELIANCE",
        )
        assert log_entry.account_id is None


class TestAuditTradeDecision:
    """Tests for audit_trade_decision() utility function."""

    @pytest.mark.asyncio
    async def test_inserts_record_into_database(self):
        """audit_trade_decision() should insert a record into the audit_log table."""
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_session_factory = MagicMock(return_value=mock_session)

        with patch("backend.utils.audit.get_async_session", mock_session_factory):
            await audit_trade_decision(
                event_type="trade_executed",
                event_description="Bought RELIANCE at 2500",
                decision_reasoning="Strong bullish signal",
                pattern_detected="bullish_engulfing",
                confidence_score=90,
                all_dimension_scores={"ema": 95},
                trade_executed=True,
                symbol="RELIANCE",
                timeframe="5m",
            )

        mock_session.add.assert_called_once()
        mock_session.commit.assert_awaited_once()

        # Verify the AuditLog instance was created with correct data
        added_obj = mock_session.add.call_args[0][0]
        assert isinstance(added_obj, AuditLog)
        assert added_obj.event_type == "trade_executed"
        assert added_obj.symbol == "RELIANCE"

    @pytest.mark.asyncio
    async def test_inserts_record_with_account_id(self):
        """audit_trade_decision() should pass account_id to AuditLog."""
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_session_factory = MagicMock(return_value=mock_session)

        with patch("backend.utils.audit.get_async_session", mock_session_factory):
            await audit_trade_decision(
                event_type="trade_executed",
                event_description="Bought RELIANCE at 2500",
                symbol="RELIANCE",
                account_id="test-account-uuid",
            )

        added_obj = mock_session.add.call_args[0][0]
        assert isinstance(added_obj, AuditLog)
        assert added_obj.account_id == "test-account-uuid"

    @pytest.mark.asyncio
    async def test_inserts_record_without_account_id(self):
        """audit_trade_decision() without account_id should default to None."""
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_session_factory = MagicMock(return_value=mock_session)

        with patch("backend.utils.audit.get_async_session", mock_session_factory):
            await audit_trade_decision(
                event_type="trade_decision",
                event_description="Test decision",
            )

        added_obj = mock_session.add.call_args[0][0]
        assert isinstance(added_obj, AuditLog)
        assert added_obj.account_id is None

    @pytest.mark.asyncio
    async def test_logs_warning_on_database_failure(self):
        """audit_trade_decision() should log WARNING on database failure, not raise."""
        mock_session = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        mock_session.commit = AsyncMock(side_effect=Exception("DB connection lost"))

        mock_session_factory = MagicMock(return_value=mock_session)

        with patch("backend.utils.audit.get_async_session", mock_session_factory):
            with patch("backend.utils.audit.logger") as mock_logger:
                # Should NOT raise an exception
                await audit_trade_decision(
                    event_type="trade_decision",
                    event_description="Test decision",
                )
                mock_logger.warning.assert_called_once()
