"""A FYERS stand-in at SDK level: order book, trade book, positions, and faults.

``answers`` is what happens to each place_order in turn (then "ok"):
  ok           accepted and answered
  lost_after   accepted, but the answer never arrives
  lost_before  never arrives
  raise_after  accepted, then the SDK raises
  502 / 201    accepted, with a gateway error / "not acknowledged"
  reject       FYERS refuses it
"""

from backend.services.fyers_client import FyersAuthManager

# What fyers_apiv3 really returns when the network fails.
SDK_FAILURE = {"s": "error", "code": -99, "message": "Bad request"}


class FakeBroker:
    def __init__(self, *answers, price=100.0):
        self.answers = list(answers)
        self.orders: list[dict] = []      # what FYERS has
        self.sent: list[dict] = []        # what was tried
        self.modified: list[dict] = []    # changes tried
        self.price: float | None = price
        self.net: dict[str, int] = {}
        self.book_up = self.positions_up = True
        self.pending_market = False

    def lose_books_on_send(self):
        """The books are readable for the checks before an order, then go down as it goes."""
        real = self.place_order

        def place(data):
            self.book_up = False
            return real(data)

        self.place_order = place
        return self

    def place_order(self, data):
        self.sent.append(data)
        answer = self.answers.pop(0) if self.answers else "ok"
        if answer == "lost_before":
            return dict(SDK_FAILURE)
        if answer == "reject":
            return {"s": "error", "code": -99, "message": "RED:Margin shortfall"}
        order = self._accept(data)
        if answer == "raise_after":
            raise TimeoutError("read timed out")
        return {"lost_after": dict(SDK_FAILURE),
                "502": {"s": "error", "code": 502, "message": "Bad request"},
                "201": {"s": "ok", "code": 201, "message": "not acknowledged"},
                }.get(answer, {"s": "ok", "code": 1101, "id": order["id"], "message": "done"})

    def _accept(self, data):
        market = data["type"] == 2 and not self.pending_market
        order = {"id": f"O{len(self.orders) + 1}", "symbol": data["symbol"], "qty": data["qty"],
                 "side": data["side"], "type": data["type"], "stopPrice": data["stopPrice"],
                 "status": 2 if market else 6, "filledQty": data["qty"] if market else 0,
                 "tradedPrice": (self.price or 100.0) if market else 0,
                 "orderTag": f"1:{data['orderTag']}" if data.get("orderTag") else "2:Untagged"}
        self.orders.append(order)
        if market:
            self._fill(order)
        return order

    def _fill(self, order):
        s = order["symbol"]
        self.net[s] = self.net.get(s, 0) + order["side"] * order["qty"]

    def cancel_order(self, data):
        for o in self.orders:
            if o["id"] == data["id"] and o["status"] in (4, 6):
                o["status"] = 1
                return {"s": "ok"}
        return {"s": "error", "message": "not cancellable"}

    def modify_order(self, data):
        """The SDK's call (fyers_apiv3.FyersModel.modify_order). Tests replace
        update_order to inject faults."""
        return self.update_order(data)

    def update_order(self, data):
        self.modified.append(data)
        for o in self.orders:
            if o["id"] == data["id"] and o["status"] in (4, 6):
                o["stopPrice"] = data.get("stopPrice", o["stopPrice"])
                return {"s": "ok", "id": o["id"], "message": "modified"}
        return {"s": "error", "message": "not modifiable"}

    def orderbook(self, data=None):
        return {"s": "ok", "orderBook": [dict(o) for o in self.orders]} if self.book_up else dict(SDK_FAILURE)

    def tradebook(self, data=None):
        if not self.book_up:
            return dict(SDK_FAILURE)
        return {"s": "ok", "tradeBook": [
            {"orderNumber": o["id"], "orderTag": o["orderTag"], "tradedQty": o["filledQty"],
             "tradePrice": o["tradedPrice"]} for o in self.orders if o["filledQty"]]}

    def positions(self):
        if not self.positions_up:
            return dict(SDK_FAILURE)
        return {"s": "ok", "netPositions": [
            {"symbol": s, "netQty": n, "side": 1 if n > 0 else -1} for s, n in self.net.items()]}

    def quotes(self, data):
        if self.price is None:
            return dict(SDK_FAILURE)
        return {"s": "ok", "d": [{"n": s, "v": {"lp": self.price}} for s in data["symbols"].split(",")]}

    def history(self, data):
        return {"s": "ok", "candles": []}

    # --- for assertions ---

    def of_type(self, kind):      # 2 = market, 3 = stop-loss
        return [o for o in self.orders if o["type"] == kind]

    @property
    def working_stops(self):
        return [o for o in self.of_type(3) if o["status"] == 6]


def client_for(broker) -> FyersAuthManager:
    """The real client, talking to ``broker``."""
    manager = FyersAuthManager(app_id=f"FAKE-{id(broker)}", secret_key="x")
    manager._fyers_model = broker
    return manager


def cancels_show_in_book(client):
    """For a MagicMock client: make its cancel_order do what FYERS does. An
    accepted cancel shows that order CANCELLED (status 1, keeping any partial
    fill) in the mocked order book; a filled order stays filled. The close
    path needs FYERS to show that, not just the cancel's "ok" (Rule 1)."""
    async def cancel(order_id):
        resp = client.cancel_order.return_value
        book = client._fyers_model.orderbook.return_value
        if getattr(resp, "success", False) and isinstance(book, dict) \
                and book.get("s") == "ok":
            rows = [o for o in book.setdefault("orderBook", [])
                    if str(o.get("id")) == str(order_id)]
            for o in rows:
                if o.get("status") != 2:
                    o["status"] = 1
            if not rows:
                book["orderBook"].append({"id": str(order_id), "status": 1, "filledQty": 0})
        return resp
    client.cancel_order.side_effect = cancel
    return client
