# V1 core design review

**Verdict — BLOCK MERGE.** Reviewed `redesign/v1-core` through `8136aa18` against `target-v1-core-locked-2` at `3a70d24b`. The first check found the acceptance tree identical. All 61 lock-2 cases pass. The [extended target and named results](https://github.com/soni31-dev/stockAuto/blob/55693fdc2fc8bbefbd93bdd10a3aa5acfda96e1a/docs/TARGET_V1_CORE.md) reproduce 59 failures in 84 additional cases. The strongest counterexample needs no outage. A qualifying buy offset a manual short, and the emergency sell left the account flat. The user should still have been short seven shares.

A **BLOCKER** is reachable during normal trading or after one failure. All findings marked below meet that threshold. Prices and order sequences are observations from the repository's fake broker. No live order was placed. Source paths below are relative to `backend/` unless stated otherwise.

| Decision | Design verdict | Evidence |
|---|---|---|
| 1. Entry switches and continued protection | BLOCKER | A failed kill write reports success. Startup can serve traffic with zero protective schedulers. The authorized admin exception is refused. |
| 2. Outside orders and positions | BLOCKER | Entry, recovery and stale close paths can trade manual exposure. |
| 3. One settings-driven exit engine | BLOCKER | The normal decision is shared. Fill handling, settings and recovery can produce different stops. |
| 4. Strategy cleanup and saved weights | BLOCKER on one failed read | Retired rules are out of the scan. Failed weight loading silently changes which trades qualify. |
| 5. Replay parity | BLOCKER | The shared planner receives different candidates and replay misses intrabar exits. The same candles and recent history produced zero paper trades and three backtest trades. |

## 2. Ownership comes first

**BLOCKER — Ordinary entries can liquidate someone else's trade.** `api/routes/paper_trading.py:1955–1982,2017–2046,2167–2183` checks open application rows and requires a carried-in snapshot. Neither establishes that this symbol is free at order time. `services/orders.py:2047–2072,2115` checks switches and unresolved orders. The capacity check applies to stops. A buy can still net against an outside short.

* In the locked `open_pair` setup, insert an untagged seven-share short just before LIVE placement. The scan bought 100, could not place a stop for 100 against the resulting 93, then emergency-sold 93. Final net was **0 instead of −7**. The breach occurred on the buy, before the stop failed.
* With ten untagged long shares and the app buy still pending at zero filled, `enter()` returned success, recorded ten OPEN and placed a ten-share sell stop. `core/live_executor.py:245–265,310–335,371–388` uses acceptance and aggregate holdings as evidence of execution. The partial-fill handling only runs if the full stop cannot fit. Here it fits because the manual shares exist.

**BLOCKER — (a) Yes, adoption breaks decision 2.** A saved intent proves an attempted order. It gives no ownership of an unrelated fill. In `services/order_recovery.py:587–608,646–658`, a missing tag plus same-side net quantity creates a synthetic fill, even with no broker order ID. Startup calls this before reporting outsiders (`core/crash_recovery.py:52–71,170–180`). The monitor repeats it (`services/loss_limit.py:103–118`).

Reproduce with `FakeBroker("lost_before")`, `enter(client)`, an untagged buy of seven via `broker._accept(dict(MARKET, qty=7))`, then `recover(client)`. The only executed buy was manual. Recovery attached stop O2 to a new seven-share position. `_execute_auto_squareoff()` cancelled O2 and sold all seven. Keep an unproven entry unresolved and alert. The existing `tests/test_order_safety.py:401–414` expects adoption when both books lag. Those observations cannot distinguish a lost reply from an unrelated holding.

**BLOCKER — (b) Yes, two workers can act on the same position.** The deployment starts two workers (`deployment/stock-automation.service:19`). The startup file lock selects one scheduler. The other worker can acquire a client through reconnect (`api/routes/accounts.py:297–330`) and serve a manual close. The scan advisory lock serializes scans only. `_position_lock` is process-local (`api/routes/paper_trading.py:599,1891–1919,2379,2426–2459`, `api/routes/orders.py:251–277,352–357`).

I modeled that interleaving with two independent PostgreSQL sessions in one process. Both loaded the same OPEN ten-share row. The manual close finished and left net zero. An untagged buy of seven followed. The second session passed its stale row to `_close_live_position` and sold seven. The unique indexes in migration 054, lines 43–49, protect **unfinished** closes. The first close was terminal. The stop lock covers stop operations. Neither revalidates the open position before the second close (`api/routes/paper_trading.py:1206–1229,1294–1300,1338–1370`). A fresh flat reading would have prevented another sell.

The extended target also ran a second Python process while the scheduler owner was active. With the same SQL records and a copy of the fake broker book, it modified the owner's stop, cancelled it and submitted a new entry on another symbol. Each call reached the broker once. This tests execution authority separately from the stale-row interleaving. The HTTP test, close and scan paths also reached execution in the web process. Web startup itself sent a recovery stop.

**What the design protects.** Startup and monitoring report outside exposure, and the dashboard lists outside quantities and working orders (`services/order_recovery.py:995–1048`, `api/routes/positions.py:211–270`). The watchdog separates stops by attachment, tag or recorded ID (`services/stop_watchdog.py:234–280`). I found no automatic watchdog path selecting a wholly untagged, unrecorded manual order. At the order boundary, however, a stale command with the manual stop ID reached the fake cancellation endpoint. The equivalent modification was refused. `cancel` trusts callers while `modify_stop` requires an accepted app stop (`services/orders.py:2203–2221,2845–2886`).

Capping a close by recorded and broker quantity only works while the recorded shares still belong to the app. With ten shares filled and five already sold, a stale row caused a sale of ten, consuming five manual shares. Even when trade evidence was absent, foreign, untagged or unreadable, the app cancelled the stop and sold. Require net fills attributable to our tagged orders before acting.

**Separate operational risk — standalone native-stop experiment.** `scripts/native_sl_probe.py` runs outside the app and bypasses its switches and journal. The clean-symbol check cannot rule out a later manual order. A sole new sell stop is selected even with a different parent. Checking again after login does not prove the link. Modification accepts a new working ID and cancellation offers every new working order for confirmation (lines 156–166, 193–203, 231–255, 350–360). Position modification targets the symbol and exit uses aggregate quantity (295–323). Verify the link to this run before mutating anything. I reviewed this standalone experiment by source only and excluded it from application acceptance.

## 1. Switches and protective jobs

**Normal wiring holds.** Migration 064 provisions both switch rows. I found no kill or live-off branch disabling recovery, the scheduled scan, loss monitor, watchdog or 15:20 close. Both books are managed before entry selection (`main.py:81–125,132–155,185–192`, `api/routes/paper_trading.py:2379–2472,2666–2678`, `services/loss_limit.py:103–137,172–176`). The separate one-second loop is a placeholder (`core/trading_orchestrator.py:620–639`). Protection depends on the scheduled jobs.

**BLOCKER — Kill acknowledgement precedes durability.** Fail the database connection used by `save_switch` once. `trading_killall` returned success. A fresh switch manager reading the database then allowed entry. The write error alerts and returns normally, leaving only local state (`core/kill_switch.py:65–78,157–207`, `api/routes/system.py:124–141`, `api/routes/accounts.py:370–381`). A second worker can continue trading. Acknowledge only a committed switch change and treat missing or unreadable state as closed to entries.

**BLOCKER — Entry authorization can go stale.** Commit live-off in another session immediately before the ENTRY record is saved. No broker call has happened yet. The buy and stop still went out. `services/orders.py:2047–2056,2076–2115` awaits journal/database work between the check and submission. Paper likewise checks kill before several awaits and a separate insert (`api/routes/paper_trading.py:2019–2035,2113–2122`). Serialize switch acknowledgements with entry dispatch. A submission already at FYERS cannot be recalled by a switch.

**BLOCKER — One startup error disables all protection.** Fail the first database connection after acquiring the startup lock, restore it, then start a second lifespan while the first is serving. Both yielded with **zero orchestrators**. The owner catches the exception and retains the lock until shutdown. The other worker skips setup. Scheduler construction errors are also swallowed (`main.py:38–52,185–194,210–233`). Fail startup of the trading worker if it cannot own and start protection.

**BLOCKER — The authorized admin test cannot run with live off.** Loop 1 permits one share with server permission on and both kills off. The preflight and order boundary both apply the strategy toggle (`services/live_test_order.py:61–66,132–133`, `services/orders.py:1997–2015,2047–2052`). A valid request returns 409. Turning on live to run the test would also enable eligible strategies. Preserve the admin and exact `BUY 1 <symbol>` check (`api/routes/orders.py:387–405`), fixed quantity (`services/live_test_order.py:93–99`), server permission and kill checks. Scope the exception to the validated test command. A qualifying live-off scan correctly stays on paper.

**BLOCKER — The test sell bypasses the normal close.** Sell the test share manually while the test cancels its stop. The test then sold another share, leaving **−1**. It checks flatness only after submitting the sell (`services/live_test_order.py:205–224,242–271`). A CLOSE label can therefore create new exposure even with entries disabled. Route this through the same ownership and close checks.

## 3. Shared rule, different fill handling

The normal scans call `core/exit_decision.py:37–71` through `api/routes/paper_trading.py:1038–1048,2404–2409,2445–2459`. Stop, target, partial and trailing priority are shared. Live recalculates the trail from the candle at lines 1112–1125 and reconstructs breakeven at 1452–1457. The following differences affect actual decisions.

* **BLOCKER — Recovered partial.** Open 100 at ₹100, stop ₹98, partial enabled and trailing off. At ₹102 let the sell fill, lose its reply and expose the fill only during recovery. Both modes retained 50 shares. Paper moved to ₹100. The replacement live stop was **₹98**. Recovery books the quantity and restores the old stop, so the next scan considers the partial complete (`services/order_recovery.py:401–434,453–465,566–571`, `api/routes/paper_trading.py:1068–1073,1533–1540,2450`).
* **BLOCKER — Settings reread after execution.** With 3R and trailing off saved, fail just the post-fill LIVE profile read. The stored position had **2R and trailing on**. `core/live_executor.py:276–289,371–387` substitutes class defaults. Partial comes separately from the request, defaulting to false outside the scan. Freeze the entire validated profile in the entry intent.
* **BLOCKER — Reference price becomes fill price.** With a ₹100 request, ₹98 stop and confirmed ₹101 fill, the position recorded ₹100 and ₹2 risk. A ₹102 partial would trigger at just one-third of the actual ₹3 risk, with a losing “breakeven” stop. See `core/live_executor.py:60,245–265,371–385`. Use the confirmed fill price and quantity.
* **BLOCKER — Test buy interrupted after fill.** Interrupt before the first fill poll, then recover the tagged ₹100 buy. Recovery attempted a stop at **₹0** and the fake run persisted no position. The test saves zero prices and calculates real values only locally. Recovery replaces quantity alone (`services/live_test_order.py:93–99,132–148`, `services/order_recovery.py:597–601,647–658`). The observed zero is the submitted payload. Actual FYERS handling was not tested.

## 4. Strategy cleanup

The scan removes the directional veto, ORB signal, duplicate event source and smart time-stop. Real regime scoring and the HIGH calendar gate remain. Migration 065 archives retired settings while retaining historical range data. The locked API, UI and default checks pass. Saved weights feed the scan (`api/routes/paper_trading.py:1747–1761,2272–2275,2359–2375,2519–2524`).

**BLOCKER — A failed read silently changes the strategy.** `core/dimension_integration_engine.py:110–137` substitutes defaults on a failed query. Use the locked strategy fixture at 11:00, threshold 40, minimum net R/R 1, all weight on RSI, and indicator points EMA 25, RSI 0, MACD 20, support/VWAP 20. With saved weights there were zero entries. Fail that one SELECT on the same candles and **three entries** open with no scan errors. The extended tests also show LIVE submissions after a failed weight or blocklist read, paper entries after failed blocklist or trade-quality reads, and replay entries with missing inputs. The account settings failure controls pass. Skip entries on missing configuration and keep managing open positions.

## 5. Backtest and paper replay

**BLOCKER — Shared sizing, different admission.** Both paths use `plan_trade` and the same charge calculation (`api/routes/paper_trading.py:2043–2056`, `core/backtest_engine.py:285–296,375–391`). But the scan computes a rolling pattern blocklist and applies it before sizing (`api/routes/paper_trading.py:1707–1717,2307–2310,2519–2524`). Replay constructs rules with an empty blocklist and never updates it (`core/backtest_engine.py:234–254`, `api/routes/paper_trading.py:1591`).

I used the locked RELIANCE session and profile, seeded four closed losses on other symbols the previous day for each of Marubozu 15M and 1H, and set the blocklist clock to the simulated day. Paper rejected both patterns and made **zero trades**. The backtest with that history available made **three trades of 99, 98 and 97 shares**. The locked case starts with empty history. Replay also omits the sector adjustment and always uses the candle proxy where a scan can use depth (`api/routes/paper_trading.py:1608–1630,1769–1770`). The API picks the first usable active PAPER profile by account name (`api/routes/backtest.py:131–142,203–205`). State which account and history a comparison uses.

**BLOCKER — Historical exits miss the candle range and misprice stop gaps.** Completed candles retain OHLCV. Five seconds into each bar the engine samples its open, manages positions once and then enters. There is no evaluation of the range held after entry (`core/backtest_engine.py:153–168,245–254,269–278`, `tests/market_sim.py:72–96,138–151`). Even the matching paper fixture can miss a round trip through a trigger. The shared decision returns the stop level when the opening price has already crossed it (`core/exit_decision.py:55–60`).

With a ₹100 entry, ₹2 risk and 2R target, both long and short runs missed intrabar stops, targets, simultaneous touches and entry-bar exits. Exact touches also waited until square-off. A gap through the stop booked ₹98 instead of ₹97 long and ₹102 instead of ₹103 short. Next-open entries and gaps past the target (₹105 long, ₹95 short) passed. Use completed signals for next-open entries. For the time held, check the opening gap and then the high and low, including equality. Fill gaps at the open and other hits at the trigger. Give the stop priority when both levels are touched. Keep the range unavailable to the decision that opened the trade.

## Simpler design and release checks

1. **One supervised trading worker owns execution.** HTTP workers submit durable commands. Serialize changes for each account and symbol, including test orders, manual actions, recovery and scheduled exits. Process switch changes in the same order as entry dispatch. Re-read the current position and validate its version before acting. Keep the broker journal and unique active-order constraint for crash recovery.
2. **Require proof of ownership at the broker boundary.** Block new entries on conflicting outside exposure or working orders. Sum trade-book fills linked to our tagged orders and subtract confirmed exits. Check the order itself before every cancellation or modification. An aggregate net quantity can cap an exit but cannot prove ownership. When attribution is ambiguous, leave outside orders alone, show the discrepancy and alert. The seven-share, pending-buy and stale-session cases must send no order against those shares.
3. **One decision and fill transition.** Persist the profile, confirmed fill, reason, quantity and requested next stop. Apply that transition on immediate, delayed and simulated fills. The authorized one-share test uses the same entry and close path with only the dashboard toggle waived for its buy. Require identical remaining protection after a lost partial reply.
4. **One scan with explicit inputs.** Supply time, market observations, account settings and as-of trade history to the same scan. Rebuild rolling gates from replay history. Compare the same input snapshots and disclose unavailable depth or intrabar data. Use one candle execution model for simulated exits and repeat the parity test with losing history.

## Locked reproductions

The following modules live under `tests/acceptance/v1_core/` on `target/v1-core`. Counts include parameter variants. The [target document](https://github.com/soni31-dev/stockAuto/blob/55693fdc2fc8bbefbd93bdd10a3aa5acfda96e1a/docs/TARGET_V1_CORE.md) gives each test name and its observed result.

| Module | Failed | What the failures expose |
|---|---:|---|
| `test_switch_failures.py` | 6 | Global and account kill writes, late live-off and kill changes, database and scheduler startup failures |
| `test_execution.py` | 7 | Missing worker isolation, second process, web startup, test order with either toggle, manual close and scan |
| `test_tagged_fills.py` | 11 | Manual short, pending and lost entries, missing trade evidence, stale quantities and closes, cancellation of a manual stop |
| `test_admin_order.py` | 4 | Refused exception, separate close, accidental short and interrupted buy |
| `test_fill_transition.py` | 5 | Wrong fill price, lost settings, missing partial, recovered stop and separate state transitions |
| `test_scan_inputs.py` | 10 | Different scans, missing inputs and omitted loss history |
| `test_candle_execution.py` | 10 | Intrabar stops, targets, both-hit priority, entry-bar exits and stop gaps in both directions |
| `test_loop1.py` | 6 | Exact stop, target and simultaneous touches in both directions |

## Verification

The first check on the current redesign found identical acceptance trees. The application, test, deployment and database trees have not changed since the earlier review at `412655fd`. The standalone probe changed. The original 14 temporary counterexamples now have locked regression coverage.

```text
git diff --exit-code target-v1-core-locked-2 origin/redesign/v1-core -- tests/acceptance/
exit 0, no output
git rev-parse target-v1-core-locked-2:tests/acceptance origin/redesign/v1-core:tests/acceptance
2c11ff67589ede9bb3777d94da7ca60b91145825
2c11ff67589ede9bb3777d94da7ca60b91145825
git diff --exit-code 412655fd 8136aa18 -- backend frontend tests deployment database
exit 0, no output

TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55436/stock_automation_loop1_test python3 -m pytest -q --tb=short --show-capture=no --randomly-seed=1 tests/acceptance/v1_core
61 passed
```

For the expanded run I used an isolated checkout of `8136aa18` and a dedicated loopback PostgreSQL 15 test cluster. The bootstrap reported the legacy migration errors documented in `scripts/create_test_db.sh`. The overlay contained only acceptance tests and the checker. The published lock 3 remains at `fbb1487`. Lock 4 at `55693fd` adds the Loop 1 boundary cases while preserving the previous tests.

```text
git restore --source=target-v1-core-locked-4 --staged --worktree -- tests/acceptance/ scripts/check_target.sh
git diff --exit-code 8136aa18 -- backend frontend database deployment
exit 0, no output
TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55436/stock_automation_loop1_test PYTEST_ADDOPTS='--junitxml=/private/tmp/loop1-verification.xml' scripts/check_target.sh 1
PASS  acceptance lock
PASS  database safety
FAIL  acceptance           59 failed, 86 passed
FAIL  full suite           59 failed, 4439 passed, 2 skipped, 11 warnings
PASS  guards               125 passed, 1 warning
PASS  migration round-trip 6 passed
```

The two failure lists matched by pytest ID. They contain the 53 lock-3 failures plus six exact touches. The other 25 additions passed. A first full run exposed a test setup problem when the admin size check received an already occupied fake account. The final fixture binds a fresh flat fake at the HTTP route. The size assertions are unchanged. In a separate disposable clone the checker rejected an edit to either `test_execution.py` or `test_loop1.py` before database access.
