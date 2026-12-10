# Client Demo Guide — Algo Trading System

**URL:** https://stockauto.duckdns.org
**Login:** your admin credentials (stored outside the repo)
**Duration:** 30-45 minutes
**Best time:** During market hours (9:15 AM - 3:30 PM IST) for live data demos

---

## Pre-Demo Checklist (do 10 minutes before)

1. Open https://stockauto.duckdns.org — verify it loads
2. Log in with your admin credentials
3. Check Accounts page — primary account should show "connected"
4. Check System Status — all health cards should be green/healthy
5. Open a second tab with server logs (optional):
   ```
   ssh <user>@<your-server> "journalctl -u stock-automation -f"
   ```

---

## DEMO SCRIPT

### Part 1: System Overview (5 min)

**Show:** Dashboard (/)

"This is the main dashboard of our algorithmic trading system. It monitors the Indian stock markets — NSE and BSE — and automatically detects trading patterns across 3 timeframes: 5-minute, 15-minute, and 1-hour."

Point out:
- **Positions table** — "This shows all open positions with live P&L updates via WebSocket"
- **Events panel** — "Upcoming market events that adjust risk — like RBI policy, F&O expiry"
- **Kill switch** (red button) — "One-click emergency stop for all trading"
- **Navigation bar** — "16 pages covering every aspect of the system"

### Part 2: Account Management (3 min)

**Navigate to:** Accounts (/accounts)

"The system supports up to 5 independent broker accounts. Each account has its own:
- FYERS API credentials
- TOTP auto-login (no manual intervention at market open)
- Independent kill switch
- Separate P&L tracking"

**Show:**
- Primary account is "Connected" (green badge)
- Capital amount displayed
- Active/Inactive toggle
- "The system auto-authenticates every morning at startup using TOTP"

### Part 3: Configuration (5 min)

**Navigate to:** Configuration (/config)

"The system has 243 configurable parameters organized into 6 categories."

**Walk through each tab:**

1. **Risk Management** — "1% risk per trade, 3% daily loss limit, max 3 open positions"
   - Change a value (e.g., max_open_positions from 3 to 2)
   - Click Save
   - Change it back to 3 and Save
   - "Every change is instantly effective and audit-logged"

2. **Confidence** — "The 6-dimension scoring engine needs a minimum 60/100 to trade"

3. **Indicators** — "RSI, MACD, EMA, ADX, ATR, VWAP — all periods configurable"

4. **Watchlist** — "Stock selection filters: Relative Strength, Liquidity (min 50 Cr), ATR volatility (0.5-3%), Market Cap"

5. **Search** — Type "risk" in the search bar — "Instantly find any parameter"

### Part 4: Pattern Detection Engine (5 min)

**Navigate to:** Backtesting (/backtest)

"The system detects 19 candlestick and chart patterns. Let me show you with a backtest."

**Create a backtest:**
- Job Name: `client-demo`
- Start Date: Pick a recent month (e.g., 2026-03-01)
- End Date: 2026-03-31
- Capital: 500000
- Symbols: `NSE:RELIANCE-EQ,NSE:TCS-EQ,NSE:INFY-EQ,NSE:HDFCBANK-EQ,NSE:ICICIBANK-EQ`
- Confidence: 60
- Max Positions: 3
- Risk: 1%
- Check patterns: Hammer, Bullish Engulfing, Morning Star, Shooting Star, Bearish Engulfing
- Click **Run Backtest**

"While this runs, let me explain what happens on each candle close..."

**Explain the pipeline:**
1. Pattern detection scans 19 patterns across 3 timeframes
2. Market regime filter blocks inappropriate patterns (e.g., no reversals in strong trend)
3. 6-dimension confidence engine scores: Order Flow (30%), EMA (20%), RSI (15%), MACD (15%), S/R+VWAP (10%), FII/DII (10%)
4. Risk manager validates position sizing
5. Trade executes only if score >= 60/100

**When backtest completes** — show results:
- Summary tab: total trades, win rate, P&L, Sharpe ratio
- By Pattern tab: which patterns performed best
- By Symbol tab: which stocks were most profitable

### Part 5: Risk Management (3 min)

"Risk management is enforced at every level — it cannot be bypassed."

**Key points to demonstrate:**
- "1% risk per trade — on 5 lakh capital, max loss per trade is 5,000"
- "3% daily loss limit — after 15,000 loss in a day, trading stops automatically"
- "Max 3 simultaneous positions — prevents over-concentration"
- "Cooldown after loss — 15 minutes pause after any losing trade"
- "Auto square-off at 3:20 PM — no overnight positions"

### Part 6: Kill Switch Demo (2 min)

**On Dashboard, click the red KILL SWITCH button**

"This is the emergency stop. Watch what happens..."

- Click KILL SWITCH → Confirm
- **Show:** Red banner "EMERGENCY STOP — ALL TRADING HALTED"
- "All new trade scanning stops immediately. Open positions keep their stop-losses."
- "The kill switch state persists to the database — even if the server restarts, it stays active."

**Click RESUME → Confirm**
- Banner disappears
- "Trading resumes. This can also be triggered per-account independently."

### Part 7: Paper Trading (5 min)

**Navigate to:** Paper Trading (/paper-trading)

"Before going live with real money, the system runs in paper trading mode. It does everything real trading does — detects patterns, scores confidence, validates risk — but simulates the orders instead of sending them to the broker."

**Show:**
- Summary cards (will be zeros initially)
- **Success Criteria** — "All 5 criteria must pass before we go live:
  1. Win Rate >= 55%
  2. Profit Factor >= 1.5
  3. Max Drawdown <= 8%
  4. Minimum 100 trades completed
  5. 8 of last 12 weeks profitable"
- "The system is in paper mode right now. It will NEVER place real orders until we explicitly switch to live mode."

**Navigate to:** Capital Deployment (/capital-deployment)

"Even after paper trading succeeds, we don't go to 100% immediately."

**Show the 5-phase progression:**
1. Paper Trading (current)
2. 20% Capital, 1 position max
3. 40% Capital, 2 positions
4. 70% Capital, 3 positions
5. 100% Capital, 3 positions

"Each phase requires manual approval to advance. If performance drops, we can revert."

### Part 8: Market Intelligence (5 min)

**Navigate to:** Market Regime (/market-regime)

"The system classifies the market every 15 minutes."

**Show:**
- Current regime badge (TRENDING/RANGING/VOLATILE/NEUTRAL)
- ADX, VWAP consistency, ATR values
- "In RANGING markets, only reversal patterns are allowed. In VOLATILE markets, only the highest-confidence signals pass."

**Navigate to:** FII/DII (/fii-dii)

"Institutional flows drive 60-70% of market moves. The system scrapes NSE data daily at 7 PM."

**Show:**
- Current bias (BULLISH/BEARISH/NEUTRAL/CHOPPY)
- "If FII has been buying 5+ consecutive days, confidence is boosted +10 for long trades"

**Navigate to:** Watchlist (/watchlist)

"Every morning at 9:10 AM, the system selects 15-20 stocks from Nifty 50 based on:
- Relative Strength vs Nifty index
- Minimum 50 Cr daily turnover
- Optimal volatility range (0.5-3% ATR)
- Large/Mid cap only (no small caps)"

**Navigate to:** ORB Ranges (/orb-ranges)

"Opening Range Breakout — captures the 9:15-9:45 AM range for each watchlist stock."

### Part 9: Audit & Compliance (3 min)

**Navigate to:** Audit Trail (/audit)

"Every decision is logged — trades taken AND trades skipped with full reasoning. This is SEBI compliant with 5-year retention."

**Show:**
- Filter by event type
- "You can export to CSV for compliance review"

**Navigate to:** Trade History (/trades)

- Show filters: date range, symbol, pattern, outcome
- "Every trade shows: pattern name, confidence score, entry/exit/P&L, exit reason"
- "Export CSV for your records"

### Part 10: System Health (2 min)

**Navigate to:** System Status (/status)

**Show health cards:**
- Database: healthy
- WebSocket: connected
- Broker API: status
- Trading Engine: running/stopped
- Daily P&L
- Alert history — "Every system event is logged here"

### Part 11: Notifications (1 min)

**Navigate to:** Notifications (/notifications)

"The system sends alerts via Telegram and Discord:
- RED alerts: crashes, SL failures, kill switch — immediate action needed
- YELLOW alerts: trade entries, exits, stop loss hits
- GREEN alerts: daily reports, system startup"

### Part 12: Live Market Demo (during market hours only)

If the demo is during 9:15 AM - 3:30 PM IST:

1. **Show Dashboard** — positions updating in real-time via WebSocket
2. **Show server logs** — pattern scanning on each candle close
   ```
   ssh <user>@<your-server> "journalctl -u stock-automation -f --no-pager"
   ```
   Look for:
   - "Running daily stock selection" (after 9:10)
   - "Running market regime check" (every 15 min)
   - "PAPER trade:" or "Trade SKIPPED:" entries

3. **Show Market Regime** — refreshes every 15 seconds with live data

---

## Key Talking Points

### Safety First
- Paper trading mode — cannot place real orders
- Kill switch — one-click stop, persists across restarts
- 1% risk cap — hardcoded maximum
- 3% daily loss limit — auto-stops for the day
- Auto square-off at 3:20 PM — no overnight risk

### Intelligence
- 19 pattern types (candlestick + chart patterns)
- 6-dimension confidence scoring (not just patterns — order flow, EMA, RSI, MACD, S/R, FII/DII)
- Market regime adaptation — different strategies for trending vs ranging vs volatile
- Institutional flow tracking — aligns with smart money

### Reliability
- 2,947 automated tests passing
- Crash recovery — reconciles positions on restart
- Auto-reconnect — TOTP login at every startup
- SystemD auto-restart — service recovers from crashes
- Daily database backups

### Transparency
- Every trade logged with full reasoning
- Every skip logged with reason why
- SEBI-compliant 5-year audit trail
- Full configuration visibility and control

---

## Common Client Questions & Answers

**Q: What if the server crashes during market hours?**
A: SystemD auto-restarts within 10 seconds. On restart, crash recovery runs first — reconciles all positions with the broker, verifies stop-losses are in place, and protects any orphan positions.

**Q: What if the internet goes down?**
A: All positions have stop-losses placed at the broker level. Even if our server is unreachable, the broker executes the stop-loss. The WebSocket auto-reconnects when connectivity returns.

**Q: Can someone accidentally place real orders?**
A: No. Paper trading mode is the default. It requires explicit configuration change AND restart to enable live trading. The code also defaults to paper mode if it can't read the config — fail-safe.

**Q: How do we know when to go live?**
A: The Paper Trading page has 5 success criteria. All 5 must pass over minimum 90 days of paper trading. Then capital deployment is phased: 20% → 40% → 70% → 100%.

**Q: What's the expected return?**
A: We don't make return predictions. The system targets consistent positive edge through pattern detection and risk management. Historical backtesting can show past performance, but past results don't guarantee future returns.

**Q: Is this SEBI compliant?**
A: Yes. Personal use under 10 orders per second threshold. Full audit trail with 5-year retention. All trading through registered brokers (FYERS, Zerodha).

---

## Post-Demo Next Steps

1. **Paper trading observation** — Monitor for 2-4 weeks minimum
2. **Telegram alerts** — Set up so client receives trade notifications on phone
3. **Weekly review** — Check Paper Trading page success criteria progress
4. **When ready** — Advance to 20% capital deployment phase
