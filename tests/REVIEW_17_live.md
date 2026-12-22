# REVIEW_17 — Stop quantity review

## Verdict: NOT SAFE

The sequential sweep, partial-fill recovery, PENDING-release gates, build, and regression suite pass. Four paths still leave a blocker: simultaneous stop placements can both pass the check, trade-book day net is mistaken for total held quantity on carried positions, a partial user stop prevents replacement coverage for the remainder, and one trade-book outage leaves excess working stops executable.

## Blockers

| Area | File:line | Finding and reproduction | Required fix |
|---|---|---|---|
| Concurrent place-time checks | [backend/services/orders.py](/Users/amit/Documents/stock_Automation-codex/backend/services/orders.py:2004) | `send()` reads current broker stop room, then awaits order-intent and journal writes before sending. There is no account+symbol reservation or lock spanning the check through broker visibility. Two concurrent `send_stop()` callers can both observe the same free room before either stop appears in the order book, then each send. The sequential tests in `tests/test_stop_room.py` pass but do not exercise this interleaving. This can leave working stop quantity above the shares during ordinary concurrent recovery/protection paths. | Serialize and reserve stop quantity per account+symbol before the broker read, covering in-flight sends until broker state is positively reconciled. Add a concurrent two-caller test with delayed broker visibility and assert aggregate working plus in-flight stop quantity never exceeds held shares. |
| Carried-in position quantity | [backend/services/stop_watchdog.py](/Users/amit/Documents/stock_Automation-codex/backend/services/stop_watchdog.py:240), [backend/services/orders.py](/Users/amit/Documents/stock_Automation-codex/backend/services/orders.py:2307) | `traded_net_by_symbol()` is today’s executed buy-minus-sell quantity. If a 10-share long was carried in and today’s executions net to 0, `traded.get(symbol, listed)` chooses 0 instead of the still-held 10 from positions. `_excess()` then regards the position’s sell stop as having nothing to protect and cancels it; `held_from_fyers()` likewise reports zero and refuses a replacement. A carried position with ordinary same-day round-trip activity can therefore lose its stop. | Combine the current broker position with today’s executions, or otherwise maintain a positively evidenced carried-position baseline. Never use today’s trade net alone as total held quantity when a carry-in exists. Add carried-in + net-zero and carried-in + partial-exit tests. |
| Partial manual stop during resize | [backend/services/stop_watchdog.py](/Users/amit/Documents/stock_Automation-codex/backend/services/stop_watchdog.py:280), [backend/services/stop_watchdog.py](/Users/amit/Documents/stock_Automation-codex/backend/services/stop_watchdog.py:458), [backend/services/orders.py](/Users/amit/Documents/stock_Automation-codex/backend/services/orders.py:2341) | `_excess()` correctly reserves user-owned stop quantity. After cancelling an oversized app stop, however, `_cancel_oversized()` calls `_place_again(..., abs(net))`, asking for a new stop for the *full* position. With 10 held and a user stop for 4, `send_stop()` rejects the app’s 10-share replacement because 4 + 10 > 10; it does not place the 6-share remainder. `tests/test_stop_room.py::TestOneNewStopAfterAnOversizedOne::test_not_beside_the_users_own` confirms only the 2-share manual stop remains against 6 held after cancellation. The uncovered shares have no app stop in ordinary operation. | Size replacement to held quantity minus all existing protective user stops, and retain the no-overcoverage guard. Add an assertion that a 4-share manual stop plus a replacement for 6 protects all 10 without cancelling the user stop. |
| Trade-book outage leaves excess live | [backend/services/stop_watchdog.py](/Users/amit/Documents/stock_Automation-codex/backend/services/stop_watchdog.py:303), [tests/test_stop_room.py](/Users/amit/Documents/stock_Automation-codex/tests/test_stop_room.py:103) | On a trade-book error, `_without_trade_book()` alerts and does not perform quantity cancellation. The regression test `test_no_quantity_cancel_without_the_trade_book` leaves two same-side 10-share stops working against 10 held. A single trade-book request failure therefore leaves executable quantity 20 until data recovers; if both stops fill, the broker can reverse. | When trade book data fails but positive position and order-book data remain available, reconcile excess app-owned quantity from the position evidence and cancel/confirm it. If the other evidence is also unclear, explicitly alert that overcoverage is still executable and block further stop placement until reconciled. Add outage tests for both orders (attached/unattached) and manual-stop mixes. |

## Requested behavior checks

- **PENDING without CONFIRMED:** passes the DB-up/row-gone case. `known_hold()` uses `_pending_hold()` and the pending-release tests verify the gates remain blocked until reconciliation writes `RELEASE_CONFIRMED` (`tests/test_hold_journal.py::TestAPendingReleaseIsHeldWithTheDatabaseUp`).
- **Sweep quantity accounting:** for readable trade and order books, the sweep sums remaining quantities, retains manual orders, cancels app-owned excess, and uses confirmed cancellation before attempting a replacement. Sequential extra-stop, user-stop, and partial-fill cases in `tests/test_stop_room.py` pass.
- **Newest-first requirement:** not established. `_excess()` prioritizes attached stops, and cancellation sorts only on whether an order is attached; it does not sort unattached orders by creation time. Selection therefore depends on FYERS order-book ordering. This does not invalidate the aggregate calculation after cancellation completes, but the requested newest-first policy is not guaranteed.
- **Partly filled entry:** passes the added tests. The remainder is cancelled and confirmed before a stop is sized to fills; a fill during cancellation produces a full-quantity stop; unclear cancellation creates a hold and alert and sends no stop.
- **Trade-book unavailable:** no quantity-based cancellation occurs and an alert is sent. This intentionally avoids cancelling on an unverified quantity, but leaves excess orders working until a readable cycle.

## Claude Code’s listed known issues, classified

| Issue | Classification | Reason |
|---|---|---|
| Carried-in positions | **BLOCKER** | Today’s trade net can be 0 or the wrong sign while a carried position remains open; ordinary trades can make the sweep cancel the protective stop. |
| Books down | **BLOCKER** | A single trade-book failure leaves a known overcovered stop set executable, as `test_no_quantity_cancel_without_the_trade_book` demonstrates. |
| Trailing stop pausing | **KNOWN ISSUE** | `modify_stop()` refuses to move a stop when broker books do not prove room. The old accepted stop stays in place; this pauses tightening but does not itself add quantity or remove protection. |
| False NO STOP-LOSS alert | **KNOWN ISSUE** | The app’s dashboard tracks its attached stop ID, so a protective user stop can be shown as missing. This is conservative and can create alert fatigue; it does not place or cancel an order. |
| Partly covering manual stop | **BLOCKER** | The resize path does not place only the uncovered remainder, as detailed above. |
| `send(..., STOP_LOSS)` still exists | **KNOWN ISSUE** | `orders.send()` remains callable without `check_room=True`, but the backend call-site search found no production caller passing `STOP_LOSS`; current production stop placements use `send_stop()`. The static guard is not an API-level fail-closed check. Make `send()` reject STOP_LOSS unless invoked through the checked wrapper. |

## Regression results

- Full backend suite, 10 randomized seeds: **4,434 passed, 2 skipped, 11 warnings** on every seed. Skips: configuration fixture (`.env` not created) and encryption (`FERNET_KEY` unset). The migration round-trip test passed in each run (049 → latest → 049 → latest; latest is 061).
- Focused stop-room tests: **27 passed**.
- Scratch-copy frontend build: passed; Vite transformed 2,179 modules.
- Scratch-copy smoke suite: **72 passed**.
- No live FYERS order endpoint was called. The test environment used the local isolated PostgreSQL cluster and a mock broker.

