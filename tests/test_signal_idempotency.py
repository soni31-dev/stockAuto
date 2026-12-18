"""A signal is traded once, ever, and scans never overlap."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from backend.api.routes import paper_trading as pt

SIGNAL = ("PAPER", "NSE:T-EQ", "15M", "Hammer", "LONG", "2026-12-10T10:00")


@pytest.fixture
async def clean_db():
    """Fresh engine on this test's loop; no leftover claims."""
    from sqlalchemy import text
    from backend.database import close_engine, get_async_session
    await close_engine()
    async with get_async_session() as s:
        await s.execute(text("DELETE FROM signal_claims"))
        await s.commit()
    yield
    async with get_async_session() as s:
        await s.execute(text("DELETE FROM signal_claims"))
        await s.commit()
    await close_engine()


@pytest.mark.database
class TestClaims:
    async def test_second_claim_refused(self, clean_db):
        assert await pt._claim_signal(*SIGNAL) is True
        assert await pt._claim_signal(*SIGNAL) is False

    async def test_survives_restart(self, clean_db):
        from backend.database import close_engine
        assert await pt._claim_signal(*SIGNAL) is True
        await close_engine()  # new process: no in-memory state
        assert await pt._claim_signal(*SIGNAL) is False

    async def test_concurrent_claims_have_one_winner(self, clean_db):
        wins = await asyncio.gather(*(pt._claim_signal(*SIGNAL) for _ in range(8)))
        assert sum(wins) == 1

    @pytest.mark.parametrize("i,other", [
        (0, "LIVE:acct"), (1, "NSE:U-EQ"), (2, "1H"), (3, "Doji"),
        (4, "SHORT"), (5, "2026-12-10T10:15"),
    ])
    async def test_any_different_part_is_a_different_signal(self, clean_db, i, other):
        assert await pt._claim_signal(*SIGNAL)
        changed = list(SIGNAL)
        changed[i] = other
        assert await pt._claim_signal(*changed)

    async def test_scan_lock_excludes_other_processes(self, clean_db):
        from sqlalchemy import text
        from backend.database import get_async_session
        ran = AsyncMock()
        ran.__name__ = "ran"
        guarded = pt._exclusive_scan(ran)
        async with get_async_session() as other:
            await other.execute(text("SELECT pg_advisory_xact_lock(:k)"),
                                {"k": pt._SCAN_LOCK_KEY})
            await guarded()
            ran.assert_not_called()
        assert pt._scan_status["running"] is False
        await guarded()
        ran.assert_awaited_once()


async def test_claim_failure_means_no_trade(monkeypatch):
    def broken():
        raise RuntimeError("db down")
    monkeypatch.setattr(pt, "get_async_session", broken)
    assert await pt._claim_signal(*SIGNAL) is False
