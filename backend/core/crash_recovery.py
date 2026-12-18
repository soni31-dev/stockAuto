"""Crash recovery manager for startup reconciliation.

On every system startup (before trading begins), reconcile DB positions
with the broker's live positions and verify / place emergency stop-losses
for any unprotected holdings.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.position import Position

logger = logging.getLogger(__name__)


IST = timezone(timedelta(hours=5, minutes=30))


def _from_an_earlier_day(position) -> bool:
    opened = position.opened_at
    return isinstance(opened, datetime) and (
        opened.astimezone(IST).date() < datetime.now(IST).date())


class CrashRecoveryManager:
    """Startup recovery: reconcile DB positions with broker, verify SL orders."""

    async def run_startup_recovery(
        self,
        accounts: list[str],
        db_session: AsyncSession,
        fyers_clients: dict,
    ) -> dict:
        """Called on every system startup, before trading begins.

        Args:
            accounts: List of account IDs to reconcile.
            db_session: Async SQLAlchemy session.
            fyers_clients: Mapping of account_id -> FyersAuthManager instance.

        Returns:
            Summary dict with per-account reconciliation results.
        """
        summary: dict[str, dict] = {}

        for account_id, client in fyers_clients.items():
            logger.info("Starting crash recovery for account %s", account_id)
            try:
                # 0. The broker's state first: nothing is sent until it has
                #    been read, and orders that were cut off are finished
                #    before anything below decides what is an orphan.
                from backend.services.order_recovery import reconcile_account, resolve_orders
                if not await reconcile_account(client, account_id):
                    from backend.services.critical_alert import send_critical_alert
                    await send_critical_alert(
                        f"recovery:{account_id}",
                        f"Startup: FYERS' orders and positions can't be read for account "
                        f"{account_id}. It sends NO orders until they can.")
                    summary[account_id] = {
                        "skipped": "broker positions unavailable",
                        "orphans": 0, "stale": 0, "matched": 0, "broker_total": 0,
                        "db_total": len(await self._get_db_open_positions(
                            db_session, account_id)),
                    }
                    continue
                await resolve_orders({account_id: client}, "Startup recovery")
                # 1. Get broker positions
                broker_positions = await self._get_broker_positions(client)
                # 2. Get DB positions
                db_positions = await self._get_db_open_positions(
                    db_session, account_id
                )
                if broker_positions is None:
                    # Unknown is not "flat": reconciling against an empty list
                    # would mark real open positions CLOSED.
                    if db_positions:
                        from backend.services.critical_alert import send_critical_alert
                        await send_critical_alert(
                            f"recovery:{account_id}",
                            f"Crash recovery: broker positions unavailable for account "
                            f"{account_id}; {len(db_positions)} open position(s) NOT verified.",
                        )
                    summary[account_id] = {
                        "skipped": "broker positions unavailable",
                        "orphans": 0, "stale": 0, "matched": 0,
                        "broker_total": 0, "db_total": len(db_positions),
                    }
                    continue
                # 3. Reconcile
                result = await self._reconcile(
                    account_id, broker_positions, db_positions, client, db_session
                )
                summary[account_id] = result
                logger.info(
                    "Crash recovery complete for account %s: %s",
                    account_id,
                    result,
                )
            except Exception as e:
                logger.error(
                    "Crash recovery failed for account %s: %s", account_id, e
                )
                summary[account_id] = {"error": str(e)}

        return summary

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _get_broker_positions(self, client) -> list[dict] | None:
        """Fetch positions from FYERS API; None if they can't be read.

        Uses the low-level ``_fyers_model.positions()`` call which returns
        ``{"s": "ok", "netPositions": [...]}``.
        """
        try:
            model = getattr(client, "_fyers_model", None)
            if model is None:
                logger.warning("Client has no _fyers_model — skipping broker fetch")
                return None
            result = model.positions()
            if isinstance(result, dict) and result.get("s") == "ok":
                return result.get("netPositions", result.get("data", []))
        except Exception as e:
            logger.error("Failed to fetch broker positions: %s", e)
        else:
            logger.error("Broker positions request rejected: %s", result)
        return None

    async def _get_db_open_positions(
        self, session: AsyncSession, account_id: str
    ) -> list[Position]:
        """Fetch OPEN positions from database for account."""
        result = await session.execute(
            select(Position).where(
                Position.account_id == account_id,
                Position.status.in_(["OPEN", "ACTIVE"]),
            )
        )
        return list(result.scalars().all())

    async def _reconcile(
        self,
        account_id: str,
        broker_positions: list[dict],
        db_positions: list[Position],
        client,
        session: AsyncSession,
    ) -> dict:
        """Match broker vs DB positions, protect orphans.

        Returns:
            Summary dict with counts of orphans, stale, and matched positions.
        """
        broker_symbols: set[str] = {
            p.get("symbol") for p in broker_positions
            # FYERS lists positions closed today with a quantity of 0.
            if p.get("symbol") and p.get("netQty", p.get("qty", 0))
        }
        db_symbols: set[str] = {p.symbol for p in db_positions}

        orphan_count = 0
        stale_count = 0
        matched_count = 0

        # Orphans at broker but not in DB — emergency protect
        for bp in broker_positions:
            sym = bp.get("symbol")
            if sym not in broker_symbols:
                continue
            if sym not in db_symbols:
                logger.warning(
                    "ORPHAN position at broker: %s (account=%s)", sym, account_id
                )
                from backend.services.order_recovery import close_orphan
                await close_orphan(client, account_id, bp, "Startup")
                orphan_count += 1
            else:
                matched_count += 1

        # In our records but not held at the broker — mark closed, if FYERS
        # says so. Not being listed at all only counts for an earlier day's
        # position, which can't have outlived its day.
        listed = {p.get("symbol") for p in broker_positions}
        for dp in db_positions:
            if dp.symbol not in listed and not _from_an_earlier_day(dp):
                from backend.services.critical_alert import send_critical_alert
                await send_critical_alert(
                    f"not-listed:{account_id}:{dp.symbol}",
                    f"Startup: {dp.symbol} (account {account_id}) is open in our records but "
                    f"FYERS doesn't list it. NOT assuming it is closed; check FYERS.")
            elif dp.symbol not in broker_symbols:
                logger.warning(
                    "STALE position in DB: %s (account=%s)", dp.symbol, account_id
                )
                dp.status = "CLOSED"
                dp.exit_reason = "RECONCILIATION_STALE"
                dp.closed_at = datetime.now(timezone.utc)
                stale_count += 1

        await session.commit()

        return {
            "orphans": orphan_count,
            "stale": stale_count,
            "matched": matched_count,
            "broker_total": len(broker_positions),
            "db_total": len(db_positions),
        }
