#!/usr/bin/env python3
"""Supervised probe of FYERS' native stop-loss ("Smart SL") on an INTRADAY entry.

STANDALONE. Not part of the app and never imported by it. It places REAL orders,
outside the app's order path, order journal and safety checks: run it by hand,
watching FYERS, and only for this experiment.

On the server (it reads the deployed app's config and account, nothing else):

    /opt/stock_automation/venv/bin/python native_sl_probe.py \\
        --account NAME --symbol NSE:SUZLON-EQ --stop-loss 1.24 --tick 0.01

--stop-loss is a rupee distance from the fill (seen on 28 Dec 2026). The Smart
SL does not appear as a row in the API's order book, so at several points you
are asked what the FYERS app shows. DON'T cancel or edit anything in the app.

Buys ONE share (hard-coded), then waits for you to type each step's name:
entry, verify, modify, reconnect, exit, recheck, cancel. See
docs/NATIVE_STOPLOSS_PLAN.md. Every request and raw response goes to a log
directory, tokens redacted.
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
BUY = 1
MARKET = 2
ENDED = (1, 2, 5)  # cancelled, filled, rejected; anything else may still be working
TAG = "PROBE"      # never "SA...": the live app takes those for its own orders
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
CANT = {
    2: "Can't be tested with 1 share: it cannot fill partially.",
    3: "Can't be tested with 1 share: there is no partial exit.",
    6: "Can't be tested on purpose: it needs a real gap.",
}


class Probe:
    def __init__(self, client, patch_position, log: Log, args, ask=input, pause=time.sleep,
                 login=None, tag=None):
        self.client = client
        self.patch_position = patch_position
        self.log = log
        self.args = args
        self.symbol = args.symbol
        self.position_id = f"{args.symbol}-INTRADAY"
        self.ask = ask
        self.pause = pause
        self.login = login  # a fresh (client, patch_position), for the reconnect step
        self.tag = tag or TAG + datetime.now(IST).strftime("%H%M%S")
        self.answers: dict[int, str] = {}
        self.findings: dict[str, str] = {}
        self.entry_sent = False
        self.entry_id = None
        self.fill = 0.0
        self.distance = args.stop_loss  # what this run last set the stopLoss to
        self.pending_before_exit = False
        self.exit_sent = False
        self.after_exit = None   # "pending" / "gone", as the FYERS app showed it
        self.cancel_tried = False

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
            self.show(name, response)
        return response

    def show(self, name, response):
        print(f"\n--- {name} (raw) ---")
        print(json.dumps(self.log.redact(response), indent=2, default=repr))

    def rows(self, name: str, key: str, show=False):
        """The symbol's rows, or None if FYERS didn't answer properly."""
        response = self.call(name, show=show)
        if not isinstance(response, dict) or response.get("s") != "ok":
            return None
        return [r for r in response.get(key) or [] if r.get("symbol") == self.symbol]

    def orders(self, show=False):
        return self.rows("orderbook", "orderBook", show)

    def position(self, show=False):
        """(net quantity, the INTRADAY row's stopLoss), or (None, None) if unreadable."""
        rows = self.rows("positions", "netPositions", show)
        if rows is None:
            return None, None
        net = sum(int(r.get("netQty") or 0) for r in rows)
        row = next((r for r in rows if r.get("productType") == "INTRADAY"), {})
        return net, float(row.get("stopLoss") or 0)

    def tagged(self, row) -> bool:
        return str(row.get("orderTag") or "").split(":", 1)[-1] == self.tag

    def books(self):
        self.orders(show=True)
        self.call("tradebook", show=True)
        self.position(show=True)

    def app_shows_pending(self):
        while True:
            typed = self.ask("Look in the FYERS app. Is a Smart SL for this symbol still "
                             "pending? Type pending or gone: ").strip().lower()
            self.log.write("app shows", smart_sl=typed)
            if typed in ("pending", "gone"):
                return typed == "pending"

    def app_price(self):
        """The Smart SL's price as the FYERS app shows it, or None for none."""
        while True:
            typed = self.ask("Look in the FYERS app. Type the pending Smart SL's price, "
                             "or none: ").strip().lower()
            self.log.write("app shows", smart_sl_price=typed)
            if typed == "none":
                return None
            try:
                return float(typed)
            except ValueError:
                pass

    # ---- steps -------------------------------------------------------------

    def preflight(self) -> bool:
        orders, (net, _) = self.orders(), self.position()
        holdings = self.rows("holdings", "holdings")
        if orders is None or net is None or holdings is None:
            print("Refused: FYERS' order book, positions and holdings must all be readable.")
            return False
        if (net != 0 or any(o.get("status") not in ENDED for o in orders)
                or any(int(h.get("quantity") or 0) for h in holdings)):
            print(f"Refused: {self.symbol} already has a position, holding or working order. "
                  "Pick a symbol the account and the app are not using.")
            return False
        return True

    def entry(self):
        if not self.preflight() or self.app_shows_pending():
            print("Nothing sent.")
            return False
        payload = {
            "symbol": self.symbol, "qty": QTY, "type": MARKET, "side": BUY,
            "productType": "INTRADAY", "limitPrice": 0, "stopPrice": 0,
            "validity": "DAY", "disclosedQty": 0, "offlineOrder": False,
            "stopLoss": self.args.stop_loss, "takeProfit": 0, "orderTag": self.tag,
        }
        assert payload["qty"] == 1, "one share only"
        self.entry_sent = True
        response = self.call("place_order", payload, show=True)
        self.entry_id = str(response.get("id")) if response.get("id") else None
        if response.get("s") != "ok":
            print("\nThe entry was not accepted. It may still have gone: check FYERS. "
                  "Nothing is retried.")
        return True

    def verify(self):
        """Tag and stop as the books show them, then as the app shows them."""
        orders = self.orders(show=True)
        trades = self.rows("tradebook", "tradeBook", show=True)
        net, stop = self.position(show=True)
        if orders is None or trades is None or net is None:
            print("A book is unreadable: type verify to try again.")
            return
        entry = next((o for o in orders if str(o.get("id")) == self.entry_id or self.tagged(o)), {})
        if entry:
            self.entry_id = str(entry.get("id"))
        self.fill = float(entry.get("tradedPrice") or 0)
        mine = [t for t in trades if str(t.get("orderNumber")) == self.entry_id]
        self.findings["Order tag"] = (
            f"sent {self.tag}; order book shows {entry.get('orderTag')} "
            f"({'matches' if self.tagged(entry) else 'NOT ours'}); trade book shows "
            f"{[t.get('orderTag') for t in mine]} "
            f"({'matches' if mine and all(map(self.tagged, mine)) else 'NOT confirmed'})")
        print(f"Order tag: {self.findings['Order tag']}")
        print(f"Net {net}, fill {self.fill}, positions stopLoss {stop}, "
              f"entry stopLoss {entry.get('stopLoss')}")
        shown = self.app_price()
        expected = round(self.fill - self.args.stop_loss, 2)
        self.pending_before_exit = shown is not None
        self.answers[1] = (
            f"Sent stopLoss {self.args.stop_loss}, filled at {self.fill}; positions shows "
            f"{stop}; the app shows {shown if shown is not None else 'no Smart SL'} "
            f"(a distance from the fill would be {expected}).")

    def move_stop(self):
        """Bring the stop one tick closer through the position endpoint, and check it.
        A line saying what happened, or None if nothing was sent."""
        net, stop = self.position()
        if net != QTY or stop is None or abs(stop - self.distance) > self.args.tick / 2:
            print(f"Nothing sent: FYERS shows net {net}, stopLoss {stop}; this run expects "
                  f"{QTY} and {self.distance}.")
            return None
        new = round(stop - self.args.tick, 2)
        body = {"positionId": self.position_id, "stopLoss": new, "legType": 1}
        self.log.write("request", call="patch_positions", data=body)
        try:
            response = self.patch_position(body)
        except Exception as exc:  # noqa: BLE001
            response = {"s": "no-answer", "message": f"{type(exc).__name__}: {exc}"}
        self.log.write("response", call="patch_positions", data=response)
        self.show("patch_positions", response)
        self.pause(2)
        net, after = self.position(show=True)
        orders = self.orders(show=True) or []
        entry = next((o for o in orders if str(o.get("id")) == self.entry_id), {})
        accepted = after is not None and abs(after - new) < self.args.tick / 2
        if accepted:
            self.distance = new
        shown = self.app_price()
        self.pending_before_exit = shown is not None
        line = (f"asked for stopLoss {new}: answer {response.get('s')} "
                f"({response.get('message')}); positions shows {after}, entry order "
                f"{entry.get('stopLoss')}; the app shows {shown} "
                f"(fill - {new} = {round(self.fill - new, 2)}). "
                + ("VERIFIED in positions." if accepted else "NOT verified in positions."))
        print(line)
        return line

    def modify(self):
        line = self.move_stop()
        if line:
            self.findings["Modify via positions"] = line

    def reconnect(self):
        """Question 5: a new login, find the order by its tag, move the stop again."""
        if self.login is None:
            print("No login available.")
            return
        try:
            self.client, self.patch_position = self.login()
        except Exception as exc:  # noqa: BLE001 - the old client stays; try again
            self.log.write("reconnect failed", error=str(exc))
            print(f"Login failed: {self.log.redact(str(exc))}\nType reconnect to try again "
                  "(wait 30 s: a TOTP code works once).")
            return
        self.log.write("reconnected")
        orders = self.orders(show=True)
        if orders is None:
            print("Order book unreadable after the new login. Type reconnect to try again.")
            return
        found = [str(o.get("id")) for o in orders if self.tagged(o)]
        line = self.move_stop()
        self.answers[5] = (
            f"After a new login the tag found {found or 'NOTHING'} (entry {self.entry_id}); "
            + (line or "the stop was not moved."))

    def exit(self):
        net, _ = self.position()
        if net != QTY:
            print(f"Nothing sent: FYERS shows net {net} for {self.symbol}, not {QTY}.")
            return
        self.pending_before_exit = self.app_shows_pending()
        print("Exiting through the API. Do NOT cancel the Smart SL in the app.")
        # Never without an id: empty data would exit EVERY position.
        response = self.call("exit_positions", {"id": self.position_id}, show=True)
        self.exit_sent = True
        self.findings["Exit position"] = f"{response.get('s')} ({response.get('message')})"

    def recheck(self):
        self.pause(5)
        self.books()
        orders, (net, stop) = self.orders(), self.position()
        working = None if orders is None else [
            o.get("id") for o in orders if o.get("status") not in ENDED]
        pending = self.app_shows_pending()
        self.after_exit = "pending" if pending else "gone"
        print(f"API: net {net}, positions stopLoss {stop}, working order rows {working}. "
              f"App: Smart SL {self.after_exit}.")
        # Only our exit, with the stop seen pending before it and nothing cancelled since.
        if self.exit_sent and self.pending_before_exit and net == 0 and not self.cancel_tried:
            self.answers[4] = (
                ("NO: the Smart SL was still pending" if pending else
                 "Yes: the Smart SL was gone")
                + " after the exit-position call, with no manual cancel. Races were NOT "
                  "tested, nor a market-sell exit.")
        if pending:
            print("\n*** THE SMART SL IS STILL PENDING. If it triggers it can open a short. "
                  "Type cancel. ***")

    def cancel(self):
        """Remove what this run left behind. Only our stop, position and orders."""
        net, _ = self.position()
        if net != 0:
            print(f"Nothing sent: FYERS shows net {net}. Removing the stop now would leave "
                  "the share unprotected: exit first.")
            return
        orders = self.orders() or []
        ours = [o for o in orders if o.get("status") not in ENDED
                and (str(o.get("id")) == self.entry_id or self.tagged(o))]
        if not ours and self.after_exit == "gone":
            print("Nothing to cancel: the last recheck saw no pending Smart SL.")
            return
        for o in ours:
            if self.ask(f"Type cancel to cancel order {o.get('id')}: ").strip() == "cancel":
                self.cancel_tried = True
                self.call("cancel_order", {"id": o.get("id")}, show=True)
        if self.ask("Type remove to remove the stopLoss through positions: ").strip() == "remove":
            self.cancel_tried = True
            body = {"positionId": self.position_id, "stopLoss": None}
            self.log.write("request", call="patch_positions", data=body)
            try:
                response = self.patch_position(body)
            except Exception as exc:  # noqa: BLE001
                response = {"s": "no-answer", "message": f"{type(exc).__name__}: {exc}"}
            self.log.write("response", call="patch_positions", data=response)
            self.show("patch_positions", response)
        # The Smart SL has the entry order's id, so a cancel by that id may reach it.
        if self.entry_id and self.ask(
                f"Type cancel-id to send cancel for {self.entry_id}: ").strip() == "cancel-id":
            self.cancel_tried = True
            self.call("cancel_order", {"id": self.entry_id}, show=True)
        self.recheck()
        if self.after_exit == "pending":
            print("*** STILL PENDING: cancel it by hand in the FYERS app now. ***")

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
              f"stopLoss={self.args.stop_loss} tag={self.tag}")
        if not self.preflight():
            return
        if not self.step("entry", "BUY 1 share at market with the native stop", self.entry):
            return
        later = {"verify": self.verify, "reconnect": self.reconnect, "cancel": self.cancel}
        (self.step("verify", "check the tag and the stop", self.verify)
         and self.step("modify", "move the stop one tick closer via positions",
                       self.modify, later)
         and self.step("reconnect", "log in afresh, find the order and move the stop again",
                       self.reconnect, later)
         and self.step("exit", "exit the position through the API", self.exit, later)
         and self.step("recheck", "see whether the Smart SL was cancelled", self.recheck, later)
         and self.step("cancel", "cancel anything still pending", self.cancel,
                       {"recheck": self.recheck}))

    def final_state(self):
        net, stop = self.position()
        orders = self.orders()
        working = None if orders is None else [
            o.get("id") for o in orders if o.get("status") not in ENDED]
        print(f"\nAt exit: {self.symbol} net quantity {net}, working order rows {working}, "
              f"Smart SL after the exit: {self.after_exit or 'not checked'}.")
        if net != 0 or working != [] or (self.entry_sent and self.after_exit != "gone"):
            print("*** NOT CONFIRMED FLAT AND CLEAN. Check the FYERS app for a position AND "
                  "a pending Smart SL, and close them there. ***")
        self.summary()
        print(f"Log: {self.log.path}")

    def summary(self):
        print("\n=== The six questions ===")
        for n, question in QUESTIONS.items():
            if n in self.answers:
                verdict = f"ANSWERED: {self.answers[n]}"
            else:
                verdict = f"NOT ANSWERED. {CANT.get(n, 'Not by this run; check the log.')}"
            print(f"({n}) {question}\n    {verdict}")
        for name, line in self.findings.items():
            print(f"{name}: {line}")
        self.log.write("summary", answers=self.answers, findings=self.findings)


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
    p.add_argument("--stop-loss", type=float, required=True,
                   help="rupee distance from the fill")
    p.add_argument("--tick", type=float, required=True, help="the symbol's tick size")
    p.add_argument("--app-dir", default="/opt/stock_automation")
    p.add_argument("--log-dir", default=str(Path.home() / "native_sl_probe"))
    args = p.parse_args(argv)
    if not (args.symbol.startswith("NSE:") and args.symbol.endswith("-EQ")):
        p.error("--symbol must be an NSE equity, like NSE:IDEA-EQ")
    if args.stop_loss <= args.tick or args.tick <= 0:
        p.error("--tick must be positive and --stop-loss larger than it")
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
