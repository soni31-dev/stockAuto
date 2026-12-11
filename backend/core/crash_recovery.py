"""Crash recovery manager for startup reconciliation.

On every system startup (before trading begins), reconcile DB positions
with the broker's live positions and verify / place emergency stop-losses
for any unprotected holdings.
"""

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.position import Position
from backend.services import orders

logger = logging.getLogger(__name__)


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
                # 0. Finish orders that were cut off, before anything below
                #    decides what is an orphan.
                from backend.services.order_recovery import resolve_orders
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
            p.get("symbol") for p in broker_positions if p.get("symbol")
        }
        db_symbols: set[str] = {p.symbol for p in db_positions}

        orphan_count = 0
        stale_count = 0
        matched_count = 0

        # Orphans at broker but not in DB — emergency protect
        for bp in broker_positions:
            sym = bp.get("symbol")
            if not sym:
                continue
            if sym not in db_symbols:
                logger.warning(
                    "ORPHAN position at broker: %s (account=%s)", sym, account_id
                )
                if await orders.is_blocked(account_id, sym):
                    # A close may already be on its way; another could open
                    # the opposite side.
                    from backend.services.critical_alert import send_critical_alert
                    await send_critical_alert(
                        f"orphan-unresolved:{account_id}:{sym}",
                        f"Startup: {sym} (account {account_id}) is open at the broker but not "
                        f"in our records, and one of its orders is unresolved. NOT closing "
                        f"it automatically — check FYERS now.")
                else:
                    await self._emergency_protect(client, bp, account_id)
                orphan_count += 1
            else:
                matched_count += 1

        # Stale in DB but not at broker — mark closed
        for dp in db_positions:
            if dp.symbol not in broker_symbols:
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

    async def _emergency_protect(
        self, client, broker_position: dict, account_id: str
    ) -> None:
        """Place emergency market SL for unprotected position.

        Constructs a stop-loss order based on position direction and current
        price.  If the order fails it is logged but never raises — the system
        should still proceed with recovery for other positions.
        """
        symbol = broker_position.get("symbol", "UNKNOWN")
        qty = abs(broker_position.get("netQty", broker_position.get("qty", 0)))
        side = broker_position.get("side", 0)

        if qty == 0:
            logger.info(
                "Skipping emergency protect for %s — zero quantity", symbol
            )
            return

        logger.critical(
            "Emergency SL needed for %s (qty=%s, side=%s)", symbol, qty, side
        )

        # Determine exit side: if long (side=1) we sell (-1), if short we buy
        exit_side = -1 if side == 1 else 1

        order_data = {
            "symbol": symbol,
            "qty": qty,
            "type": 2,  # Market order
            "side": exit_side,
            "productType": "INTRADAY",
            "limitPrice": 0,
            "stopPrice": 0,
            "offlineOrder": False,
        }

        try:
            response = await orders.send(client, account_id, order_data, orders.CLOSE)
            if response.success:
                logger.info(
                    "Emergency SL placed for %s: order_id=%s",
                    symbol,
                    response.order_id,
                )
            else:
                logger.error(
                    "Emergency SL FAILED for %s: %s", symbol, response.message
                )
        except Exception as e:
            logger.error("Emergency SL exception for %s: %s", symbol, e)
