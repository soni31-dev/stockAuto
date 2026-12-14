# Review 7 — final live-readiness review of `fix/audit-findings`

**Verdict: NOT SAFE FOR LIVE.** The journal and Resolve fixes from Review 6 are present, the one-stop-loss warning is visible, and the enumerated order paths in the map use the guarded order service. Three new failure injections still show unsafe order behavior: a manual close can create a second working close after a stale book and cancel acknowledgement; the one-share live-test workflow can leave its bought share without a stop after the close is rejected; and a trailing-stop update whose answer is lost can be retried at a weaker price. The static order-path guard also misses computed `getattr` on an SDK subclass. Do not enable real-money automation until the first three behaviors are fixed and the guard is strengthened.

No production host/database was accessed. Every FYERS interaction in this review used `FakeBroker` or the browser test's `MockFyers`; no real FYERS order endpoint was called. Only tests and this report were changed.

## 1. Resolve regression test requested

Updated only `test_late_broker_visibility_after_resolve_cannot_allow_another_close` in `tests/test_order_safety.py` as requested: removed the `protected_once(broker)` expectation and asserted that Resolve submits nothing, retains the exact close intent in quarantine, keeps the no-stop warning and repeating Telegram alert active, and refuses both manual stop and manual close after FYERS exposes the hidden working close. The test passes on this branch. The later recovery/close assertion still verifies there is at most one working close.

## 2. Order-path map and guard

Independent searches of backend Python for SDK methods, order endpoint names, raw HTTP URLs, `FyersModel` creation, and aliases found no current production order call outside `backend/services/orders.py` and its three `FyersAuthManager` wrappers in `backend/services/fyers_client.py`. SDK construction is in `fyers_client.py` / `account_auth_manager.py`; the proxy in `fyers_rate_limiter.py` forwards SDK methods but does not itself submit an order. The map covers the current scheduler, recovery, manual close/stop, live-test order, per-account kill, quote/loss square-off, scan, and trailing-stop paths. Current call map: **complete for statically discovered paths**.

The guard is not a reliable future-proof barrier. New adversarial `test_guard_rejects_computed_getattr_on_an_sdk_subclass` fails: the following unsafe source is missed by the current checks (no direct endpoint attribute, no exact endpoint string, and no `FyersModel(` constructor call):

```python
class RogueModel(FyersModel):
    def close(self, data):
        method = "place" + "_order"
        return getattr(self, method)(data=data)
```

No such bypass exists in the current application tree, so the map is not missing a presently used call. But the AST guard can silently allow a future direct FYERS call and must be strengthened before treating it as enforcement. It should resolve aliases and constant string composition, reject SDK subclasses/aliases outside the approved client factory, and fail closed on unknown dynamic access to order-capable clients.

## 3. New blockers

| # | Severity | Area | File:line | Failing test / observed behavior | Suggested fix |
|---|---|---|---|---|---|
| 1 | **CRITICAL** | Manual close, held close release, cancel race | `backend/api/routes/orders.py:195-207`; `backend/api/routes/paper_trading.py:1146-1158` | `tests/test_review6.py::TestManualClose::test_manual_close_does_not_release_quarantined_close_on_stale_absence` fails. It resolves a close as not filled while FYERS books lag, then makes `cancel_order` return `s=ok` without actually ending the order. Result is `(HTTP 200, 4 sends, 2 working closes)`: two full-size sells against a 10-share long. `_manual` releases the quarantine when `orders.find()` does not see the order; later `clear_standing_exit()` treats the cancel acknowledgement itself as proof it is gone (`gone = cancelled or …`) and submits another close while the broker still holds the original. | Never release a possibly-sent close because one snapshot omits it. Treat cancel `s=ok` as an acknowledgement, not terminal cancellation; keep the quarantine and close slot until a subsequent authoritative order/trade reconciliation proves terminal status or the broker net is reconciled safely. Do not submit a second close while the first can still fill. |
| 2 | **HIGH** | Live-test order leaves an unprotected real position | `backend/services/live_test_order.py:100-111, 158-169` | `tests/test_review6.py::TestLiveTestOrder::test_close_rejection_after_test_stop_cancel_keeps_position_protected` fails. Fake FYERS accepts the one-share buy and stop, the tool cancels the stop, then FYERS rejects the close. It returns with broker net `+1`, zero working stop-losses, and only an alert. The failure branch passes `place_stop=False` with no stop id. | On a definitive close rejection after cancelling its test stop, restore and confirm a broker stop before returning; if restoration cannot be confirmed, keep the position in an explicit unresolved/unprotected state with repeated alerts and require operator action. Add rejection, timeout, and restart cases after stop cancellation. |
| 3 | **HIGH** | Trailing stop after lost modify response | `backend/services/orders.py:916-937`; `backend/api/routes/paper_trading.py:1028-1049` | `tests/test_order_paths.py::TestTrailingStop::test_lost_modify_answer_cannot_be_retried_at_a_weaker_price` fails. The first modify is applied at 99.00, then its response times out; DB correctly remains at 98.00. On the next scan a candle proposes 98.50, and the code sends that weaker stop. Observed behavior is `(False, True, [99.0, 98.5], 98.5)` rather than a single attempt at 99.00. It only saves a price on a successful response, but it does not preserve the unknown attempted price or reconcile it before another scan. | Persist a per-stop modification intent including the desired price before dispatch. Treat timeout as unknown, re-read/reconcile the broker stop before retrying, and never submit a price weaker than the most protective confirmed or possibly applied price. |
| 4 | **HIGH** | Order-path guard evasion | `tests/test_order_path_guard.py:128-152` | `tests/test_order_path_guard.py::test_guard_rejects_computed_getattr_on_an_sdk_subclass` fails on the synthetic subclass/computed-name example above. This is a static-analysis bypass, not a currently discovered application callsite. | Extend the guard to resolve imports/aliases and constant expressions, detect subclasses and alternate SDK constructors, and treat dynamic method dispatch on broker models as forbidden unless explicitly wrapped. Add adversarial fixtures for each bypass. |
| 5 | **MEDIUM** | Randomized-suite stability | `tests/conftest.py` / shared test DB state | Full run seed 1 had 36 additional failures beyond the four persistent new blockers, spread across order-safety, loss-limit, partial-exit, live-stop-status, and simulated-day tests. Seeds 2026 and 731947 did not reproduce those 36. This is test-order dependence and makes the suite's live-safety signal unstable. | Isolate/reset DB and process state for every test that needs it; rerun the formerly failing cases in the same randomized seed until reproducible and clean. |

## 4. Choices beyond the prior review

| Choice | Judgment | Safety consequence |
|---|---|---|
| A torn journal line taints orders created before the next intact line/mark | **Sound and conservative.** The parser checks checksums; it does not vouch for earlier unresolved intents after damage, and a later intact MARK establishes trust for subsequent orders. Missing/unreadable journals vouch for nothing. `TestJournal` damage, checkpoint, append-only, and recovery tests passed in the full runs. | No duplicate path found from this policy. It may leave older orders quarantined, which is safer than assuming unsent. |
| Cancel and stop modification remain allowed with kill switch on or `ALLOW_LIVE_TRADING=false` | **Appropriate in principle.** A kill/master switch should block new entries while allowing risk-reducing closes and protection. Existing tests cover this behavior. | The discovered manual-close race is about trusting cancel acknowledgement, not about allowing cancels under the switches. Modification still needs the timeout/idempotency fix above. |
| Manual close releases a held close slot after an absent broker lookup | **Unsafe — blocker 1.** Absence is not proof, and the manual path can release the slot then issue another close. | Reproduced two working sells. |
| Live-test endpoint requires server master switch/admin phrase but not the regular live-strategy toggle | **Explicit exception, not a duplicate/oversize finding by itself.** `live_test_order.run()` checks `orders.new_orders_blocked()` (master + per-account kill), then deliberately submits one share after the admin types `BUY 1 SYMBOL`. That means an admin can place a real test trade while strategy live mode is off. | The exception must remain clearly identified as a real-money action. Its current close-rejection path is nevertheless unsafe because it can leave the one share without a stop (blocker 2). If the product contract is “live toggle off means no live orders of any kind,” add that server-side check too. |
| Per-account kill still closes that account's positions | **Correct fail-safe behavior.** It blocks new entries for that account while working its existing exposure. Account-isolation and per-account kill tests pass. | No duplicate or cross-account order found in the covered path. |
| Trailing stop | **Partially meets the stated rule.** It targets only an accepted STOP_LOSS intent belonging to the account; it does not modify a close or UNKNOWN order; each SDK call is one attempt; DB price changes only after success. But the repeated scan after an unknown answer can issue a second, weaker modification (blocker 3). | Not safe until unknown modifications are reconciled and monotonicity is enforced against the broker's state. |

## 5. Six older test changes

Reviewed the six behavior changes in older `test_order_safety.py` cases after `92389ba`. **They are legitimate and do not weaken the core assertions:**

1. Entry Resolve now expects no automatic stop order and separately exercises the explicit admin place-stop action.
2. The “saved but never sent” restart fixture now initializes the journal, matching the production `prepare()` contract.
3. Restart recovery after an unresolved entry expects Resolve to send nothing and separately tests the admin stop action.
4. Unconfirmed close tests leave the stop absent until the admin explicitly handles it; the original assertion that Resolve itself recreates a stop was removed to avoid an unsafe second exit.
5. Partial-exit recovery similarly exercises the admin stop action after Resolve rather than implying Resolve submits an order.
6. The “FYERS is believed over the user” test now verifies FYERS data is shown but the admin decision is recorded as `not_filled`/quarantined. It still asserts no order is sent; the follow-up late visibility and active-slot tests cover the late order.

The `exit_positions` expectation was removed because that client method was deleted; the guard explicitly asserts it is absent. Journal tests were updated from truncation/consumption expectations to append-only evidence, which matches the implementation. These are reasonable test corrections; they do not explain or mask the new manual stale-cancel regression.

## 6. Test isolation and live-order safety

`config/.env.test` sets `ALLOW_LIVE_TRADING=true` so tests can drive the live order code. This does **not** load production `.env`: `tests/conftest.py` sets `APP_ENV_FILE` to the absolute test file before backend imports, applies only that file, checks for local host + `*_test` DB + empty broker/alert secrets, and refuses unsafe settings. Auth tests patch the SDK model; order tests use fake clients; the browser server's `MockFyers.__getattr__` raises on any unimplemented method and startup auth/scheduler are disabled. The three full runs and smoke suite used a temporary `*_test` PostgreSQL database and test doubles. No tested path could reach real FYERS with the committed blank test credentials.

## 7. Re-checks from Reviews 1–6

The central prior findings were re-exercised through the full suite and targeted tests:

- Review 1: per-account client isolation, closed-candle boundary, configured confidence threshold, test DB guard, and live-toggle authentication tests passed in seeds 2026 and 731947. Seed 1 had an order-dependent `test_live_stop_status::test_an_order_id_of_another_account_is_not_ours` failure; it passed in the other seeds. Older broad audit items that were marked partial/unproven (exchange holiday scheduling, every pattern's textbook validity, and some operations/coverage points) are not converted into a blanket live-readiness claim by these runs.
- Review 2: signed broker quantity cap, partial-fill accounting, cancel-failure protection, charges and paper-capital tests passed in the two stable seeds. The new cancel-ack race is a separate hole not covered by the earlier “cancel returns failure” tests.
- Review 3: trading settings/API validation, confirmation, account profiles, daily loss limit persistence, after-charge filter, symbols and migrations have their regression tests; these passed in seeds 2026 and 731947.
- Review 4: quote outage and feed-wide fallback, order idempotency/recovery and partial-exit accounting passed in seeds 2026 and 731947. The new manual Resolve/cancel variant still defeats at-most-one-close.
- Review 5: the prior DB-down-after-prepare duplicate-close test and its 1–10,000 size charge sweep passed in seeds 2026 and 731947.
- Review 6: checksummed append-only journal, recovery, human-only Resolve, quarantine, alert, dashboard no-stop banner, and known-close visibility tests passed. The updated late-broker test requested in this review passes; the adjacent manual button path exposes a new duplicate.

## 8. Verification

Temporary PostgreSQL: local cluster on port 55432 and database `stock_automation_live_review_test`; no production database access.

| Check | Result |
|---|---|
| Full backend suite, seed 1 | **3,911 passed, 40 failed, 2 skipped** (3,953 collected). Four failures are the persistent new adversarial tests; 36 additional failures were order-dependent and spread across safety, loss-limit, partial-exit, live-stop-status and simulated-day tests. |
| Full backend suite, seed 2026 | **3,947 passed, 4 failed, 2 skipped**. Failures: manual stale-cancel close, live-test stop-loss loss, weaker trailing-stop retry, and guard evasion. |
| Full backend suite, seed 731947 | **3,947 passed, 4 failed, 2 skipped**. Same four failures. |
| Migration round-trip | `tests/test_migration_roundtrip.py`: **6 passed**; realistic seed includes 2,353 paper positions, two accounts, live positions/config, 049→latest→049→latest and one-step downgrade checks. |
| Frontend build | `cd frontend && npm run build`: **passed** (TypeScript + Vite). |
| Browser smoke | `TEST_DATABASE_URL=…_test E2E_PYTHON=… npm run test:smoke`: **72 passed**. The browser's fake broker rejects all unimplemented FYERS methods. |
| Focused updated Resolve test | **passed**: no order on Resolve; old close remains tracked; warning/alerts repeat; manual stop/close refuse once FYERS shows the working order. |
| New manual stale-cancel test | **fails as expected**: expected one working close/no new send; observed `(200, 4, 2)`. |
| New live-test failure injection | **fails as expected**: position remains net `+1` and has zero working stops after close rejection. |
| New trailing lost-answer test | **fails as expected**: next scan sends `98.50` after an uncertain `99.00` update. |
| New guard bypass test | **fails as expected**: computed SDK method call is not detected. |

Two skipped tests are existing environment-dependent FERNET and `.env` setup cases. Browser smoke regenerated screenshot files; they were restored and are not included in the review commit.

## Required fixes before real-money use

1. Keep quarantined/possibly-working exits blocked until FYERS conclusively confirms terminal state; do not equate cancel acknowledgement or an empty book with cancellation.
2. Ensure a failed live-test close restores/validates protection or blocks further activity with a persistent, operator-visible emergency state.
3. Make trailing-stop updates idempotent and monotonic across timeouts, scans, and restarts.
4. Strengthen the order-path guard against computed dispatch, aliases, subclasses, and dynamic SDK construction.
5. Resolve the seed-1 order-dependent test failures and get three clean randomized full-suite runs after fixes.

**NOT SAFE FOR LIVE**
