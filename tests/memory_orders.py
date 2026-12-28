"""IntentStore without a database: same moves, same one-active-close rule."""

from dataclasses import replace
from datetime import datetime, timezone

from backend.services.orders import (
    ACCEPTED, ACTIVE, CLOSE, CREATED, ENTRY, SENDING, UNKNOWN, ActiveCloseExists,
    IllegalTransition, Intent, IntentStore, check_transition,
)


class MemoryIntentStore(IntentStore):
    def __init__(self):
        self.rows: dict[str, Intent] = {}

    async def record(self, tag, account_id, symbol, purpose, payload, parent, request,
                     position_id=None):
        if purpose == CLOSE and any(
                r.purpose == CLOSE and r.status in ACTIVE
                and (r.account_id, r.symbol) == (account_id, symbol) for r in self.rows.values()):
            raise ActiveCloseExists(f"{symbol} already has a close order that isn't finished")
        self.rows[tag] = Intent(tag, account_id, symbol, purpose, CREATED, parent, request,
                                None, datetime.now(timezone.utc), payload, position_id)

    async def mark(self, tag, status, order_id=None, message=None, session=None):
        row = self.rows[tag]
        if row.status != status:
            check_transition(tag, row.status, status)
        self.rows[tag] = replace(row, status=status, order_id=order_id or row.order_id)

    async def attempted(self, tag):
        if self.rows[tag].status != CREATED:
            raise IllegalTransition(f"order {tag} can't be sent again")
        await self.mark(tag, SENDING)

    async def finish_order(self, account_id, order_id, status, session):
        row = await self.by_order_id(account_id, order_id)
        if row and row.status in (ACCEPTED, UNKNOWN):
            await self.mark(row.tag, status)

    async def tags(self, account_id, symbol=None):
        return {r.tag: int(r.payload["side"]) if (r.payload or {}).get("side") else None
                for r in self.rows.values()
                if str(r.account_id) == str(account_id) and symbol in (None, r.symbol)}

    async def knows(self, account_id, order_id):
        return any(str(r.account_id) == str(account_id) and str(r.order_id) == str(order_id)
                   for r in self.rows.values())

    async def by_order_id(self, account_id, order_id):
        found = [r for r in self.rows.values()
                 if (r.account_id, r.order_id) == (str(account_id), str(order_id))]
        return found[-1] if found else None

    async def trigger_sending(self, tag, attempted):
        self.rows[tag] = replace(self.rows[tag], trigger_attempted=attempted,
                                 trigger_unknown=True)

    async def trigger_known(self, tag, price):
        row = self.rows[tag]
        self.rows[tag] = replace(row, trigger_unknown=False,
                                 trigger_price=row.trigger_price if price is None else price)

    async def expired(self):
        return []

    async def get(self, tag):
        return self.rows.get(tag)

    def _where(self, test, account_id, symbol):
        return [r for r in self.rows.values() if test(r)
                and (account_id is None or r.account_id == str(account_id))
                and (symbol is None or r.symbol == symbol)]

    async def unresolved(self, account_id=None, symbol=None):
        return self._where(lambda r: r.status in (CREATED, SENDING, UNKNOWN) or (
            r.status == ACCEPTED and (r.purpose in (ENTRY, CLOSE) or r.cancel_unconfirmed)),
            account_id, symbol)

    async def cancel_unconfirmed(self, account_id, order_id, doubt, session=None):
        row = await self.by_order_id(account_id, order_id)
        if row and row.status == ACCEPTED:
            self.rows[row.tag] = replace(row, cancel_unconfirmed=doubt)

    async def unfinished(self, account_id=None, symbol=None):
        return self._where(lambda r: r.status in ACTIVE, account_id, symbol)

    async def last_close(self, position_id):
        found = [r for r in self.rows.values()
                 if (r.position_id, r.purpose) == (position_id, "CLOSE")]
        return found[-1] if found else None

    async def last_child(self, parent, purpose):
        found = [r for r in self.rows.values() if (r.parent_tag, r.purpose) == (parent, purpose)]
        return found[-1] if found else None
