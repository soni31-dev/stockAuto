"""REVIEW_11: rotating the order journal can't hide an order from the
database-down fallback."""

import os
import threading
from datetime import datetime, timedelta, timezone

import pytest

from backend.services import orders
from tests.market_sim import ACCOUNT_ID
from tests.test_order_safety import alerts, world  # noqa: F401 (fixtures)
from tests.test_review6 import put_status

pytestmark = pytest.mark.database

SYMBOL = "NSE:ROT-EQ"


def old_journal(*entries):
    """Yesterday's journal, holding these."""
    at = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    path = orders._journal_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(orders._entry("BEGIN", at) + b"".join(
        orders._entry(kind, tag, at, *scope) for kind, tag, *scope in entries))
    return path


def send_line(tag):
    orders._scope[tag] = (ACCOUNT_ID, SYMBOL)
    orders._journal(tag)


def doubt():
    return orders.journal_in_doubt(ACCOUNT_ID, SYMBOL)


def archives():
    return [file for _, _, file in orders._archives()]


async def test_the_fallback_reads_the_archive_right_after_a_rotation(world):
    # final by the database, but the journal never got its CLEAR
    await put_status("T1", orders.FILLED)
    old_journal(("SEND", "T1", ACCOUNT_ID, SYMBOL))
    assert await orders.rotate_journal()
    assert not orders._journaled()              # the new one holds nothing
    assert "never answered" in doubt()


async def test_a_clear_after_the_rotation_settles_an_archived_send(world):
    await put_status("T1", orders.FILLED)
    old_journal(("SEND", "T1", ACCOUNT_ID, SYMBOL))
    assert await orders.rotate_journal()
    orders._journal_event("CLEAR", "T1")
    assert doubt() is None


@pytest.mark.parametrize("damage", ["unreadable", "no_begin", "torn"])
async def test_an_archive_that_cant_be_trusted_refuses(world, monkeypatch, damage):
    await put_status("T1", orders.FILLED)
    old_journal(("SEND", "T1", ACCOUNT_ID, SYMBOL), ("CLEAR", "T1"))
    assert await orders.rotate_journal()
    assert doubt() is None
    [file] = archives()
    if damage == "unreadable":
        file.unlink()
        file.mkdir()                            # reading it raises OSError
    elif damage == "no_begin":
        file.write_bytes(orders._entry("CLEAR", "T1", datetime.now(timezone.utc).isoformat()))
    else:
        with file.open("ab") as out:
            out.write(b"SEND torn")
    assert doubt() is not None


async def test_a_send_waits_for_the_rotation_to_finish(world, monkeypatch):
    """The writer and the swap share one lock: the SEND lands in the new file."""
    await put_status("T1", orders.FILLED)
    old = old_journal(("SEND", "T1", ACCOUNT_ID, SYMBOL), ("CLEAR", "T1")).read_bytes()
    real_link, started = os.link, []

    def link_while_another_sends(src, dst):
        writer = threading.Thread(target=send_line, args=("T2",))
        writer.start()
        writer.join(0.3)
        started.append((writer, writer.is_alive()))
        real_link(src, dst)

    monkeypatch.setattr(os, "link", link_while_another_sends)
    assert await orders.rotate_journal()
    [(writer, was_blocked)] = started
    writer.join(5)
    assert was_blocked and not writer.is_alive()
    [file] = archives()
    assert file.read_bytes() == old             # nothing landed in the archive
    assert "T2" in orders._journaled() and "never answered" in doubt()


@pytest.mark.parametrize("step", ["link", "replace"])
async def test_a_restart_mid_rotation(world, monkeypatch, step):
    await put_status("T1", orders.FILLED)
    old = old_journal(("SEND", "T1", ACCOUNT_ID, SYMBOL)).read_bytes()
    real = getattr(os, step)

    def dies(*args):
        if step == "link":
            real(*args)                         # archived, not yet replaced
        raise KeyboardInterrupt("killed")

    monkeypatch.setattr(os, step, dies)
    with pytest.raises(KeyboardInterrupt):
        await orders.rotate_journal()
    monkeypatch.setattr(os, step, real)
    assert orders._journal_file().read_bytes() == old
    assert "never answered" in doubt()
    send_line("T2")                             # life goes on
    assert "never answered" in doubt()
    assert await orders.rotate_journal() is True
    assert "never answered" in doubt()
    assert all(f.read_bytes().startswith(old) for f in archives())


async def test_not_rotated_while_the_database_cant_be_asked(world, monkeypatch):
    old = old_journal(("SEND", "T1", ACCOUNT_ID, SYMBOL)).read_bytes()

    async def down(*a, **kw):
        raise OSError("database unavailable")
    monkeypatch.setattr(orders.store, "any_unfinished", down)
    assert await orders.rotate_journal() is False
    assert orders._journal_file().read_bytes() == old and archives() == []


async def test_recovery_no_longer_rotates_it(world):
    from backend.services import order_recovery
    await put_status("T1", orders.FILLED)
    old = old_journal(("SEND", "T1", ACCOUNT_ID, SYMBOL), ("CLEAR", "T1")).read_bytes()
    await order_recovery.resolve_orders({}, "test")
    assert orders._journal_file().read_bytes().startswith(old) and archives() == []


def test_the_only_rotation_is_the_job_after_the_close():
    import inspect
    from pathlib import Path

    from backend.core import trading_orchestrator
    source = inspect.getsource(trading_orchestrator)
    job = source[source.index("self.rotate_journal, \"cron\""):][:200]
    assert "hour=16, minute=0" in job
    backend = Path(orders.__file__).resolve().parents[1]
    callers = {p.relative_to(backend).as_posix() for p in backend.rglob("*.py")
               if "rotate_journal" in p.read_text()}
    assert callers == {"main.py", "core/trading_orchestrator.py", "services/orders.py"}


async def test_a_send_while_the_database_is_asked_is_carried_over(world, monkeypatch):
    """Replay and never_sent read only the active journal: it must have the SEND."""
    await put_status("T1", orders.FILLED)
    old_journal(("SEND", "T1", ACCOUNT_ID, SYMBOL), ("CLEAR", "T1"))

    async def nothing_unfinished_then_a_send():
        send_line("T2")
        return False
    monkeypatch.setattr(orders.store, "any_unfinished", nothing_unfinished_then_a_send)
    assert await orders.rotate_journal()
    assert "T2" in orders._journaled() and "never answered" in doubt()
