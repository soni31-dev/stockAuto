# V1 core design review

**Verdict — BLOCK MERGE.** Reviewed `redesign/v1-core` through `412655fd` against `target-v1-core-locked-2` at `3a70d24b`. The first check found the acceptance tree identical. All 61 locked cases pass. The strongest counterexample needs no outage. A qualifying buy offset a manual short, and the emergency sell left the account flat. The user should still have been short seven shares.

A **BLOCKER** is reachable during normal trading or after one failure. All findings marked below meet that threshold. Prices and order sequences are observations from the repository's fake broker. No live order was placed. Source paths below are relative to `backend/` unless stated otherwise.

| Decision | Design verdict | Evidence |
|---|---|---|
| 1. Entry switches and continued protection | BLOCKER | A failed kill write reports success. Startup can serve traffic with zero protective schedulers. |
| 2. Outside orders and positions | BLOCKER | Entry, recovery and stale close paths can trade manual exposure. |
| 3. One settings-driven exit engine | BLOCKER | The normal decision is shared. Fill handling, settings and recovery can produce different stops. |
| 4. Strategy cleanup and saved weights | BLOCKER on one failed read | Retired rules are out of the scan. Failed weight loading silently changes which trades qualify. |
| 5. Replay parity | BLOCKER | The shared planner receives different candidates. The same candles and recent history produced zero paper trades and three backtest trades. |

## 2. Ownership comes first

**BLOCKER — Ordinary entries can liquidate someone else's trade.** `api/routes/paper_trading.py:1955–1982,2017–2046,2167–2183` checks open application rows and requires a carried-in snapshot. Neither establishes that this symbol is free at order time. `services/orders.py:2047–2072,2115` checks switches and unresolved orders. The capacity check applies to stops. A buy can still net against an outside short.

* In the locked `open_pair` setup, insert an untagged seven-share short just before LIVE placement. The scan bought 100, could not place a stop for 100 against the resulting 93, then emergency-sold 93. Final net was **0 instead of −7**. The breach occurred on the buy, before the stop failed.
* With ten untagged long shares and the app buy still pending at zero filled, `enter()` returned success, recorded ten OPEN and placed a ten-share sell stop. `core/live_executor.py:245–265,310–335,371–388` uses acceptance and aggregate holdings as evidence of execution. The partial-fill handling only runs if the full stop cannot fit. Here it fits because the manual shares exist.

**BLOCKER — (a) Yes, adoption breaks decision 2.** A saved intent proves an attempted order. It gives no ownership of an unrelated fill. In `services/order_recovery.py:587–608,646–658`, a missing tag plus same-side net quantity creates a synthetic fill, even with no broker order ID. Startup calls this before reporting outsiders (`core/crash_recovery.py:52–71,170–180`). The monitor repeats it (`services/loss_limit.py:103–118`).

Reproduce with `FakeBroker("lost_before")`, `enter(client)`, an untagged buy of seven via `broker._accept(dict(MARKET, qty=7))`, then `recover(client)`. The only executed buy was manual. Recovery attached stop O2 to a new seven-share position. `_execute_auto_squareoff()` cancelled O2 and sold all seven. Keep an unproven entry unresolved and alert. The existing `tests/test_order_safety.py:401–414` expects adoption when both books lag. Those observations cannot distinguish a lost reply from an unrelated holding.

**BLOCKER — (b) Yes, two workers can act on the same position.** The deployment starts two workers (`deployment/stock-automation.service:19`). The startup file lock selects one scheduler. The other worker can acquire a client through reconnect (`api/routes/accounts.py:297–330`) and serve a manual close. The scan advisory lock serializes scans only. `_position_lock` is process-local (`api/routes/paper_trading.py:599,1891–1919,2379,2426–2459`, `api/routes/orders.py:251–277,352–357`).

I modeled that interleaving with two independent PostgreSQL sessions in one process. Both loaded the same OPEN ten-share row. The manual close finished and left net zero. An untagged buy of seven followed. The second session passed its stale row to `_close_live_position` and sold seven. The unique indexes in migration 054, lines 43–49, protect **unfinished** closes. The first close was terminal. The stop lock covers stop operations. Neither revalidates the open position before the second close (`api/routes/paper_trading.py:1206–1229,1294–1300,1338–1370`). A fresh flat reading would have prevented another sell. I did not launch two server processes.

**What the design protects.** Startup and monitoring report outside exposure, and the dashboard lists outside quantities and working orders (`services/order_recovery.py:995–1048`, `api/routes/positions.py:211–270`). The watchdog separates stops by attachment, tag or recorded ID (`services/stop_watchdog.py:234–280`). `modify_stop` requires an accepted app stop. I found no reachable direct cancellation or modification of a wholly untagged, unrecorded manual order in these paths. `cancel` itself trusts its callers (`services/orders.py:2203–2221,2845–2886`). The confirmed violations concern the underlying shares. Capping a close by the smaller of recorded and broker quantities protects the locked 10 + 4 case only while those ten shares still belong to the app.

**Separate operational risk — standalone native-stop experiment.** The new `scripts/native_sl_probe.py` explicitly runs outside the app. Its supervised steps bypass the switches and journal. It checks for a clean symbol before entry, but a manual order can arrive later. A sole new sell stop is selected even when its parent differs from the entry, and cancel offers every new working order in that symbol for confirmation (lines 138–162, 186–205, 251–261). Position modification targets the symbol directly and exit checks aggregate quantity (209–235). Require a proven link to this run before allowing mutations. This was a source review only. I did not run the live script.

## 1. Switches and protective jobs

**Normal wiring holds.** Migration 064 provisions both switch rows. I found no kill or live-off branch disabling recovery, the scheduled scan, loss monitor, watchdog or 15:20 close. Both books are managed before entry selection (`main.py:81–125,132–155,185–192`, `api/routes/paper_trading.py:2379–2472,2666–2678`, `services/loss_limit.py:103–137,172–176`). The separate one-second loop is a placeholder (`core/trading_orchestrator.py:620–639`). Protection depends on the scheduled jobs.

**BLOCKER — Kill acknowledgement precedes durability.** Fail the database connection used by `save_switch` once. `trading_killall` returned success. A fresh switch manager reading the database then allowed entry. The write error alerts and returns normally, leaving only local state (`core/kill_switch.py:65–78,157–207`, `api/routes/system.py:124–141`, `api/routes/accounts.py:370–381`). A second worker can continue trading. Acknowledge only a committed switch change and treat missing or unreadable state as closed to entries.

**BLOCKER — Entry authorization can go stale.** Commit live-off in another session immediately before the ENTRY record is saved. No broker call has happened yet. The buy and stop still went out. `services/orders.py:2047–2056,2076–2115` awaits journal/database work between the check and submission. Paper likewise checks kill before several awaits and a separate insert (`api/routes/paper_trading.py:2019–2035,2113–2122`). Serialize switch acknowledgements with entry dispatch. A submission already at FYERS cannot be recalled by a switch.

**BLOCKER — One startup error disables all protection.** Fail the first database connection after acquiring the startup lock, restore it, then start a second lifespan while the first is serving. Both yielded with **zero orchestrators**. The owner catches the exception and retains the lock until shutdown. The other worker skips setup. Scheduler construction errors are also swallowed (`main.py:38–52,185–194,210–233`). Fail startup of the trading worker if it cannot own and start protection.

**(d) Requiring live-on for the test buy is correct.** It is a real entry. Keep both checks (`services/live_test_order.py:61–66,132–133`, `services/orders.py:1997–2015,2047–2052`). The UI omits the dashboard prerequisite (`frontend/src/components/system/LiveTestOrder.tsx:56–60`). Explain that turning it on also enables automatic entries for eligible accounts (`api/routes/paper_trading.py:2324–2338`).

**BLOCKER — The test sell bypasses the normal close.** Sell the test share manually while the test cancels its stop. The test then sold another share, leaving **−1**. It checks flatness only after submitting the sell (`services/live_test_order.py:205–224,242–271`). A CLOSE label can therefore create new exposure even with entries disabled. Route this through the same ownership and close checks.

## 3. Shared rule, different fill handling

The normal scans call `core/exit_decision.py:37–71` through `api/routes/paper_trading.py:1038–1048,2404–2409,2445–2459`. Stop, target, partial and trailing priority are shared. Live recalculates the trail from the candle at lines 1112–1125 and reconstructs breakeven at 1452–1457. The following differences affect actual decisions.

* **BLOCKER — Recovered partial.** Open 100 at ₹100, stop ₹98, partial enabled and trailing off. At ₹102 let the sell fill, lose its reply and expose the fill only during recovery. Both modes retained 50 shares. Paper moved to ₹100. The replacement live stop was **₹98**. Recovery books the quantity and restores the old stop, so the next scan considers the partial complete (`services/order_recovery.py:401–434,453–465,566–571`, `api/routes/paper_trading.py:1068–1073,1533–1540,2450`).
* **BLOCKER — Settings reread after execution.** With 3R and trailing off saved, fail just the post-fill LIVE profile read. The stored position had **2R and trailing on**. `core/live_executor.py:276–289,371–387` substitutes class defaults. Partial comes separately from the request, defaulting to false outside the scan. Freeze the entire validated profile in the entry intent.
* **BLOCKER — Reference price becomes fill price.** With a ₹100 request, ₹98 stop and confirmed ₹101 fill, the position recorded ₹100 and ₹2 risk. A ₹102 partial would trigger at just one-third of the actual ₹3 risk, with a losing “breakeven” stop. See `core/live_executor.py:60,245–265,371–385`. Use the confirmed fill price and quantity.
* **BLOCKER — Test buy interrupted after fill.** Interrupt before the first fill poll, then recover the tagged ₹100 buy. Recovery attempted a stop at **₹0** and the fake run persisted no position. The test saves zero prices and calculates real values only locally. Recovery replaces quantity alone (`services/live_test_order.py:93–99,132–148`, `services/order_recovery.py:597–601,647–658`). The observed zero is the submitted payload. Actual FYERS handling was not tested.

## 4. Strategy cleanup

The scan removes the directional veto, ORB signal, duplicate event source and smart time-stop. Real regime scoring and the HIGH calendar gate remain. Migration 065 archives retired settings while retaining historical range data. The locked API, UI and default checks pass. Saved weights feed the scan (`api/routes/paper_trading.py:1747–1761,2272–2275,2359–2375,2519–2524`).

**BLOCKER — A failed read silently changes the strategy.** `core/dimension_integration_engine.py:110–137` substitutes defaults on a failed query. Use the locked strategy fixture at 11:00, threshold 40, minimum net R/R 1, all weight on RSI, and indicator points EMA 25, RSI 0, MACD 20, support/VWAP 20. With saved weights there were zero entries. Fail that one SELECT on the same candles and **three entries** open with no scan errors. Skip entries on missing configuration and keep managing open positions.

## 5. Backtest and paper replay

**BLOCKER — Shared sizing, different admission.** Both paths use `plan_trade` and the same charge calculation (`api/routes/paper_trading.py:2043–2056`, `core/backtest_engine.py:285–296,375–391`). But the scan computes a rolling pattern blocklist and applies it before sizing (`api/routes/paper_trading.py:1707–1717,2307–2310,2519–2524`). Replay constructs rules with an empty blocklist and never updates it (`core/backtest_engine.py:234–254`, `api/routes/paper_trading.py:1591`).

I used the locked RELIANCE session and profile, seeded four closed losses on other symbols the previous day for each of Marubozu 15M and 1H, and set the blocklist clock to the simulated day. Paper rejected both patterns and made **zero trades**. The backtest with that history available made **three trades of 99, 98 and 97 shares**. The locked case starts with empty history. Replay also omits the sector adjustment and always uses the candle proxy where a scan can use depth (`api/routes/paper_trading.py:1608–1630,1769–1770`). The API picks the first usable active PAPER profile by account name (`api/routes/backtest.py:131–142,203–205`). State which account and history a comparison uses.

**(c) Only the forming bar uses its open for the price sample.** Completed candles retain OHLCV. At five seconds into each bar the forming candle and mark use its open. This avoids looking ahead and matches the locked fake's price feed (`core/backtest_engine.py:153–168,245–254,269–278`, `tests/market_sim.py:72–96,138–151`). A move from ₹100 through a ₹98 stop to ₹97 and back before the next observation is invisible to both scan samples. A resting broker stop can trigger and the live loss monitor can observe intermediate prices every 20 seconds. This is a fidelity limitation for live claims. The blocklist discrepancy independently breaks paper equality. Do not use future highs or lows to price the current decision.

## Simpler design and release checks

1. **One supervised trading worker owns execution.** HTTP workers submit durable commands. Serialize changes for each account and symbol, including test orders, manual actions, recovery and scheduled exits. Process switch changes in the same order as entry dispatch. Re-read the current position and validate its version before acting. Keep the broker journal and unique active-order constraint for crash recovery.
2. **Require proof of ownership at the broker boundary.** Block new entries on conflicting outside exposure or working orders. Link fills to the app's order ID or tag and subtract confirmed exits. An aggregate net quantity can cap an exit but cannot prove ownership. When attribution is ambiguous, leave outside orders alone, show the discrepancy and alert. The seven-share, pending-buy and stale-session cases must send no order against those shares.
3. **One decision and fill transition.** Persist the profile, confirmed fill, reason, quantity and requested next stop. Apply that transition on immediate, delayed and simulated fills. The test order can use the same entry and close path. Require identical remaining protection after a lost partial reply.
4. **One scan with explicit inputs.** Supply time, market observations, account settings and as-of trade history to the same scan. Rebuild rolling gates from replay history. Compare the same input snapshots and disclose unavailable depth or intrabar data. Repeat the parity test with losing history.

## Verification

The full run and temporary probes used `130e3bee`. During review the branch advanced to `412655fd`, changing only `CLAUDE.md` and adding the standalone experiment. I repeated the lock check and ran acceptance and guards together on the new tip. Outside the locked tree, `tests/conftest.py` resets additional state and stubs switches for the in-memory order store. Database-marked cases use the real store. `tests/market_sim.py` adds switch setup and reset.

```text
git diff --exit-code target-v1-core-locked-2 130e3bee -- tests/acceptance/
exit 0, no output
git rev-parse target-v1-core-locked-2:tests/acceptance 130e3bee:tests/acceptance
2c11ff67589ede9bb3777d94da7ca60b91145825
2c11ff67589ede9bb3777d94da7ca60b91145825

TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55436/stock_automation_v1_review_test scripts/check_target.sh 1
PASS  acceptance lock
PASS  database safety
PASS  acceptance           61 passed
PASS  full suite           4414 passed, 2 skipped, 11 warnings
PASS  guards               125 passed, 1 warning
PASS  migration round-trip 6 passed

TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55436/stock_automation_v1_probe_test python3 -m pytest -c pytest.ini -p tests.conftest -qs /private/tmp/test_v1probes.py --randomly-seed=1
14 failed in 27.71s

git diff --exit-code target-v1-core-locked-2 HEAD -- tests/acceptance/
git diff --exit-code 130e3bee HEAD -- backend frontend tests scripts/check_target.sh
both exit 0 at 412655fd
TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55436/stock_automation_v1_review_test python3 -m pytest -q --tb=short --show-capture=no --randomly-seed=1 tests/acceptance/v1_core tests/test_*guard*.py tests/test_audit_invariants.py tests/test_sdk_sealed.py tests/test_runtime_seal_probes.py
186 passed, 1 warning
```

The last run used temporary review probes outside the checkout, each asserting the desired safety or parity outcome described above. All 14 reached assertion failures. They are separate from the locked suite. Both databases used a disposable loopback PostgreSQL 15 cluster. The repository bootstrap reported legacy migration errors as documented in `scripts/create_test_db.sh`. The cluster was stopped after verification.
