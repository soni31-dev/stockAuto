#!/usr/bin/env python3
"""Supervised probe of FYERS' native stop-loss on an INTRADAY entry.

STANDALONE. Not part of the app and never imported by it. It places REAL orders,
outside the app's order path, order journal and safety checks: run it by hand,
watching FYERS, and only for this experiment.

On the server (it reads the deployed app's config and account, nothing else):

    /opt/stock_automation/venv/bin/python native_sl_probe.py \\
        --account NAME --symbol NSE:IDEA-EQ --stop-loss 0.50 --tick 0.01 \\
        [--take-profit 1.00] [--exit-with market|position]

--stop-loss / --take-profit are sent to FYERS unchanged. FYERS' order placement
guide says they are points away from the price; its order page calls them a
price. The books after the entry show which it is.

Buys ONE share (hard-coded), then waits for you to type each step's name:
entry, books, modify, modify-position (optional), reconnect, exit, recheck, cancel.
It ends by saying which of the six native stop-loss questions the run answered.
Every request and raw response goes to a log directory, tokens redacted.
"""

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

QTY = 1  # the one-share limit: there is no option for it
IST = timezone(timedelta(hours=5, minutes=30))
BUY, SELL = 1, -1
MARKET = 2
CANCELLED, FILLED, REJECTED = 1, 2, 5
ENDED = (CANCELLED, FILLED, REJECTED)  # anything else may still be working
SDK_NO_ANSWER = (None, "Bad request", "invalid input please check your input")
POSITIONS_URL = "https://api-t1.fyers.in/api/v3/positions"
SECRET_KEYS = ("token", "secret", "password", "totp", "authorization", "auth_code", "pin")


class Log:
    def __init__(self, directory: Path):
        self.path = directory / "probe.jsonl"
        self.secrets: list[str] = []
        self._fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)

    def redact(self, value):
        if isinstance(value, dict):
            return {
                k: "<redacted>" if str(k).lower() in SECRET_KEYS
                or str(k).lower().endswith(("_token", "_secret")) else self.redact(v)
                for k, v in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self.redact(v) for v in value]
        if not isinstance(value, (str, int, float, bool, type(None))):
            value = repr(value)
        if isinstance(value, str):
            for secret in self.secrets:
                value = value.replace(secret, "<redacted>")
        return value

    def write(self, event: str, **data) -> None:
        line = {"at": datetime.now(IST).isoformat(), "event": event, **self.redact(data)}
        os.write(self._fd, (json.dumps(line, default=repr) + "\n").encode())
        os.fsync(self._fd)


QUESTIONS = {
    1: "Does INTRADAY honour stopLoss, and in what units?",
    2: "Are partial entry fills protected immediately?",
    3: "Does FYERS resize protection after partial/manual exits?",
    4: "Does closing the position cancel the stop automatically, including races?",
    5: "Can the stop be identified, modified and verified after reconnecting?",
    6: "What happens on a gap through the stop?",
}


class Probe:
    def __init__(self, client, patch_position, log: Log, args, ask=input, pause=time.sleep,
                 login=None):
        self.login = login  # a fresh (client, patch_position), for the reconnect step
        self.answers: dict[int, str] = {}
        self.client = client
        self.patch_position = patch_position
        self.log = log
        self.symbol = args.symbol
        self.args = args
        self.ask = ask
        self.pause = pause
        self.seen: set[str] = set()   # order ids that existed before the entry
        self.entry_id = None
        self.leg_id = None
        self.leg_seen = False
        self.filled_without_leg = False
        self.exit_sent = False

    # ---- reads -------------------------------------------------------------

    def call(self, name: str, request=None, show=False):
        """One SDK call: the request is logged before it goes, then the raw answer."""
        self.log.write("request", call=name, data=request)
        method = getattr(self.client, name)
        try:
            response = method() if request is None else method(data=request)
        except Exception as exc:  # noqa: BLE001 - logged; the outcome is unknown
            response = {"s": "no-answer", "message": f"{type(exc).__name__}: {exc}"}
        self.log.write("response", call=name, data=response)
        if show:
            print(f"\n--- {name} (raw) ---")
            print(json.dumps(self.log.redact(response), indent=2, default=repr))
        return response

    def rows(self, name: str, key: str, show=False):
        """The symbol's rows, or None if FYERS didn't answer properly."""
        response = self.call(name, show=show)
        if not isinstance(response, dict) or response.get("s") != "ok":
            return None
        return [r for r in response.get(key) or [] if r.get("symbol") == self.symbol]

    def orders(self, show=False):
        return self.rows("orderbook", "orderBook", show)

    def net_qty(self, show=False):
        rows = self.rows("positions", "netPositions", show)
        if rows is None:
            return None
        return sum(int(r.get("netQty") or 0) for r in rows)

    def working(self, orders):
        return [o for o in orders if o.get("status") not in ENDED]

    def books(self):
        """Order book, trade book and positions, raw; then this symbol's summary."""
        self.orders(show=True)
        self.call("tradebook", show=True)
        net = self.net_qty(show=True)
        orders = self.orders()
        print(f"\n=== {self.symbol}: net quantity {net if net is not None else 'UNREADABLE'} ===")
        if orders is None:
            print("Order book UNREADABLE. Look in FYERS.")
            return
        for o in orders:
            if str(o.get("id")) in self.seen:
                continue
            print("  id={id} side={side} type={type} status={status} qty={qty} "
                  "filled={filledQty} stopPrice={stopPrice} limitPrice={limitPrice} "
                  "parentId={parentId}".format_map({k: o.get(k) for k in (
                      "id", "side", "type", "status", "qty", "filledQty", "stopPrice",
                      "limitPrice", "parentId")}))
        self.find_leg(orders)

    def find_leg(self, orders):
        legs = [o for o in self.working(orders)
                if str(o.get("id")) not in self.seen and str(o.get("id")) != self.entry_id
                and o.get("side") == SELL and float(o.get("stopPrice") or 0) > 0]
        self.leg_id = str(legs[0]["id"]) if len(legs) == 1 else None
        if self.leg_id:
            self.leg_seen = True
            parent = legs[0].get("parentId")
            link = "matches the entry" if str(parent) == self.entry_id else "NOT the entry id"
            print(f"Stop leg: {self.leg_id} (parentId {parent}: {link})")
            self.answer_units(orders, legs[0])
        else:
            if not legs and any(str(o.get("id")) == self.entry_id and o.get("status") == FILLED
                                for o in orders):
                self.filled_without_leg = True
            print(f"Stop leg: {len(legs)} working sell stops found in the order book; none chosen.")

    def answer_units(self, orders, leg):
        """Question 1, from the stop as FYERS first showed it (before any change)."""
        if 1 in self.answers:
            return
        entry = next((o for o in orders if str(o.get("id")) == self.entry_id), {})
        fill = float(entry.get("tradedPrice") or 0)
        trigger, sent = float(leg.get("stopPrice") or 0), self.args.stop_loss
        near = 2 * self.args.tick + 1e-9
        if fill and abs((fill - trigger) - sent) <= near:
            units = "POINTS from the fill price"
        elif abs(trigger - sent) <= near:
            units = "an absolute PRICE"
        else:
            units = "UNCLEAR: compare these by hand"
        self.answers[1] = (f"Honoured. Sent {sent}, entry filled at {fill or 'unknown'}, stop "
                           f"trigger {trigger}: {units}. Leg type {leg.get('type')}, "
                           f"limitPrice {leg.get('limitPrice')}.")

    # ---- steps -------------------------------------------------------------

    def preflight(self) -> bool:
        orders, net = self.orders(), self.net_qty()
        holdings = self.rows("holdings", "holdings")
        if orders is None or net is None or holdings is None:
            print("Refused: FYERS' order book, positions and holdings must all be readable.")
            return False
        if net != 0 or self.working(orders) or any(int(h.get("quantity") or 0) for h in holdings):
            print(f"Refused: {self.symbol} already has a position, holding or working order. "
                  "Pick a symbol the account and the app are not using.")
            return False
        self.seen = {str(o.get("id")) for o in orders}
        return True

    def order(self, side: int, **extra):
        payload = {
            "symbol": self.symbol, "qty": QTY, "type": MARKET, "side": side,
            "productType": "INTRADAY", "limitPrice": 0, "stopPrice": 0,
            "validity": "DAY", "disclosedQty": 0, "offlineOrder": False,
            "stopLoss": 0, "takeProfit": 0, **extra,
        }
        assert payload["qty"] == 1, "one share only"
        return self.call("place_order", payload, show=True)

    def entry(self):
        if not self.preflight():
            return False
        response = self.order(BUY, stopLoss=self.args.stop_loss,
                              takeProfit=self.args.take_profit)
        if response.get("s") != "ok":
            print("\nThe entry was not accepted. If the message is not a clear rejection it "
                  "may still have gone: check FYERS. Nothing is retried.")
        self.entry_id = str(response.get("id")) if response.get("id") else None
        # The SDK's own "Bad request" means no real answer: that proves nothing.
        if (response.get("s") == "error" and not self.entry_id
                and response.get("message") not in SDK_NO_ANSWER):
            self.answers[1] = f"The entry with stopLoss was rejected: {response.get('message')}"
        return True

    def modify(self):
        self.raise_stop()

    def raise_stop(self):
        """Raise the stop leg's trigger one tick, then look for it in the order
        book. True: verified. False: sent, not seen. None: nothing sent."""
        orders = self.orders()
        if orders is None:
            print("Order book unreadable: nothing sent.")
            return None
        self.find_leg(orders)
        if not self.leg_id:
            typed = self.ask("Type the stop leg's order id (empty to send nothing): ").strip()
            self.leg_id = typed or None
        leg = next((o for o in self.working(orders)
                    if str(o.get("id")) == self.leg_id and str(o.get("id")) not in self.seen), None)
        if leg is None:
            print("No working stop leg of this run: nothing sent.")
            return None
        tick, leg_id = self.args.tick, self.leg_id
        target = round(float(leg["stopPrice"]) + tick, 2)
        payload = {"id": leg_id, "type": leg.get("type"), "stopPrice": target}
        if float(leg.get("limitPrice") or 0) > 0:
            payload["limitPrice"] = round(float(leg["limitPrice"]) + tick, 2)
        self.call("modify_order", payload, show=True)
        self.pause(2)
        self.books()
        now = next((o for o in self.working(self.orders() or []) if str(o.get("id")) == leg_id), None)
        verified = now is not None and abs(float(now.get("stopPrice") or 0) - target) < tick / 2
        print(f"Modify {'VERIFIED' if verified else 'NOT verified'}: wanted trigger {target}, "
              f"order book shows {now.get('stopPrice') if now else 'no working leg'}.")
        return verified

    def reconnect(self):
        """Question 5: a new login and client, and nothing remembered about the leg."""
        if self.login is None:
            print("No login available.")
            return
        before, self.leg_id = self.leg_id, None
        try:
            self.client, self.patch_position = self.login()
        except Exception as exc:  # noqa: BLE001 - the old client stays; try again
            self.log.write("reconnect failed", error=str(exc))
            print(f"Login failed: {self.log.redact(str(exc))}\nType reconnect to try again "
                  "(wait 30 s: a TOTP code works once).")
            self.leg_id = before
            return
        self.log.write("reconnected", leg_before=before)
        orders = self.orders()
        if orders is None:
            print("Order book unreadable after the new login. Type reconnect to try again.")
            return
        self.find_leg(orders)
        found = self.leg_id
        if not found:
            self.answers[5] = "After a new login NO stop leg could be identified."
        verified = self.raise_stop()
        if found:
            self.answers[5] = (
                f"After a new login the leg was identified ({found}, "
                f"{'same id' if found == before else f'id before: {before}'}); modify by one tick "
                + {True: "was verified in the order book.", False: "was NOT verified.",
                   None: "was not sent."}[verified])

    def modify_position(self):
        """FYERS' other way: change the stop through the position (points)."""
        typed = self.ask("New stop-loss in points (empty to send nothing): ").strip()
        if not typed:
            return
        body = {"positionId": f"{self.symbol}-INTRADAY", "stopLoss": float(typed), "legType": 1}
        self.log.write("request", call="patch_positions", data=body)
        try:
            response = self.patch_position(body)
        except Exception as exc:  # noqa: BLE001
            response = {"s": "no-answer", "message": f"{type(exc).__name__}: {exc}"}
        self.log.write("response", call="patch_positions", data=response)
        print(json.dumps(self.log.redact(response), indent=2, default=repr))
        self.pause(2)
        self.books()

    def exit(self):
        net = self.net_qty()
        if net != QTY:
            print(f"Nothing sent: FYERS shows net {net} for {self.symbol}, not {QTY}. "
                  "Selling now could open a short. Type books to look.")
            return
        if self.args.exit_with == "position":
            # Never without an id: empty data would exit EVERY position.
            self.call("exit_positions", {"id": f"{self.symbol}-INTRADAY"}, show=True)
        else:
            self.order(SELL)
        self.exit_sent = True

    def recheck(self):
        self.pause(3)
        self.books()
        orders = self.orders()
        left = None if orders is None else [
            o for o in self.working(orders) if str(o.get("id")) not in self.seen]
        self.answer_cancelled(left)
        if left is None:
            print("\nCould not read the order book. CHECK FYERS for a working order.")
        elif left:
            print(f"\n*** STILL WORKING after the exit: {[o.get('id') for o in left]}. "
                  "If it triggers, it can open a short. Type cancel. ***")
        else:
            print("\nNo order of this run is still working.")

    def answer_cancelled(self, left):
        """Question 4: only after our exit, with the share confirmed gone."""
        if not self.exit_sent or 4 in self.answers or left is None or self.net_qty() != 0:
            return
        how = "a market sell" if self.args.exit_with == "market" else "the exit-position call"
        if self.leg_seen:
            outcome = (f"NO: still working {[o.get('id') for o in left]}" if left
                       else "Yes: no order of this run is still working")
            self.answers[4] = (f"{outcome} after {how}. Races were NOT tested, "
                               "nor the other exit method.")

    def cancel(self):
        """Cancel what this run left working, one order at a time."""
        orders = self.orders()
        if orders is None:
            print("Order book unreadable: cancel it in FYERS.")
            return
        for o in self.working(orders):
            if str(o.get("id")) in self.seen:
                continue
            if self.ask(f"Type cancel to cancel order {o.get('id')}: ").strip() == "cancel":
                self.call("cancel_order", {"id": o.get("id")}, show=True)
        self.pause(2)
        self.books()

    # ---- the supervised loop -----------------------------------------------

    def step(self, name: str, what: str, action, also=()) -> bool:
        """Wait for the step's name to be typed. False: the user quit."""
        extras = {"books": self.books, **dict(also)}
        extras.pop(name, None)
        while True:
            prompt = f"\nType '{name}' to {what} ({', '.join(extras)}, skip, quit): "
            typed = self.ask(prompt).strip()
            self.log.write("typed", step=name, text=typed)
            if typed == name:
                return action() is not False
            if typed == "skip":
                return True
            if typed == "quit":
                return False
            if typed in extras:
                extras[typed]()

    def run(self):
        print(f"{self.symbol}, {QTY} share, INTRADAY, REAL MONEY. "
              f"stopLoss={self.args.stop_loss} takeProfit={self.args.take_profit}")
        if not self.preflight():
            return
        if not self.step("entry", "BUY 1 share at market with the native stop", self.entry):
            return
        later = {"modify-position": self.modify_position, "reconnect": self.reconnect,
                 "cancel": self.cancel}
        (self.step("books", "show the books and find the stop leg", self.books)
         and self.step("modify", "raise the stop trigger by one tick", self.modify, later)
         and self.step("modify-position", "change the stop through the position",
                       self.modify_position, later)
         and self.step("reconnect", "log in afresh, find the stop again and raise it one tick",
                       self.reconnect, later)
         and self.step("exit", f"sell the share early ({self.args.exit_with})", self.exit, later)
         and self.step("recheck", "see whether the stop was cancelled", self.recheck, later)
         and self.step("cancel", "cancel anything still working", self.cancel,
                       {"recheck": self.recheck}))

    def final_state(self):
        net, orders = self.net_qty(), self.orders()
        left = None if orders is None else [
            o.get("id") for o in self.working(orders) if str(o.get("id")) not in self.seen]
        print(f"\nAt exit: {self.symbol} net quantity {net}, working orders from this run {left}.")
        if net != 0 or left != []:
            print("*** NOT CONFIRMED FLAT AND CLEAN. Check FYERS and close it there. ***")
        self.summary()
        print(f"Log: {self.log.path}")

    def summary(self):
        cant = {2: "Can't be tested with 1 share: it cannot fill partially.",
                3: "Can't be tested with 1 share: there is no partial exit.",
                6: "Can't be tested on purpose: it needs a real gap. The leg type and "
                   "limitPrice under question 1 are a clue only."}
        if 1 not in self.answers and self.filled_without_leg and not self.leg_seen:
            self.answers[1] = ("The entry filled but NO stop order appeared in the order book. "
                               "Check the raw positions answer for stopLoss fields.")
        print("\n=== The six questions ===")
        for n, question in QUESTIONS.items():
            if n in self.answers:
                verdict = f"ANSWERED: {self.answers[n]}"
            elif n in cant:
                verdict = f"NOT ANSWERED. {cant[n]}"
            else:
                verdict = "NOT ANSWERED by this run. Check the log."
            print(f"({n}) {question}\n    {verdict}")
        self.log.write("summary", answers=self.answers)


# ---- connecting (server only) ----------------------------------------------

async def load_credentials(account_name: str):
    """The account's login details, read (never written) from the app's database."""
    from sqlalchemy import select

    from backend.core.config import get_settings
    from backend.database import get_async_session
    from backend.models.account import Account
    from backend.utils.encryption import CredentialManager

    async with get_async_session() as db:
        account = (await db.execute(
            select(Account).where(Account.account_name == account_name))).scalar_one_or_none()
    if account is None:
        sys.exit(f"No account named {account_name!r}")
    settings = get_settings()
    cm = CredentialManager(settings.fernet_key)
    return dict(
        fyers_id=account.fyers_id,
        totp_secret=cm.decrypt_credential(account.totp_secret_encrypted),
        pin=cm.decrypt_credential(account.pin_encrypted),
        app_id=account.fyers_app_id,
        secret_key=cm.decrypt_credential(account.api_secret_encrypted),
        redirect_url=settings.fyers_redirect_url,
    )


def connect(args, log: Log, log_dir: Path):
    """A function that logs in afresh (TOTP) and returns the probe's own
    (client, patch_position). The database is read once, here."""
    os.chdir(args.app_dir)  # the app reads config/.env from its own directory
    sys.path.insert(0, args.app_dir)
    import requests
    from fyers_apiv3 import fyersModel

    from backend.services.fyers_auto_login import auto_login

    creds = asyncio.run(load_credentials(args.account))
    log.secrets += [creds[k] for k in ("totp_secret", "pin", "secret_key")
                    if len(creds[k]) >= 6]
    app_id = creds["app_id"]

    def login():
        token = auto_login(**creds)["access_token"]
        log.secrets.append(token)
        for candidate in (token, f"{app_id}:{token}"):  # the same two forms the app tries
            client = fyersModel.FyersModel(client_id=app_id, token=candidate,
                                           is_async=False, log_path=str(log_dir))
            profile = client.get_profile()
            if profile.get("s") == "ok":
                return client, patcher(f"{app_id}:{candidate}")
        raise RuntimeError(f"FYERS rejected the token: {log.redact(profile)}")

    def patcher(header):
        def patch_position(body):
            reply = requests.patch(POSITIONS_URL, json=body, timeout=15,
                                   headers={"Authorization": header, "version": "3"})
            try:
                return reply.json()
            except ValueError:
                return {"s": "error", "status": reply.status_code, "text": reply.text}
        return patch_position

    return login


def first_login(login, log: Log):
    try:
        return login()
    except Exception as exc:  # noqa: BLE001 - nothing has been sent yet
        sys.exit(f"Login failed: {log.redact(str(exc))}")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--account", required=True, help="account name, as on the dashboard")
    p.add_argument("--symbol", required=True, help="e.g. NSE:IDEA-EQ")
    p.add_argument("--stop-loss", type=float, required=True, help="sent to FYERS unchanged")
    p.add_argument("--take-profit", type=float, default=0, help="optional, sent unchanged")
    p.add_argument("--tick", type=float, required=True, help="the symbol's tick size")
    p.add_argument("--exit-with", choices=("market", "position"), default="market",
                   help="market: a plain market sell (what the app does); "
                        "position: FYERS' exit-position call")
    p.add_argument("--app-dir", default="/opt/stock_automation")
    p.add_argument("--log-dir", default=str(Path.home() / "native_sl_probe"))
    args = p.parse_args(argv)
    if not (args.symbol.startswith("NSE:") and args.symbol.endswith("-EQ")):
        p.error("--symbol must be an NSE equity, like NSE:IDEA-EQ")
    if args.stop_loss <= 0 or args.take_profit < 0 or args.tick <= 0:
        p.error("--stop-loss and --tick must be positive")
    return args


def main():
    args = parse_args()
    log_dir = Path(args.log_dir).resolve() / datetime.now(IST).strftime("%Y%m%d-%H%M%S")
    log_dir.mkdir(parents=True, mode=0o700)
    os.umask(0o077)  # the SDK's own log files too
    log = Log(log_dir)
    login = connect(args, log, log_dir)
    client, patch_position = first_login(login, log)
    log.write("start", args={k: v for k, v in vars(args).items()})
    probe = Probe(client, patch_position, log, args, login=login)
    try:
        probe.run()
    except (KeyboardInterrupt, EOFError):
        print("\nInterrupted.")
    finally:
        probe.final_state()


if __name__ == "__main__":
    main()
