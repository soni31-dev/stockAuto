# REVIEW_18 — Live stop safety

Reviewed `codex/review-18` and `fix/live-test-findings` at `ce22d8ebc8be18266d618bb34636a856b7833361`. All quantities below are shares. Tests used a fake broker and disposable PostgreSQL 15 on loopback. No live calls.

## Verdict — BLOCKED

Ordinary fills and individual failures can still leave executable stops larger than the position, loosen a trigger, remove valid protection or reverse a position. The verdict uses only the blockers below. The configuration test results and the choice of entry timeout do not determine it.

## Blockers and reproductions

### 1. The lock ends before an unseen order is accounted for

`backend/services/orders.py:648, 1984–1994, 2072–2106, 2133–2166, 2657–2710`

- **Delayed visibility.** Start with 10 long and no active stop. In the two-placement test in `tests/test_stop_room.py`, hide each new stop for eight reads and use the default six visibility polls. Run two concurrent `send_stop(10)` calls. Six polls time out, the next trade lookup also reads the order book, and the next room check still sees no stop. Both sends succeed. The fake broker has **20 working against 10**. With seven hidden reads the second send was refused. An alert after timeout leaves the next sender free to proceed.
- **Crash or lost DB connection.** Use two already reconciled workers sharing account, symbol, journal and DB. Pause A inside the broker call after it records SENDING. B times out acquiring the same advisory lock. Exit A abruptly, or terminate just A's advisory session on the scratch database while A stays paused. B now sends 10 while A's 10 is unresolved. If A's request executes, the total is 20. The probe observed B's acceptance in both cases and simulated A's outbound call, without assuming an acknowledgement. The healthy DB gate excludes SENDING and ordinary ACCEPTED. Process-local locking cannot cover the other worker.

Reserve unconfirmed quantity durably before dispatch. Count it until a matching broker row takes over or terminal evidence releases it. Include in-flight orders after lock loss and refuse new sends when cross-worker ownership cannot be established.

### 2. Room can change between individually accurate reads

`backend/services/orders.py:2315–2325, 2368–2387, 2722–2733`

Hold 10 with a manual sell stop for 4. Fill it immediately after the held read and before `working_stops_in`. The second read correctly finds no working stop. A new 10 is accepted against **6 held**. The lock cannot serialize broker fills. Separately, with an existing 10, return only `{"s":"ok"}` on the working-stop read. A missing order list counts as empty and a second 10 succeeds.

Validate payload completeness, count existing orders before computing the available balance, and reconcile fills and outstanding reservations across the reads. Refuse ambiguous transitions and reconcile immediately after submission.

### 3. Concurrent changes can loosen the trigger

`backend/services/orders.py:2871–2939`

Start with a long stop at 98. Pause both calls after validation, then let 99 acquire the lock before 98.50. Both changes succeed and FYERS ends at **98.50**. Intent, shown trigger and attempted floor were read before locking. The successful change is recorded after unlocking and there is no visibility wait for the new trigger.

Re-read and validate inside the lock, record the result there and preserve the tightest attempted price through any visibility gap.

### 4. Stale books, missing snapshots and restart can enlarge the permitted quantity

`backend/services/orders.py:2452–2509, 2568–2594, 2628–2633, 2722–2733`

| Reproduction | Observed result |
|---|---|
| Buy 10, sell 4. Positions already show 6, trade book still shows only the buy. | Stop 10 accepted. The smaller figure only applies after two sweep disagreements. |
| Carry 10, sell 4. Positions still show 10, trade book shows −4. Start a late snapshot. | First attempt waits but room allows 10. Two identical reads with no required interval save **14** as carry. Even after positions settle at 6, room initially allows 10. |
| Start flat, buy 10 before first snapshot. Positions show 10 and delayed trade book returns an empty list. | Saved immediately as carry 10. When the buy appears, held becomes 20. Two disagreement cycles clamp to 10. Clearing only `_disagree` on restart restores 20. |
| Positions unavailable at snapshot time. Carry 10 and sell 4 today. | Snapshot fails. With no row the day net −4 is treated as a short. A buy stop for 4 is permitted against an actual long 6. |
| Read a correct net 6 after selling 4, leave positions stale at 10, then lose the trade book. | The cached cap refuses 10. Clear only `_last_good` and a 10-share stop succeeds. A separate worker also starts without this cap. |

**Restart can increase exposure.** Loss of `_late_pending` alone restarts confirmation, extending the unsafe no-snapshot fallback. A restart with a sound persisted baseline and current fills reconstructs correctly. The last-good example combines an outage and restart, while the stale-fill and late-snapshot reproductions require only normal broker lag.

Separate alert debounce from placement safety. Require positive evidence for increases, retain a durable conservative cap across workers and reconcile ambiguous late baselines against independent opening or fill evidence. Consecutive reads of one stale view do not prove carry.

### 5. A valid database snapshot can be discarded

`backend/services/orders.py:1451–1458, 1598–1611, 2511–2551, 2595–2619`

Save a flat opening snapshot, buy 10, then point the journal at a fresh missing path while retaining the DB. `carried_in` changes from `{}` to `None`. A newer BEGIN without today's archive similarly discards the valid row and allows a late estimate to overwrite it. The missing-file case differs from a read error, where the DB wins. Normal rotation with today's archive passed. The existing test at `tests/test_carried_in.py:234` expects rejection of an older row, but journal creation time establishes no invalidity for the same account and IST date.

A single journal loss can send existing protection into the unsafe fallback above. Use the account/day row independently of journal age, reconcile conflicts explicitly and preserve the original baseline. The test reset now clears the table directly.

### 6. Books-down reconciliation can keep the wrong stop or cancel the right one

`backend/services/stop_watchdog.py:314–375`, `backend/api/routes/paper_trading.py:1389–1398`

Keep the order book readable while positions and trades are unavailable in one broker data outage. Record an exit of 4 from 10 as production does, with quantity 6 and partial_exit_qty 4.

- Attached 10 plus unattached 6 leaves **10**, cancelling the match. Replace 6 with 7 and the no-match case still keeps 10.
- Detach both 10 and 6. The lookup subtracts 4 again and seeks 2. It cancels both. The existing test at `tests/test_stop_room.py:184–192` leaves quantity at 10.
- With 10 recorded, attached 10, extra 6 and manual 4, two cycles leave **14**. Manual quantity is ignored by this branch.

Use current quantity once. Account for manual orders before retaining a unique safe match, regardless of attachment. If no safe match exists cancel all app stops, confirm outcomes and alert about missing protection. Preserve manual orders.

### 7. A fully exited carry can retain a live stop indefinitely

`backend/services/stop_watchdog.py:270–271, 307–311, 392–399, 506–508`

Carry 10, sell all 10 today outside the app. Positions and computed held both show zero. A working app sell 10 survives three sweeps. Flat proof requires today's net alone to equal zero, but −10 is correct for the rest of the day. Use carry plus day net for flat proof in both the sweep and locked recheck.

### 8. A failed manual-stop lookup can leave a stop after a close

`backend/services/order_recovery.py:699–712`, `backend/api/routes/paper_trading.py:1247–1289`

Resize to manual 4 plus app 6 against 10. Fail only the order-book read inside `manual_stops`, then restore it. The close treats None as an empty list, cancels 6 and sells 10. The manual sell 4 remains live against zero. Require a successful empty lookup before proceeding.

### 9. Emergency exit can reverse an entry

`backend/core/live_executor.py:133–159, 304–339`, `backend/services/orders.py:2737–2747`

Buy 10, sell 4 manually before protection, keep positions at 10 while trades show 6. Stop 10 is correctly refused. Emergency sizing uses positions alone, sells 10 and produces **−4**. Separately, an unreadable order book with a manual 4 made the entry path treat both outstanding entry and other stops as absent. It closed to zero leaving 4 executable.

Require a terminal entry, positive evidence that no conflicting stop or pending exit exists and a verified residual before flattening. Otherwise hold, alert and reconcile immediately.

## Entry lag and passing controls

Six reads with five half-second pauses give 2.5 seconds plus I/O before the final stop check. With the buy absent throughout and a confirmed fill, positions 10 and no other stops, the probe returned SL_REJECTED and flattened to zero. **Exiting a confirmed unprotected residual is appropriate.** A configurable deadline is optional. Keep the current short bound pending measured delay distributions and an explicit maximum unprotected interval. A 10-second default extends that interval without addressing the unsafe sizing above.

The normal partial-manual path passes. Under both locks the sweep requires CANCELLED with no fills and subtracts all other same-side working remainders before sending the difference (`stop_watchdog.py:444–454, 523–572`). Held 10 with manual 4 gets app 6. Unconfirmed cancellation or a fill during cancellation prevents a blind replacement. Current fills with stale-high positions, carry plus partial exit, same-day re-entry, two-cycle alerts, local fallback serialization and same-task re-entry pass the supplied tests.

## Known issues outside the verdict

- A restart during a trade-book outage while the positions feed still lags loses the previously learned cap. Where restart and outage are independent rare events this combination is a known issue. The single-feed and ordinary timing paths in finding 4 independently block release.
- A child task inherits the re-entry context. No current child-task launch was identified inside the reviewed critical sections. Check actual task ownership before adding parallel work there.
- With both the durable DB and journal unavailable, the process lock alone gives no cross-process guarantee. Ordinary unprepared sends require a DB record. Prepared requests have a journal fallback. Loss of both stores is distinct from the single advisory-session failure in finding 1.

## Regression evidence

Scratch root was `/private/tmp/review18.EbGoJk/src`. The scratch suite included the updated fixture. Amit supplied the dummy test configuration. I excluded environment files when preparing the copy, so it lacked the committed template. Both template checks failed in every seed. This is a scratch setup limitation. Neither check establishes an application defect. The two skips were the local environment file permission check and the unset encryption fixture.

| Run | Trimmed outcome |
|---|---|
| Full suite, seeds 1–8 and 10 | Each had 4,479 passed, 2 failed, 2 skipped, 11 warnings |
| Full suite, seed 9 | 4,478 passed, 3 failed, 2 skipped, 11 warnings. Additional failure in `TestNeverArrivedProblems.test_the_wait` |
| Migration module | 6 passed on each seed. Latest SQL was 062. A separate copy of the module seeded a nonempty late snapshot before downgrade and verified the same fingerprints after 049 → 062 → 049 → 062. All 6 passed |
| Scratch probes | 23 passed, including the reset assertion and reproductions above. These assertions check observed behavior, including unsafe outcomes |
| Frontend | 2,179 modules transformed, built in 1.55 s. Playwright 72 passed in 2.5 min |

The two recurring failures were `test_env_template_exists` and `test_env_template_has_required_vars`. Seed 9's wait module passed all 69 tests on immediate rerun. Its setup backdates creation exactly 240 seconds while retaining the real dispatch offset (`tests/test_review8_never_arrived.py:490–515`, `orders.py:714–715,844`). The display rounds remaining minutes up (`order_recovery.py:805–808`). A scratch timing control added 100 ms before attempted dispatch and reproduced a two-minute display versus one without the delay. Both assertions passed. This demonstrates a timing-sensitive assertion at the minute boundary. The full seed 9 rerun again had 4,478 passed, 3 failed and 2 skipped. Its traceback confirmed the two-minute result at line 515. Set the fixture's effective send age away from the boundary for a stable one-minute expectation.

Commands from the scratch root follow. The probe modules exist only in the scratch copy. The seed loop recorded individual pytest reports even after failures.

```sh
export PY=/private/tmp/stockauto-review17-venv/bin/python
export TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55438/backend18_test
for seed in {1..10}; do "$PY" -m pytest -q --tb=no --randomly-seed=$seed > ../seed$seed.log 2>&1 || tail -8 ../seed$seed.log; tail -1 ../seed$seed.log; done
"$PY" -m pytest -q tests/test_review8_never_arrived.py --randomly-seed=9 > ../wait9.log 2>&1
"$PY" -m pytest -q --tb=short --randomly-seed=9 > ../rerun9.log 2>&1
export TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55438/probes18_test
"$PY" -m pytest -q tests/populated18.py > ../pop2.log 2>&1
"$PY" -m pytest -q tests/probe18.py --randomly-seed=18 > ../probe5.log 2>&1
"$PY" -m pytest -q tests/timing18.py --randomly-seed=9 | tail -10
export TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55438/smoke18_test
cd frontend && npm run build > ../../build.log 2>&1 && E2E_PYTHON=$PY npm run test:smoke > ../../smoke.log 2>&1
```
