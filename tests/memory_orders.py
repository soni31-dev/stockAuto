"""IntentStore without a database."""

from dataclasses import replace
from datetime import datetime, timezone

from backend.services.orders import ENTRY, PENDING, PLACED, UNKNOWN, Intent, IntentStore


class MemoryIntentStore(IntentStore):
    def __init__(self):
        self.rows: dict[str, Intent] = {}
        self.payloads: dict[str, dict] = {}
        self.attempts: dict[str, int] = {}

    async def record(self, tag, account_id, symbol, purpose, payload, parent, request):
        self.rows[tag] = Intent(tag, account_id, symbol, purpose, PENDING, parent, request,
                                None, datetime.now(timezone.utc))
        self.payloads[tag] = payload
        self.attempts[tag] = 0

    async def mark(self, tag, status, order_id=None, message=None):
        if tag in self.rows:
            row = self.rows[tag]
            self.rows[tag] = replace(row, status=status, order_id=order_id or row.order_id)

    async def attempted(self, tag):
        self.attempts[tag] += 1

    async def unresolved(self, account_id=None, symbol=None):
        return [r for r in self.rows.values()
                if (r.status in (PENDING, UNKNOWN) or (r.purpose, r.status) == (ENTRY, PLACED))
                and (account_id is None or r.account_id == str(account_id))
                and (symbol is None or r.symbol == symbol)]

    async def last_child(self, parent, purpose):
        found = [r for r in self.rows.values() if (r.parent_tag, r.purpose) == (parent, purpose)]
        return found[-1] if found else None
