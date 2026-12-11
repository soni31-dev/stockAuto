"""IntentStore without a database."""

from dataclasses import replace
from datetime import datetime, timezone

from backend.services.orders import (
    CLOSE, DONE, ENTRY, NOT_PLACED, PENDING, PLACED, UNKNOWN, Intent, IntentStore,
)


class MemoryIntentStore(IntentStore):
    def __init__(self):
        self.rows: dict[str, Intent] = {}

    async def record(self, tag, account_id, symbol, purpose, payload, parent, request):
        self.rows[tag] = Intent(tag, account_id, symbol, purpose, PENDING, parent, request,
                                None, datetime.now(timezone.utc), 0, payload)

    async def mark(self, tag, status, order_id=None, message=None, session=None):
        if tag in self.rows:
            row = self.rows[tag]
            self.rows[tag] = replace(row, status=status, order_id=order_id or row.order_id)

    async def finish_order(self, account_id, order_id, session=None):
        for row in list(self.rows.values()):
            if (row.account_id, row.order_id, row.status) == (
                    str(account_id), str(order_id), PLACED):
                await self.mark(row.tag, DONE)

    async def attempted(self, tag):
        self.rows[tag] = replace(self.rows[tag], attempts=self.rows[tag].attempts + 1)

    async def release(self, *tags):
        for tag in tags:
            row = self.rows.get(tag)
            if row and row.status == PENDING and row.attempts == 0:
                await self.mark(tag, NOT_PLACED)

    async def get(self, tag):
        return self.rows.get(tag)

    def _where(self, test, account_id, symbol):
        return [r for r in self.rows.values() if test(r)
                and (account_id is None or r.account_id == str(account_id))
                and (symbol is None or r.symbol == symbol)]

    async def unresolved(self, account_id=None, symbol=None):
        return self._where(lambda r: r.status in (PENDING, UNKNOWN) or (
            r.status == PLACED and r.purpose in (ENTRY, CLOSE)), account_id, symbol)

    async def unfinished(self, account_id=None, symbol=None):
        return self._where(
            lambda r: r.status in (PENDING, UNKNOWN, PLACED), account_id, symbol)

    async def last_child(self, parent, purpose):
        found = [r for r in self.rows.values() if (r.parent_tag, r.purpose) == (parent, purpose)]
        return found[-1] if found else None
