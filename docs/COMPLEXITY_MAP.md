# FYERS order and stop complexity map

Snapshot `952d15c0` · Production Python paths · Static analysis only

**The app submits the entry and its protection separately.** The entry is a market INTRADAY order with `stopPrice: 0`. After acceptance the app tries to send an opposite-side type 3 DAY order with its own quantity, trigger, tag and ID. FYERS already holds that second order. The complexity comes from keeping two independently executable orders, later exits and manual trades consistent. For example, a sell stop for 10 that outlives a sale of 4 can turn a long 6 into a short 4.

- **26 call sites** in six backend files reach **three FYERS write operations**. A scan, recovery pass or administrative request can reach several.
- The watchdog and the selected stop, hold and quantity functions in the order service contain **81 functions and 1,494 lines**. The wider inventory includes mixed-purpose code and totals **147 definitions and 3,426 lines**.
- **21 historical blockers** fall into recurring problems of ownership, quantity, timing and durable state. The last review alone has nine. A native entry field would remove the second placement only if FYERS guarantees the protection. Removing ongoing management requires stronger guarantees.

## 1. How orders reach FYERS

Read a path from the entry table through the named branches below to the service. Numbers following functions identify definitions or the specific call sites. File keys are relative to `backend/`.

| Key | File | Role |
|---|---|---|
| O | [services/orders.py](../backend/services/orders.py) | Sole write gate |
| A | [api/routes/orders.py](../backend/api/routes/orders.py) | Manual operations and test endpoint |
| P | [api/routes/paper_trading.py](../backend/api/routes/paper_trading.py) | Scan, live placement, trail and managed close |
| E | [core/live_executor.py](../backend/core/live_executor.py) | Entry and initial protection |
| R | [services/order_recovery.py](../backend/services/order_recovery.py) | Recovery, settlement and orphan exits |
| W | [services/stop_watchdog.py](../backend/services/stop_watchdog.py) | Coverage checks and intervention |
| T | [services/live_test_order.py](../backend/services/live_test_order.py) | Real one-share test |
| L | [services/loss_limit.py](../backend/services/loss_limit.py) | Account and symbol risk monitor |
| S | [core/trading_orchestrator.py](../backend/core/trading_orchestrator.py) | Scheduler |

### The common last steps

`O._admit` at 2948 grants order access to three functions. The client is [FyersAuthManager](../backend/services/fyers_client.py). Its SDK access goes through `_order_sdk` at 139. Count the calls from outside O once, excluding the two forwarding calls inside O.

| Operation | External sites | Service → client → SDK |
|---|---:|---|
| Entry or close | 6 | `send` 2010 → 2106 → `place_order` 387 → SDK 410 |
| Separate stop | 6 | `send_stop` 2142 → 2153 → `send(STOP_LOSS, check_room=True)` → same placement |
| Tighten trigger | 2 | `modify_stop` 2856 → 2923 → `modify_order` 428 → SDK 445 |
| Cancel directly | 3 | `cancel` 2194 → 2207 → `cancel_order` 465 → SDK 489 |
| Cancel with terminal check | 9 | `cancel_and_confirm` 2824 → 2839 → `cancel` unless already ended |

`prepare` (O1262) persists intent. `send` checks account reconciliation, entry restrictions, symbol holds and uncertainty, optionally checks capacity, records the attempt and journals before dispatch. It looks up ambiguous responses by tag. `cancel` journals separately. A successful cancellation request alone does not establish that an order ended. `cancel_and_confirm` reads the order and, when quantity is supplied, can also use trade evidence. Modify has its own validation and journal path.

### Entry points

All HTTP paths below are POST under `/api/v1` ([main.py](../backend/main.py) 285–303). The scheduler registers jobs at S195–255. The callback assignments at main 149–167 and the live alias at L130 are essential to following the graph.

| Trigger | Path to the branches below |
|---|---|
| Five-minute live scan | S249 → `_on_trading_days.run` 187 → `run_live_scan` 592 → configured scan callback → **Scan** |
| Paper Trading page `runScan` 167 or `/paper-trading/run-scan` | P513 `run_paper_trading_scan` → background task 529 → **Scan**. The same scan can manage live accounts. |
| Scheduled square-off | S238 → `auto_square_off` 583 → P2869 `_execute_auto_squareoff` → P2881 **Batch close** |
| Market-hours monitor every 20 seconds | S205 → `run_loss_monitor` 535 → L96 `check_loss_limits` → **Recovery** at L106, then **Risk and watchdog** at L118. S548–550 also invokes the square-off callback after the retry threshold. |
| Process startup | main `lifespan` 91 → [crash_recovery.py](../backend/core/crash_recovery.py) `run_startup_recovery` 31 → `reconcile_account` 56 → **Recovery** at 69. Separately 93 → `_reconcile` 146 → **Orphan** at 180 for broker-only exposure. |
| `/accounts/{account_id}/trading/kill` | [accounts.py](../backend/api/routes/accounts.py) `kill_account_trading` 359 → **Batch close** at 380, then R1068 `sweep_account` → **Orphan** at 1082 |
| `/orders/positions/{position_id}/close` or `/stop` | `ManualOrderDialog.send` 37 → A368 `manual_close` or A378 `manual_stop` → **Manual** |
| `/orders/live-test` | `LiveTestOrder` → A394 `live_test_order` → T61 `run` → T103 **Test cycle** |

**Scan.** P1508 `_exclusive_scan.wrapper` → P1788 `_execute_paper_scan`. It has three live branches.

- Entry at 2706 → `_place_trade` 1602 → 1664 `_place_live` 1714 → 1766 E209 `execute_live_trade` → **O.send(ENTRY)** E243 → on success E260 **Protect**.
- Stop hit at 2204, target at 2R at 2217, or configured half exit at 1R at 2233 → **Managed close**. R here means initial risk. Only the half exit supplies `part`.
- Trail after 1R at 2254 → P1028 `_trail_live_stop` → **O.modify_stop** P1043.

**Protect.** E273 `protect_entry` can reuse an existing stop or record a position without placing one. Otherwise it waits for evidence of the holding and calls **O.send_stop** E306. If capacity is refused while the entry is still working, E312 → `_cancel_the_rest` 162 → **O.cancel_and_confirm** E172 on the entry → **O.send_stop** E205 for confirmed fills only. An unknown stop response or a capacity refusal with other same-side stops takes a different branch from outright failure. The failure path E338 → `_emergency_exit` 117 → **O.send(CLOSE)** E137 uses the positions row.

**Batch close.** P639 `close_live_positions` selects the applicable positions and each account's client → P671 **Managed close**.

**Managed close.** P1058 `_close_live_position` → P1082 `_close_live` 1088. Depending on broker evidence it may finish locally or refuse before any placement.

1. P1127 → P996 `settle_position_exits` → R575 same name → R583 `settle_exit` → **O.cancel** R545 if a second working exit conflicts.
2. P1151 nested `clear_standing_exit` → **O.cancel_and_confirm** P1163. The stored `sl_order_id` can denote an outstanding close as well as a stop. Account for fills during cancellation and re-read net. A previously standing close is cleared before preparing another.
3. With a residual position, P1288 → **O.send(CLOSE)** for the minimum of requested, recorded and absolute broker quantity. An unknown close blocks immediate replacement.
4. Partial path P1326 → `_finish_partial_exit` 1345 → **O.cancel_and_confirm** P1355 if still working. Confirmed partial fills change the recorded quantity and move the planned stop to rounded entry.
5. P1215 (net became unreadable), 1276 (partial already booked), 1309 (rejection), 1339 (terminal underfill) or 1376 (partial settlement) → **Replace**.

**Replace.** P1462 `_replace_protective_sl` constructs P1449 `_restored_sl` via E93 `_build_sl_order`, caps quantity if supplied and smaller, then calls **O.send_stop** P1476. The independent **Restore after rejection** path R468 `restore_stop_after_rejection` builds its own payload → **O.send_stop** R500.

**Manual.** A251 `_manual` rechecks the confirmation and quantity. Both actions can first call **O.cancel_and_confirm** A305 for a quarantined order with a known ID. A355 → **Managed close** or A359 → **Replace**. Only the stop action can use the never-arrived exception.

**Risk and watchdog.** L128 `_check` binds `close` to P639 for live mode. An existing halt, prolonged feed loss or daily loss breach → L150 **Batch close**. Prolonged single-symbol quote loss → L156 `_drop_symbol` 208 → L214 **Batch close**. L162 → W119 `check_stops` with interventions enabled only for open, non-halted accounts.

- Price through a stop-limit → W194 **Batch close** for that symbol.
- Wrong side via `_check_expectation` → W173 **Cancel excess**. Account sweep W174 → `_sweep_stops` 214 → `_excess` decision → W303 **Cancel excess**. Unknown holdings instead → W268 `_held_unconfirmed` → W373 **Cancel excess**.
- **Cancel excess** uses W444 `_cancel_oversized` → W452 `_cancel_oversized_locked` → **O.cancel_and_confirm** W519. Only the qualifying attached quantity repair after confirmed cancellation can continue via W571 `_place_again` 599 → **O.send_stop** W608. Wrong-side and unattached cancellations do not automatically replace the order.

**Recovery.** R105 `resolve_orders` replays the journal, examines unfinished exits before entries, then watches quarantined and lost orders.

| Branch | Possible writes |
|---|---|
| R126 → `_resolve_entry` 587 | R654 → **Protect** with prior child evidence deciding whether to place |
| R128 → `_resolve_exit` 401 | R410 → `settle_exit` → **O.cancel** R545. With no position and explicit flat evidence, R416 → `_cancel_leftover_stop` → **O.cancel** R449. With a position, R425 → **Managed close** for flat reconciliation or R433 → `_restore_stop` → R465 **Replace** if missing and eligible. |
| R135 → `_watch_quarantined` 151 | Late fill with flat net → R187 **Managed close**. A working exit can be linked for a later close. |
| R142 → `_watch_lost` 835 | Returning order → **O.cancel_and_confirm** R863 on the replacement, potentially R879 on the returning order if the replacement filled. Flat reconciliation → R889 **Managed close**. |

**Orphan.** R987 `close_orphan` checks for blocks and outside working orders → R1025 `_close_orphan` → **O.cancel_and_confirm** R1039 for each working app order → recheck residual → **O.send(CLOSE)** R1054. A definite failure with a remembered stop trigger → R1062 **Restore after rejection**.

**Test cycle.** T130 `_cycle` → **O.send(ENTRY)** T132 → **O.cancel** T141 if the buy fails to fill, otherwise **O.send_stop** T150 → **O.modify_stop** T180 → **O.cancel_and_confirm** T207 → **O.send(CLOSE)** T222 only if still needed. Rejected sell at T236 or T242 → nested `stop_back` T225 → T227 **Restore after rejection**. Failed test handoff at T113 uses `place_stop=False`.

**Boundaries.** A95 `resolve` → R897 `resolve_by_user` can record a position through R927 `protect_entry(..., place_stop=False)`. It does not submit protection there. Previews, A184 hold release, W658 hold sweep and R40 reconciliation change or inspect state without sending orders. Global kill routes in `api/routes/system.py` 117–134 call `KillSwitchManager.stop_all` (core/kill_switch.py 66), which leaves positions open. The account route above does close. The older S402 `_execute_trade` callback has no production order binding in main.

## 2. Stop management by size and decision

### What was counted

The first two rows measure the watchdog and supporting stop, hold, book and snapshot logic. The other rows measure whole functions that share stop work with execution, position accounting, recovery or operator actions. These spans are a maintenance inventory, **not a deletion estimate**. The appendix lists every counted function.

| Scope | Functions and methods | Nested definitions | Physical lines | Python `if` statements |
|---|---:|---:|---:|---:|
| W · entire watchdog | 23 | 0 | 625 | 60 |
| O · stop operations, hold persistence, quantity and evidence | 58 | 0 | 869 | 91 |
| E · protection and entry coordination | 9 | 0 | 284 | 13 |
| P · live close, settlement, trail and replacement | 13 | 3 | 475 | 50 |
| R · exposure reporting, recovery, manual ownership and orphans | 24 | 2 | 725 | 111 |
| A · manual and hold workflows | 9 | 0 | 228 | 29 |
| T · one-share exercise and verification | 4 | 2 | 220 | 29 |
| **Total** | **140** | **7** | **3,426** | **383** |

Count from `def` or `async def` through the last statement inclusive, including comments, docstrings and internal blanks. Decorators and gaps between functions are excluded. Nested definitions count separately but their lines and branches count once. `ast.If` includes `elif`, excludes conditional expressions and is a mechanical cross-check. Shared transport, generic intent and journal machinery, generic cancellation, scan orchestration, strategy calculations, schema, UI and tests are outside these spans.

### Call depth

Depth counts synchronous or awaited **call edges** from the named starting function to the admitted O function, excluding the client, SDK, decorators, scheduler dispatch and helpers that return before the next edge. This measures executable branches, not a sum of successive calls. For example, a cancel must return before a resize can place a new stop.

| Path | Edges |
|---|---:|
| P `_execute_paper_scan → _trail_live_stop → modify_stop` | 2 |
| P `_execute_paper_scan → _place_trade → _place_live → execute_live_trade → protect_entry → send_stop → send` | 6 |
| Same, via `_cancel_the_rest` before `send_stop` | 7 |
| P `_execute_paper_scan → _close_live_position → _close_live → _finish_partial_exit → _replace_protective_sl → send_stop → send` | 6 |
| W `check_stops → _cancel_oversized → _cancel_oversized_locked → cancel_and_confirm → cancel` | 4 |
| W `check_stops → _sweep_stops → _held_unconfirmed → _cancel_oversized → _cancel_oversized_locked → cancel_and_confirm → cancel` | 6 |
| W `check_stops → _sweep_stops → _cancel_oversized → _cancel_oversized_locked → _place_again → send_stop → send` | 6 |
| S `run_loss_monitor → check_loss_limits → _check → check_stops` plus the preceding resize chain | 9 |
| S `run_loss_monitor → check_loss_limits → _check → check_stops → close_live_positions → _close_live_position → _close_live → settle_position_exits` (P) `→ settle_position_exits` (R) `→ settle_exit → cancel` | 10 |

### Rule inventory

**15 rules and 30 special cases** under the following counting convention. A rule is one distinct safety or lifecycle decision. A special case is a named condition that changes its normal action. Each numbered case appears once. The 383 branch statements also cover implementation details and error handling. Section 3 shows where the intended rules have failed.

| # | Normal decision and owner | Special cases |
|---|---|---|
| 1 | Protect the filled entry with an opposite-side, tick-rounded stop (E93, 273). | 1. Recovery reuses a working child or suppresses placement if its status cannot be established (R647–656). 2. Still filling with insufficient room cancels the remainder and uses actual fills (E162). |
| 2 | Contain failed entry protection (E306–341). | 3. An unknown response to a new stop leaves recovery to reconcile. 4. No room with another exit-side stop alerts instead of the emergency close. |
| 3 | Estimate signed holdings from carried quantity plus net fills (O2441–2632). | 5. No snapshot uses positions then day trades. 6. Trade outage with a baseline uses positions capped by process-local last good evidence if available. |
| 4 | Cross-check the opening baseline and positions (O2483, 2558). | 7. Late nonempty trades require a repeated carry calculation. 8. Two disagreements enable the smaller estimate. |
| 5 | Serialize and limit stop exposure (O2142, 2657–2746). Remaining same-side stops plus proposed quantity must fit opposite signed holdings. | 9. Busy lock refuses placement. 10. Accepted but invisible after six reads alerts and releases the lock without reserving the quantity. |
| 6 | Validate a working stop against expected side, trigger and protective limit (W710–767, O2749). | 11. Wrong side queues immediate cancellation. 12. Same-side price or limit mismatch requires a repeated finding, allowing tick tolerance. |
| 7 | Check quantity left after fills and allocate capacity to manual, attached, then other app stops (W379–441). | 13. Repeated short coverage alerts without resizing. 14. Excess manual orders are reported and left untouched. |
| 8 | Classify strays before cancelling (W267–375). | 15. Apparent flatness without both zero readings leaves the order and alerts. 16. Unconfirmed holdings use attachment or a unique recorded-quantity match among duplicates. |
| 9 | Recheck under locks, hold before cancelling and replace only confirmed eligible residuals (W444–609). | 17. Unconfirmed cancellation keeps the block and marks uncertainty. 18. A fill during cancellation sets `REVERSED` and stops intervention. |
| 10 | Restrict placements while held and verify automatic release (O1029–1193, 1957, W612–698). | 19. `NO_STOP` permits a positive bounded stop only. 20. Stale or reversed holds require an explicit flat position and zero working orders for automatic release. |
| 11 | Tighten only an accepted app stop, comparing original, confirmed, attempted and shown prices (O2856, P1028). | 21. Unknown previous trigger needs broker evidence before continuing. 22. Already excessive coverage blocks even a zero-quantity change. |
| 12 | Verify continued protection at the current quote (W119–195, O2777). | 23. A price beyond a working stop-limit invokes symbol close, capped at three attempts. 24. Missing price or an existing hold suppresses that close. |
| 13 | Clear a standing exit and protect the residual (P1088–1378). | 25. A stop that filled during cancellation can settle the position without another sale. 26. An unknown close suppresses replacement. 27. A confirmed partial exit resets the trigger to rounded entry for remaining shares. |
| 14 | Require confirmed quantity and no conflicting exit for manual action (A136, 251). | 28. A held `NO_STOP` repair can use broker sizing despite a DB mismatch. 29. A quarantined order absent without an ID permits only the special stop workflow with elapsed DB time, clock agreement, full holding, no working orders and typed confirmation (R772). |
| 15 | Keep the release durable through restart (O1047, 1125–1178, W658). | 30. A pending release without final confirmation remains blocked until reconciliation verifies the DB deletion and completes the journal. |

The implementation also has local timing and retry parameters. W86–87 independently caps oversized cancellations at three attempts. W297–302 defers some attached excess decisions until the same quantity and holding recur. These are implementation details of rules 8–9. The rule count groups related predicates and does not count every timeout, alert or error return separately.

## 3. Blockers by design choice

Each row corresponds to one reported blocker, in source order. Review links point to the original findings. Code keys identify the corresponding responsibility at this snapshot, since earlier line numbers moved. These are **historical reports**, including findings addressed in later revisions. REVIEW_18 tested `ce22d8e` with fake FYERS and disposable PostgreSQL. There is no backend diff from that revision to this snapshot. The reports' known issues and passing controls are excluded.

| Review and item | Design choice and code owner | Failure reported |
|---|---|---|
| [13.1](../tests/REVIEW_13_live.md#L13) | W728 and O2749 used the observed stop as its own expected value. | A wrong side or trigger passed validation. |
| [13.2](../tests/REVIEW_13_live.md#L14) | O993 and W612 tied hold lifetime to the trading date. | Overnight exposure survived the block. |
| [13.3](../tests/REVIEW_13_live.md#L15) | O1029, 1957 relied on the DB and process memory for holds. | A fresh worker with the DB down could send a prepared stop or close. |
| [14.1](../tests/REVIEW_14_live.md#L11) | A184 and O1125 treated a journal release as final before DB deletion. | Failed deletion followed by restart could lose the hold. |
| [14.2](../tests/REVIEW_14_live.md#L12) | W119 made wrong-side action depend on a positions row. | An omitted row prevented cancellation and the hold. |
| [15.1](../tests/REVIEW_15_live.md#L11) | O1047, 1125, 1957 let DB absence override pending journal state. | A failed final confirmation let new orders through. |
| [15.2](../tests/REVIEW_15_live.md#L12) | W214 delayed orphan classification for another sweep. | A tagged stray could execute during the grace period. |
| [16.1](../tests/REVIEW_16_live.md#L11) | W379 classified each stop by side independently. | Multiple individually plausible stops could together reverse a position. |
| [17.1](../tests/REVIEW_17_live.md#L11) | O2142, 2717 checked free quantity without reserving it. | Two senders consumed the same capacity. |
| [17.2](../tests/REVIEW_17_live.md#L12) | O2441 and W214 equated daily fills with holdings. | Valid carry protection was cancelled and replacement refused. |
| [17.3](../tests/REVIEW_17_live.md#L13) | W564 sized a replacement for the full position despite manual coverage. | Capacity check rejected it, leaving the remainder exposed. |
| [17.4](../tests/REVIEW_17_live.md#L14) | W214 depended on trade-book availability for quantity checks. | Excess orders survived an outage. |
| [18.1](../tests/REVIEW_18_live.md#L11) | O2142, 2657 lock lifetime and visibility polling substitute for a durable reservation. | Invisible, unresolved or in-flight stops can be duplicated after unlock, crash or session loss. |
| [18.2](../tests/REVIEW_18_live.md#L20) | O2315, 2717 read holdings and stops separately and accept a missing list as empty. | A manual fill between reads permits 10 against 6. An incomplete response hides existing coverage. |
| [18.3](../tests/REVIEW_18_live.md#L28) | O2856 validates before locking and records the answer after unlocking. | Concurrent changes from 98 can finish at 98.50 after 99. |
| [18.4](../tests/REVIEW_18_live.md#L36) | O2441–2632 infer carry, defer disagreement and cache caps per process. | Lag can double-count purchases, missing baselines can invert side, and restart can enlarge room. |
| [18.5](../tests/REVIEW_18_live.md#L52) | O2511–2551 judge a DB snapshot by journal availability and age. | Losing or restarting the journal can discard a valid baseline. |
| [18.6](../tests/REVIEW_18_live.md#L60) | W314–376 favors attachment, subtracts partial fills already booked at P1389 and overlooks manual coverage. | With books down it can keep 10 over 6, cancel the matching 6 or retain combined excess. |
| [18.7](../tests/REVIEW_18_live.md#L72) | W307 requires zero day net even when opening carry offsets sales. | Selling all 10 carried shares leaves day net −10 and an executable stray. |
| [18.8](../tests/REVIEW_18_live.md#L78) | R699 returns unknown on failure. P1251 checks only truthiness. | A full close can leave a manual sell stop live. |
| [18.9](../tests/REVIEW_18_live.md#L84) | E117, 151, 156 and 306 combine positions-only emergency sizing with missing-order evidence treated as absence. | Selling 10 against 6 reverses the position. An unseen manual stop can also survive flattening. |

The progression matters. Durable holds address 13–15 but introduce release ordering. Aggregate capacity addresses 16 but needs trustworthy holdings and serialization. A lock can serialize app workers yet cannot freeze a broker fill between reads. That is why 18.1 and 18.2 are distinct.

## 4. What a native INTRADAY stop could remove

**Counterfactual, not a broker capability claim.** E76–90 currently supplies no `stopLoss`. E93–108 builds the separate stop. A successful entry response would not establish that the field is honored or that later exits retire the stop. No live order was sent for this map.

| Required broker behavior | Code that could disappear under that condition | What still has to happen |
|---|---|---|
| **Atomic initial protection.** Every fill, including a partial fill, is protected immediately or the entry is rejected. | E209–264 preparation and withdrawal of child stop and emergency-close intents, E273–348 standalone placement, E117–206 emergency unwind and partial-entry cancel/reprotect machinery used solely for missing protection. R637–656 child reconstruction for that purpose. | E76 builds the protected entry. E111 currently reuses that builder for exits, so the field must stay entry-only. Retain entry uncertainty, fill accounting, position persistence, independent broker verification and any separate policy to cancel unfilled entries. T's current trigger depends on the actual fill price. |
| **Broker owns the remaining quantity.** The stop tracks increases, partial sales, manual reductions and complete exits atomically, cannot reverse exposure, and survives app outages. | P1151–1219 stop cancellation before exit, fallback stop preparation and replacement at P1215/1276/1309/1339/1376, P1449–1493, R437–510 stop cleanup and reconstruction, W599 replacement. Remove only stop-related branches from mixed functions. | Keep close-order cancellation, partial-fill accounting, exit sizing, 1R/2R policy, loss limits, square-off and orphan reconciliation. A move to breakeven remains a price decision. |
| **All managed stops use that model.** No legacy independent stops, standalone manual app placement or old test cycle remain. | Retire A378 and its stop-only exception or redesign it. Remove the six `send_stop` sites, E93, O2142 and placement-only waits. W214–609 can lose the app-stop allocation, duplicate selection, cancel and resize routines. O2441–2746 can lose quantity inference, carry snapshots and locking only where no other checks depend on them. | Keep manual-order discovery and conflicting-exit checks. O2906 still uses room for edits. P1581, T81 and W209 still consume snapshots today. Migrate those dependencies before removing storage or helpers. |
| **Native child identity, edit and execution semantics are verified.** | If price changes are broker-managed too, retire P1028 and O2856 plus trigger-attempt state. If independent oversized stops become impossible, retire their W612–707 and O993–1193 hold transitions and associated journal records after outstanding cases settle. | With app-driven trailing, retain an edit path and monotonicity checks. With possible stop-limit gaps, retain W119 monitoring and escalation. Keep a way to block unresolved exposure, verify protection, alert on missing coverage and handle existing orders. |

**Deletion boundary by blocker.** Atomic protection directly removes the separate-stop rejection cause of 18.9. Broker-enforced residual sizing removes the app placement and resize races in 16.1, 17.1–4 and 18.1–2, 4–7 only for migrated orders. The hold failures in 13–15 cease to apply only where the corresponding hold lifecycle is removed. Validation, edits and outside orders (13.1, 18.3, 18.8) still require explicit handling. Generic `send`, `cancel`, intent recovery, audit and the SDK gate remain shared.

If those guarantees hold, the simpler design is to submit one protected entry, read the broker's attached protection and alert on discrepancies. Before deleting any fallback, establish in a separately authorized broker test the field's units, applicability to INTRADAY, long and short behavior, partial fills, visibility after reconnect, edits, gaps, manual trades and simultaneous close/trigger behavior. If the field merely creates another independent order, most of the lifecycle above remains.

## Appendix · Function index and reproduction

Ranges below are inclusive, with nested helpers shown in parentheses. Each group uses the file key from section 1.

**W · services/stop_watchdog.py**

- `not_protecting` 99–102, `uncovered_quantity` 105–107, `quantity_state` 110–116, `check_stops` 119–195
- `take_snapshots` 198–211, `_sweep_stops` 214–304, `_flat_proven` 307–311, `_recorded_remaining` 314–330
- `_held_unconfirmed` 333–376, `_excess` 379–413, `_forget_quantity` 416–418, `_check_quantity` 421–441
- `_cancel_oversized` 444–455, `_cancel_oversized_locked` 458–596, `_place_again` 599–609, `_settle_holds` 612–655
- `sweep_holds` 658–688, `_release` 691–698, `_alert_if_stale` 701–707, `_record` 710–718
- `_expected` 721–725, `_check_expectation` 728–758, `_wrong_side_held` 761–767

**O · services/orders.py**

- `live_stops` 749–761, `trigger_sending` 797–804, `trigger_known` 806–814, `cancel_unconfirmed` 816–834
- `from_an_earlier_day` 993–995, `_as_hold` 1004–1005, `_is_uuid` 1008–1013, `get_hold` 1016–1026
- `known_hold` 1029–1044, `_pending_hold` 1047–1057, `holds_for` 1060–1067, `all_holds` 1070–1075
- `set_hold` 1078–1118, `release_hold` 1125–1149, `_confirm_release` 1155–1164, `reconcile_pending_releases` 1167–1178
- `hold_blocks` 1181–1193, `_journal_hold` 1556–1563, `_journal_release_pending` 1566–1570, `_encode_carried` 1573–1574
- `_decode_carried` 1577–1587, `_journal_carried` 1590–1595, `journal_carried` 1598–1610, `journal_holds` 1613–1620
- `journal_pending_releases` 1626–1639, `journal_hold_state` 1642–1644, `_unreleased_holds` 1647–1655, `_pending_releases` 1658–1672
- `send_stop` 2142–2172, `tighter` 2222–2225, `_shown_trigger` 2228–2244, `working` 2267–2268
- `describe` 2270–2273, `stop_row` 2276–2289, `_stop_row` 2292–2296, `working_orders_in` 2299–2312
- `working_stops_in` 2315–2327, `working_stop_book` 2330–2346, `traded_quantities` 2349–2365, `traded_net_by_symbol` 2368–2390
- `positions_net` 2393–2409, `_day` 2430–2431, `_smaller` 2434–2438, `judge_held` 2441–2467
- `held_judgement` 2470–2480, `cross_check` 2483–2508, `carried_in` 2511–2527, `_journal_begun` 2530–2539
- `_row_is_current` 2542–2551, `ensure_snapshot` 2558–2624, `held_from_fyers` 2627–2632, `_advisory_lock` 2657–2688
- `stop_lock` 2692–2714, `stop_room` 2717–2734, `wait_until_held` 2737–2746, `stop_protects` 2749–2774
- `limit_breached` 2777–2782, `modify_stop` 2856–2943

**E · core/live_executor.py**

- `_build_sl_order` 93–108, `_build_exit_order` 111–114, `_emergency_exit` 117–148, `_other_stops` 151–153
- `_still_filling` 156–159, `_cancel_the_rest` 162–206, `execute_live_trade` 209–264, `_failed` 267–270
- `protect_entry` 273–392

**P · api/routes/paper_trading.py**

- `_is_our_close` 987–993, `settle_position_exits` 996–1002, `record_closed` 1005–1025, `_trail_live_stop` 1028–1055
- `_close_live_position` 1058–1085, `_close_live` 1088–1342 (includes `refuse` 1095–1105, `finish` 1107–1116, `clear_standing_exit` 1151–1219), `_finish_partial_exit` 1345–1378, `_book_partial_exit` 1389–1400
- `_add_exit_fill` 1403–1407, `_broker_net_qty` 1410–1426, `_order_state` 1429–1446, `_restored_sl` 1449–1459
- `_replace_protective_sl` 1462–1493

**R · services/order_recovery.py**

- `_watch_quarantined` 151–192, `live_stop_ids` 195–206, `unprotected_positions` 209–258, `held_symbols` 261–286
- `hold_release_snapshot` 289–318, `no_stop_text` 324–344, `alert_unprotected` 351–366, `_alert` 369–379
- `_resolve_exit` 401–434, `_cancel_leftover_stop` 437–450, `_restore_stop` 453–465, `restore_stop_after_rejection` 468–510
- `settle_exit` 513–572 (includes `mark` 531–532), `settle_position_exits` 575–584, `_resolve_entry` 587–664, `manual_stops` 699–727
- `manual_stop_ids` 730–746, `lost_order_phrase` 754–755, `wait_left_seconds` 763–769, `never_arrived_problems` 772–832
- `_watch_lost` 835–891, `close_orphan` 987–1030 (includes `leave` 994–999), `_close_orphan` 1033–1065, `sweep_account` 1068–1082

**A · api/routes/orders.py**

- `_live_position` 127–133, `_plan` 136–155, `_hold_for_release` 164–169, `hold_release_preview` 173–180
- `hold_release` 184–218, `manual_preview` 222–248, `_manual` 251–364, `manual_close` 368–374
- `manual_stop` 378–381

**T · services/live_test_order.py**

- `run` 61–127 (includes `step` 87–91), `_cycle` 130–247 (includes `stop_back` 225–231), `_check_flat` 250–278, `_row_net` 281–286


### Evidence and limits

From the repository root at `952d15c0`, the local code graph contained 13,596 nodes and 31,964 edges. All 154 tracked backend Python paths were represented. The graph excludes document semantics. The six reviews supply the historical blocker evidence only.

```sh
graphify --help
graphify extract . --code-only
graphify cluster-only . --no-label --no-viz
graphify importers backend/services/orders.py
graphify outline stop_watchdog.py
graphify chain _sweep_stops send
graphify chain check_stops cancel
git diff --stat ce22d8e HEAD -- backend
```

For all paths, follow incoming `calls` links in `graphify-out/graph.json` from the five O functions in section 1, excluding test sources. Graphify returns shortest chains and can collapse repeated calls. Check each caller against its Python syntax tree, including repeated sites such as T132/T222 and R863/R879. Follow callback registration, background tasks and aliases in the source. For the size table, match the listed start lines to graph symbols, sum `end_lineno - lineno + 1` over the outer definitions and count `ast.If` descendants. This establishes static reachability and scope. No broker behavior or trading safety was certified.
