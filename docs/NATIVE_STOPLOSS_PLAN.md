# FYERS native stop-loss: what we know and what is still open

The question behind this: can FYERS hold the stop for an INTRADAY position
(its "Smart SL") so the app no longer has to place and police its own stop
orders? Nothing in the app uses it yet, and no design decision is made here.

Evidence comes from `scripts/native_sl_probe.py`, a standalone script run by
hand. It is not part of the app.

## Run 1: 28 Dec 2026, SUZLON, 1 share, real FYERS

| Observed | Detail |
|---|---|
| `stopLoss` on an INTRADAY market entry is accepted | |
| The unit is a rupee distance from the fill | Fill 32.14, `stopLoss` 1.24, Smart SL at 30.90 |
| The market entry went as a LIMIT order | Order type 1 at 32.89 (FYERS' market protection), filled 32.14 |
| The Smart SL is a pending SELL LIMIT at exactly 30.90 | No trigger price. Held by FYERS, not at the exchange (FYERS app) |
| It has the same order id as the entry | `id_fyers` (FYERS app) |
| The API order book has **no separate stop row** | Only `stopLoss: 1.24`, `legType: 1` on the entry order and on the `netPositions` row |
| The entry showed `orderTag: "2:Untagged"` | The probe sent no tag |

The position was exited by hand in the FYERS app. **The Smart SL was not
cancelled automatically**: Amit cancelled it by hand with its cancel button (it
then showed Cancelled 0/1). No extra sell happened. Because of the manual
cancel, this run does not settle whether exiting a position cancels it.

The SSH session dropped (idle) before `modify-position` and `reconnect` ran.

## Still untested

- **Whether exiting the position cancels the Smart SL.** This is the key
  question. If it does not, a Smart SL left behind after a close is a sell order
  with no position under it, and filling it would open a short.
- Modifying the stop through the position endpoint.
- Finding and modifying it after a new login.
- Whether an `orderTag` sent with the entry appears in the order and trade books.
- Partial entry fills, and resizing after a partial or manual exit (1 share
  can't show either).
- A gap through the stop. The Smart SL is a plain limit with no trigger, so how
  FYERS releases it and what happens past the price are unknown.

## Run 2: what the probe does

    ssh -t root@SERVER tmux new -A -s probe \
      /opt/stock_automation/venv/bin/python /root/native_sl_probe.py \
      --account NAME --symbol NSE:SUZLON-EQ --stop-loss 1.24 --tick 0.01

`tmux` keeps the probe running if the connection drops; the same command
reattaches.

| Step | What it does | Evidence |
|---|---|---|
| `entry` | Buys 1 share with `stopLoss` and an `orderTag` (`PROBE...`; never `SA...`, which the app takes for its own) | |
| `verify` | Reads the order book, trade book and positions | Tag in both books, `stopLoss`, the price the FYERS app shows |
| `modify` | Moves the stop one tick closer through `PATCH /api/v3/positions` | Positions value and the app's price |
| `reconnect` | New login, finds the order by its tag, moves the stop again | Same |
| `exit` | FYERS' exit-position call. **No manual cancel in the app** | |
| `recheck` | Books, then whether the app still shows the Smart SL | Answers the key question |
| `cancel` | Only if something is still pending: offers to cancel it | |

Because the API does not list the Smart SL, "pending or gone" comes from what
the person running the probe sees in the FYERS app. A `stopLoss` value on a
positions row is not proof either way.

## What a redesign would have to solve

These follow from run 1. They hold whatever run 2 shows.

- **The app can't see the stop as an order.** Today's watchdog, stop-room check
  and no-stop banner all read stop orders from the order book. With a Smart SL
  only the `stopLoss` field is visible, and it is not yet known whether that
  field changes when the Smart SL is cancelled.
- **The stop shares the entry's order id**, so a cancel by id is ambiguous
  until tested.
- **It is held by FYERS**, so its behaviour in a gap or a FYERS outage can't be
  assumed to match an exchange-held SL-M.
- If run 2 shows that exiting does not cancel it, every close would need an
  explicit, confirmed removal of the stop, and there is no order row to confirm
  it against.
