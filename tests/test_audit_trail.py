"""Tests for audit trail service and API.

Story 16.1: 5-Year Audit Trail with Immutable Logs
"""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.audit_logger import (
    EVENT_TRADE_ENTRY,
    EVENT_TRADE_EXIT,
    export_audit_csv,
    log_audit_event,
    query_audit_trail,
)

IST = timezone(timedelta(hours=5, minutes=30))


class TestLogAuditEvent:
    @pytest.mark.asyncio
    async def test_creates_record(self):
        db = AsyncMock()
        record = await log_audit_event(
            db,
            event_type=EVENT_TRADE_ENTRY,
            decision_data={"confidence": 75, "pattern": "hammer"},
            symbol="NSE:RELIANCE-EQ",
            account_id=1,
            actor="system",
        )
        db.add.assert_called_once()
        db.flush.assert_called_once()

    @pytest.mark.asyncio
    async def test_minimal_event(self):
        db = AsyncMock()
        await log_audit_event(
            db,
            event_type="system_start",
            decision_data={"version": "1.0"},
        )
        db.add.assert_called_once()


class TestExportAuditCSV:
    @pytest.mark.asyncio
    async def test_empty_export(self):
        db = AsyncMock()
        # Mock empty result
        mock_count = MagicMock()
        mock_count.scalar.return_value = 0
        mock_data = MagicMock()
        mock_data.scalars.return_value.all.return_value = []
        db.execute.side_effect = [mock_count, mock_data]

        csv_str = await export_audit_csv(
            db, start_date=date(2024, 1, 1), end_date=date(2024, 1, 31)
        )
        assert "ID" in csv_str
        assert "Timestamp" in csv_str
        assert "Event Type" in csv_str

    @pytest.mark.asyncio
    async def test_csv_has_header_row(self):
        db = AsyncMock()
        mock_count = MagicMock()
        mock_count.scalar.return_value = 0
        mock_data = MagicMock()
        mock_data.scalars.return_value.all.return_value = []
        db.execute.side_effect = [mock_count, mock_data]

        csv_str = await export_audit_csv(
            db, start_date=date(2024, 1, 1), end_date=date(2024, 12, 31)
        )
        lines = csv_str.strip().split("\n")
        assert len(lines) >= 1
        header = lines[0]
        assert "Decision Data" in header
