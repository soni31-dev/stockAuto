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

## All three runs on 28 Dec, from the probe logs

Read from `/root/native_sl_probe/*/` on the server. All three runs used an
earlier copy of the script (no `orderTag`, no API exit); the current version has
not been copied to the server. Times are IST.

| Time | Side | Order id | Source | Type, limit, fill | `orderTag` | Placed by |
|---|---|---|---|---|---|---|
| 13:21:51 | BUY | 26122800327463 | `API` | 1 (LIMIT) 32.89, 32.14 | `2:Untagged` | probe |
| 13:34:28 | SELL | 26122800339309 | `W1`, `id_fyers` ends `WEB` | 2 (market), 32.10 | `1:Positions` | FYERS web, Positions screen |
| 15:06:16 | BUY | 26122800409652 | `API` | 1, 32.86, 32.12 | `2:Untagged` | probe |
| 15:09:57 | SELL | 26122800411626 | `W1`, `WEB` | 2, 32.06 | `1:Positions` | FYERS web, Positions screen |
| 15:14:46 | BUY | 26122800414945 | `API` | 1, 32.81, 32.07 | `2:Untagged` | probe |
| 15:22:04 | SELL | not in the logs | | | | **open** |

All were INTRADAY, quantity 1, filled.

**Confirmed**

- `stopLoss` on an entry does not create a second row in the API order book or
  trade book. In every read, before and after, there are only the entries and
  exits.
- While the position is open, the entry order and the `netPositions` row both
  carry `stopLoss: 1.24` and `legType: 1`.
- After the exit (and, by Amit's account, the cancel), the entry order reads
  `stopLoss: 0` and the positions row no longer has `stopLoss`. Seen for the
  first two entries.
- The order book therefore says nothing about who cancelled the first two Smart
  SLs: they have no row, source or message of their own.
- Trade-book rows carry `orderTag`, `orderNumber` and `orderDateTime`.
- The app's FYERS session kept working after all three probe logins: it
  computed the market regime from candles at 15:15 IST, after the last login at
  15:14:42, and logged no authentication error.

**Open**

- **Whether exiting cancels the Smart SL.** Amit cancelled the first two by hand
  and saw the third cancel by itself. The times noted for the cancels are
  13:34:29, 15:09:58 and 15:22:04, each within a second of its exit. That is
  very fast for a hand cancel, so it is worth checking whether FYERS had already
  cancelled them.
- Who placed the 15:22:04 sell, and what the books say about the third Smart SL.
  This needs today's order book. It can be read in the FYERS web order book or
  reports.
- Whether 15:22:04 was FYERS' own square-off. FYERS' notice moves equity
  intraday square-off from 15:15 to 15:20 from 5 June 2026
  ([notice](https://fyers.in/notice-board/revision-in-intraday-square-off-timings-effective-5th-june-2026)),
  so the time fits, which does not prove it. FYERS charges its own square-off at
  Rs 50 plus GST per executed order
  ([product recap](https://fyers.in/community/t/fyers-product-recap-june-2026/12293));
  the contract note will show whether it was charged.
- Modifying the stop through the position endpoint; finding it after a new login.
- Whether our own `orderTag` comes back in both books.
- Partial fills and resizing (1 share can't show either), and a gap through the
  stop.

## Next run: what the current probe does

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

These follow from run 1. They hold whatever a later run shows.

- **The app can't see the stop as an order.** Today's watchdog, stop-room check
  and no-stop banner all read stop orders from the order book. With a Smart SL
  only the `stopLoss` field is visible, and it is not yet known whether that
  field alone tells a cancelled Smart SL from a closed position.
- **The stop shares the entry's order id**, so a cancel by id is ambiguous
  until tested.
- **It is held by FYERS**, so its behaviour in a gap or a FYERS outage can't be
  assumed to match an exchange-held SL-M.
- If a later run shows that exiting does not cancel it, every close would need an
  explicit, confirmed removal of the stop, and there is no order row to confirm
  it against.
