"""Each account's trading settings, today's P&L, and loss-limit halts."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import or_, select, text

from backend.core.trade_gate import AccountState, net_pnl
from backend.core.trading_settings import ALL_NAMES, PAPER, TradingSettings, parse_settings
from backend.models.paper_position import PaperPosition
from backend.models.position import Position

IST = timezone(timedelta(hours=5, minutes=30))
D = Decimal


class SettingsUnavailable(RuntimeError):
    """No usable trading settings for this account and mode."""


def today_ist() -> date:
    return datetime.now(IST).date()


# --- Settings -------------------------------------------------------------


async def _settings_row(session, account_id: str, mode: str) -> dict | None:
    row = (await session.execute(
        text("SELECT * FROM trading_settings WHERE account_id = :a AND mode = :m"),
        {"a": account_id, "m": mode},
    )).mappings().first()
    return dict(row) if row else None


async def load_settings(session, account_id: str, mode: str) -> TradingSettings:
    """Raises SettingsUnavailable if missing, invalid or unreadable."""
    try:
        row = await _settings_row(session, account_id, mode)
        if row is None:
            raise ValueError("not set up yet")
        return parse_settings(row)
    except Exception as exc:
        raise SettingsUnavailable(
            f"{mode} trading settings for account {account_id}: {exc}") from exc


async def save_settings(
    session, account_id: str, mode: str, values: dict, changed_by: str,
    available_funds: Decimal | None = None,
) -> TradingSettings:
    """Validate, store, and audit every changed field, all in one transaction."""
    new = parse_settings(values, available_funds)
    old = await _settings_row(session, account_id, mode)

    columns = ", ".join(ALL_NAMES)
    await session.execute(
        text(f"""
            INSERT INTO trading_settings (account_id, mode, {columns}, updated_by)
            VALUES (:account_id, :mode, {", ".join(":" + f for f in ALL_NAMES)}, :by)
            ON CONFLICT (account_id, mode) DO UPDATE SET
                {", ".join(f"{f} = EXCLUDED.{f}" for f in ALL_NAMES)},
                updated_by = EXCLUDED.updated_by, updated_at = NOW()
        """),
        {"account_id": account_id, "mode": mode, "by": changed_by,
         **{f: getattr(new, f) for f in ALL_NAMES}},
    )
    for field in ALL_NAMES:
        before, after = (old or {}).get(field), getattr(new, field)
        if before != after:
            await session.execute(
                text("INSERT INTO settings_audit "
                     "(account_id, mode, field, old_value, new_value, changed_by) "
                     "VALUES (:a, :m, :f, :o, :n, :by)"),
                {"a": account_id, "m": mode, "f": field, "n": str(after), "by": changed_by,
                 "o": None if before is None else str(before)},
            )
    await session.commit()
    return new


async def is_live_mode(session) -> bool:
    value = (await session.execute(text(
        "SELECT parameter_value FROM system_config "
        "WHERE parameter_name = 'live_trading_enabled'"
    ))).scalar()
    return str(value or "").strip().lower() in ("true", "1", "yes")


# --- Today's state ----------------------------------------------------------


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=IST)
    return start, start + timedelta(days=1)


async def load_state(
    session, account_id: str, mode: str, marks: dict[str, float] | None = None,
    day: date | None = None,
) -> AccountState:
    """The account's net P&L, open exposure and trade count for ``day``.

    ``marks`` are live prices by symbol. An open position without one makes
    the P&L unknown (``pnl_known``): stored prices may be out of date.
    """
    marks = marks or {}
    day = day or today_ist()
    start, end = _day_bounds(day)

    if mode == PAPER:
        model, owner = PaperPosition, PaperPosition.owner_account_id
        opened, closed = PaperPosition.entry_time, PaperPosition.exit_time
    else:
        model, owner = Position, Position.account_id
        opened, closed = Position.opened_at, Position.closed_at

    rows = (await session.execute(
        select(model).where(
            owner == account_id,
            or_(model.status == "OPEN", opened.between(start, end), closed.between(start, end)),
        ).execution_options(populate_existing=True)
    )).scalars().all()

    gross = charges = used = D(0)
    open_count = trades = 0
    known = True

    def add(direction, entry, price, quantity):
        nonlocal gross, charges
        g, c, _ = net_pnl(direction, entry, price, quantity)
        gross += g
        charges += c

    for r in rows:
        opened_at = r.entry_time if mode == PAPER else r.opened_at
        closed_at = r.exit_time if mode == PAPER else r.closed_at
        # The half sold at 1R is its own row, but not its own trade.
        if opened_at and start <= opened_at < end and r.exit_reason != "PARTIAL_1R":
            trades += 1

        if r.status == "OPEN":
            open_count += 1
            used += D(str(r.entry_price)) * r.quantity
            price = marks.get(r.symbol)
            if price is None:
                known = False
            else:
                add(r.direction, r.entry_price, price, r.quantity)
            # Part of a live position already exited.
            done = getattr(r, "partial_exit_qty", None)
            if done:
                add(r.direction, r.entry_price, r.partial_exit_price, done)
        elif closed_at and start <= closed_at < end:
            # A live row reconciled at startup has no exit price: assume the stop.
            price = r.exit_price
            if price is None:
                price = r.stop_loss if mode == PAPER else r.sl_price
            add(r.direction, r.entry_price, price or r.entry_price, r.quantity)

    halt = (await session.execute(
        text("SELECT reason FROM trading_halts WHERE account_id = :a AND mode = :m AND halt_date = :d"),
        {"a": account_id, "m": mode, "d": day},
    )).scalar()

    return AccountState(
        net_pnl=gross - charges, gross_pnl=gross, charges=charges,
        open_positions=open_count, trades_today=trades, capital_used=used,
        halted=halt is not None, halt_reason=halt, pnl_known=known,
    )


async def accounts_trading_today(session, mode: str, day: date | None = None) -> set[str]:
    """Accounts with an open position, or one closed today."""
    start, end = _day_bounds(day or today_ist())
    if mode == PAPER:
        model, owner, closed = PaperPosition, PaperPosition.owner_account_id, PaperPosition.exit_time
    else:
        model, owner, closed = Position, Position.account_id, Position.closed_at
    rows = await session.execute(
        select(owner).where(
            owner.isnot(None), or_(model.status == "OPEN", closed.between(start, end))
        ).distinct()
    )
    return {str(r[0]) for r in rows}


async def open_positions(session, account_id: str, mode: str) -> list[dict]:
    if mode == PAPER:
        model, owner = PaperPosition, PaperPosition.owner_account_id
    else:
        model, owner = Position, Position.account_id
    rows = await session.execute(
        select(model.symbol, model.direction).where(owner == account_id, model.status == "OPEN"))
    return [{"symbol": r[0], "direction": r[1]} for r in rows]


async def record_halt(
    session, account_id: str, mode: str, pnl: Decimal | None, limit: Decimal | None,
    day: date | None = None, reason: str = "DAILY_LOSS_LIMIT",
) -> bool:
    """Stop trading for the day. True if it wasn't already stopped."""
    row = (await session.execute(
        text("INSERT INTO trading_halts (account_id, mode, halt_date, net_pnl, loss_limit, reason) "
             "VALUES (:a, :m, :d, :p, :l, :r) ON CONFLICT DO NOTHING RETURNING 1"),
        {"a": account_id, "m": mode, "d": day or today_ist(), "p": pnl, "l": limit, "r": reason},
    )).scalar()
    await session.commit()
    return row is not None


# --- Quote outages ----------------------------------------------------------


async def start_outage(session, account_id: str, mode: str, now: datetime) -> datetime:
    """Note that live prices are missing; returns since when (today)."""
    since = (await session.execute(
        text("INSERT INTO quote_outages (account_id, mode, since) VALUES (:a, :m, :now) "
             "ON CONFLICT (account_id, mode) DO UPDATE SET since = CASE "
             "  WHEN quote_outages.since < :midnight THEN EXCLUDED.since "  # an old day's
             "  ELSE quote_outages.since END RETURNING since"),
        {"a": account_id, "m": mode, "now": now,
         "midnight": datetime.combine(now.astimezone(IST).date(), time.min, IST)},
    )).scalar()
    await session.commit()
    return since


async def end_outage(session, account_id: str, mode: str) -> bool:
    """Prices are back, or no longer needed. True if there was an outage."""
    row = (await session.execute(
        text("DELETE FROM quote_outages WHERE account_id = :a AND mode = :m RETURNING 1"),
        {"a": account_id, "m": mode},
    )).scalar()
    await session.commit()
    return row is not None


async def accounts_without_quotes(session, mode: str) -> set[str]:
    rows = await session.execute(
        text("SELECT account_id FROM quote_outages WHERE mode = :m"), {"m": mode})
    return {str(r[0]) for r in rows}


async def accounts_to_monitor(session, mode: str) -> set[str]:
    return await accounts_trading_today(session, mode) | await accounts_without_quotes(session, mode)
