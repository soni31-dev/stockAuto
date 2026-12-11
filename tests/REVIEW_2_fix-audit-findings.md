# Review 2: post-355363a fixes on `fix/audit-findings`

Reviewed commits `e15f394` through `ffbe3eb` (including `2125fa4`) from the requested base. All broker calls in added adversarial tests are mocks. A disposable PostgreSQL 15 cluster and `stock_automation_test` database were created under `/private/tmp`, the repository test schema script was applied, and the cluster was stopped after tests. No production endpoint/database was used.

## Findings

| # | Severity | Area | File:line | Failing test | Suggested fix |
|---|---|---|---|---|---|
| 1 | **CRITICAL** | Close quantity can reverse a reduced position | `backend/api/routes/paper_trading.py:998-1003,1033` | `test_close_quantity_is_capped_to_broker_residual[LONG-1]`, `[SHORT--1]` | After canceling the SL, use broker signed net quantity as the authoritative remaining quantity. Verify its sign matches the expected direction; close at most its absolute quantity. If broker quantity is unavailable or inconsistent, send no order and alert. The current code treats any nonzero net quantity as fully open in the original DB quantity. A manual/target partial exit (e.g. DB=4, broker=1) sends 4 and can reverse by 3. |
| 2 | **CRITICAL** | Uncancelled but apparently unfilled stop can race close | `backend/api/routes/paper_trading.py:1000-1017` | `test_uncancelled_unfilled_sl_blocks_close_and_alerts[LONG-4]`, `[SHORT--4]` | When cancel fails and the SL remains pending, do not place a market close even if orderbook says 0 filled and positions still show the full quantity; the SL can fill immediately after the snapshot. Alert and retry only after confirmed cancellation or a separately designed broker-safe synchronization. Existing tests cover the partial-fill cancel failure case, but not an unfilled pending order. |
| 3 | **HIGH** | Partial SL fill is counted twice after retry | `backend/api/routes/paper_trading.py:1019-1027` | `test_retry_does_not_count_same_cumulative_sl_fill_twice[LONG]`, `[SHORT]` | Orderbook `filledQty` is cumulative for that order. If close fails and `_replace_protective_sl` fails, `position.quantity` is reduced but `sl_order_id` remains the old ID. The next close call subtracts that same fill again (example: 4 original, 1 filled, close rejected; retry sends 2 although 3 broker shares remain). Persist order-fill quantity already accounted for, and only apply the delta; invalidate the old order ID safely even when replacement fails.

No new bug was observed in the targeted “already exited” case: when the broker reports net quantity zero, the current implementation sends no order. The existing `test_position_closed_by_hand_is_not_reopened` passes. Full/partial SL cases and the newer close tests pass for their covered event orderings, but the three failures above show those assertions do not prove the invariant across retries, broker quantity reductions, and failed cancellation.

## Targeted review

### `2125fa4`: partial stop-loss fill

The change correctly reads `(filledQty, tradedPrice)`, recognizes a fully filled SL or zero broker net as already flat, and subtracts a partial fill before constructing a close order. It also includes the earlier partial execution in final quantity/P&L when the close succeeds. These paths address the original “any fill means flat” problem.

The safety invariant is still not complete:

- The current closing quantity is based on the DB row minus the recorded SL fill, not the broker's remaining signed quantity. If a target/manual action already reduced the position, the close can exceed the live remainder (critical finding 1).
- Failed cancellation is only blocked when a partial fill is seen or both the order fill and position snapshot are unknown. A still-working unfilled SL is therefore followed by a market order (critical finding 2).
- A failed close stores a partial quantity in the row, but does not reliably make the old SL order ID unusable when SL restoration fails. Since the broker order book reports cumulative fills, the retry subtracts the same execution again (high finding 3).
- A successful market-order response is treated as full execution; partial fill of the close market order is not reconciled before marking the DB position closed. Reconcile `filledQty` and current broker net quantity before finalizing; otherwise a residual position may be unmanaged. This was not a separate failing test in this set, but it should be added to the close-state matrix.

The new adversarial tests in `tests/test_review2_adversarial.py` are deliberately failing against current code and exercise long/short direction. The existing tests in `tests/test_account_isolation.py` for successful partial SL close, partial-fill cancel failure, manual exit, failed market close, and retry are useful but do not cover the three cases above.

### Tick-size master and rounding

- `backend/services/symbol_master.py:49-66` parses positive finite tick values from the FYERS CSV and only calls `set_ticks` after a download parses at least `_MIN_SYMBOLS`. Failed/truncated downloads retry and leave the prior `_ticks` mapping intact. This is the right last-known-good behavior.
- Startup starts a symbol-master task (`backend/main.py:151`) and the scheduler registers the 08:45 IST refresh (`backend/core/trading_orchestrator.py`, job `symbol_master`). Startup does not await that task before enabling scans; until it finishes, tick fallback is used. This is safe for availability but should remain visible in operations status.
- Unknown symbols fall back to NSE price tiers and warn once per symbol per successful reload (`backend/core/tick_size.py:48-63`). Existing tests verify warning and fallback.
- `round_stop` floors a LONG stop and ceilings a SHORT stop (`tick_size.py:73-76`), which keeps stops from becoming tighter. `round_to_tick` rounds to nearest, with no side argument. Current execution uses market entries and stop-market orders; `limitPrice` is zero in these paths. There is no buy-limit/sell-limit order path to verify. If a limit order path is added, nearest rounding is not enough: buy limits should round down and sell limits up (to avoid paying/selling beyond the requested limit), with stop-limit triggers separately reviewed.
- Tests cover master override, retries, failed download preservation, invalid rows, tier fallback, warning-once behavior and stop rounding. `tests/test_ticks_and_charges.py` passed.

### Charges

Hand checks against the defaults:

1. Long 100 shares: ₹500 buy / ₹510 sell. Brokerage = ₹15 + ₹15.30 = ₹30.30; exchange = ₹2.9997; STT = ₹12.75; SEBI = ₹0.101; stamp duty = ₹1.50; GST = 18% × (₹30.30 + ₹2.9997) = ₹5.993946. Total ₹53.644646 → **₹53.64**.
2. Long 1,000 shares: ₹1,000 buy / ₹1,010 sell. Brokerage capped at ₹20 per order = ₹40; exchange = ₹59.697; STT = ₹252.50; SEBI = ₹2.01; stamp duty = ₹30; GST = 18% × (₹40 + ₹59.697) = ₹17.94546. Total ₹402.15246 → **₹402.15**.

`backend/core/charges.py:40-50` correctly applies GST only to brokerage plus exchange transaction charges, excluding STT, stamp duty and SEBI fees. Rates are Decimal settings. The two worked-example tests pass. Slippage remains reported separately from statutory charges.

### `paper_capital` fail-closed

`_load_paper_capital` rejects missing, nonnumeric, nonfinite and nonpositive values, alerts and raises (`backend/api/routes/paper_trading.py:117-143`). Scan records the failure and skips the new-entry phase (`paper_trading.py:1850`); position management happens earlier in the same scan, and scheduled square-off remains independent. This design preserves existing stop/square-off management while refusing new sizing decisions. Dashboard summary endpoints return 503 instead of guessing a capital value. The DB-backed test `test_scan_opens_nothing_but_still_manages_positions` passed, as did invalid/missing/error alert tests in `tests/test_paper_capital.py`.

## Full suite

Command: `TEST_DATABASE_URL=postgresql://amit@127.0.0.1:55432/stock_automation_test /private/tmp/stockauto-audit-venv/bin/python -m pytest -q`.

```text
3249 collected
3241 passed
6 failed
2 skipped
```

All 6 failures are the new review tests: 2 broker-residual quantity cases, 2 uncancelled-unfilled-SL cases, and 2 retry/cumulative-fill cases. Existing DB tests, signal-idempotency tests, simulated-day tests and paper-capital existing-position management tests ran against the temporary test DB and passed. The two skips are optional configuration/FERNET tests. The temporary schema setup printed errors from legacy migrations, but the database-backed test groups listed above ran successfully; the database was disposable and has been stopped.

## Commits reviewed

- `2125fa4`: partial SL fill handling.
- `e15f394`: symbol master and tick loader.
- `99fef81`: config-driven FYERS charge rates.
- `8340d87`, `628487a`: fail-closed paper capital and dashboard behavior.
- `ffbe3eb`: replace source-text assertions with behavior tests.

