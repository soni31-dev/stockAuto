# Story 15.1: Historical Data Loader with Candle Reconstruction

Status: ready-for-dev

## Story

As a backtesting engine,
I want to load historical OHLCV data from FYERS API and reconstruct candles,
So that I can simulate live trading on past data.

## Acceptance Criteria

1. **Given** a backtest job specifies date range and symbols, **When** the data loader fetches historical data, **Then** it requests 5-minute candles from FYERS API for the date range
2. **And** it reconstructs 15M and 1H candles from 5M data (no separate API calls for each timeframe)
3. **And** data is cached in `backtest_candles` table to avoid repeated API calls
4. **And** if cache exists for the date range, it loads from database (fast)
5. **And** data loader handles API rate limits with exponential backoff

## Tasks / Subtasks

- [ ] Task 1: Create `backtest_candles` database table and migration (AC: #3)
  - [ ] Migration file `034_create_backtest_candles.sql`
  - [ ] SQLAlchemy ORM model `BacktestCandle` in `backend/models/backtest_candle.py`
- [ ] Task 2: Create historical data loader service (AC: #1, #4, #5)
  - [ ] `backend/services/historical_data_loader.py` with FYERS API integration
  - [ ] Fetch 5M candles for date range and symbol list
  - [ ] Exponential backoff for API rate limits (3 retries, 1s/2s/4s delays)
  - [ ] Cache check: query `backtest_candles` before API call
  - [ ] Bulk insert fetched candles to cache table
- [ ] Task 3: Candle reconstruction logic (AC: #2)
  - [ ] `backend/services/candle_reconstructor.py`
  - [ ] Reconstruct 15M candles from 5M (aggregate 3 consecutive 5M candles)
  - [ ] Reconstruct 1H candles from 5M (aggregate 12 consecutive 5M candles)
  - [ ] Handle partial candles at market open/close boundaries
  - [ ] Return dict keyed by timeframe: `{"5M": [...], "15M": [...], "1H": [...]}`
- [ ] Task 4: Wire into backtest API endpoint (AC: #1)
  - [ ] Update `backend/api/routes/backtest.py` to trigger data loading when job starts
  - [ ] Add `/api/v1/backtest/{job_id}/start` endpoint to begin execution
- [ ] Task 5: Write tests (All ACs)
  - [ ] `tests/test_historical_data_loader.py`
  - [ ] `tests/test_candle_reconstructor.py`

## Dev Notes

### Architecture Patterns
- **Database:** PostgreSQL with SQLAlchemy 2.0+ async (asyncpg driver)
- **API:** FastAPI with async endpoints, JWT auth via `get_current_user` dependency
- **Models:** SQLAlchemy ORM with `Mapped` type annotations, `Base` from `backend/models/base.py`
- **Config:** DB-driven config via `system_config` table, app settings via `backend/core/config.py`

### FYERS API Integration
- Existing FYERS auth module in `backend/services/` handles authentication
- Historical data API: `fyers.history(data={"symbol": "NSE:SYMBOL-EQ", "resolution": "5", "date_format": "1", "range_from": "2024-01-01", "range_to": "2024-01-31", "cont_flag": "1"})`
- API returns `{"candles": [[timestamp, open, high, low, close, volume], ...]}` format
- Rate limit: ~10 requests/second, use exponential backoff

### Candle Reconstruction Rules
- **5M → 15M:** Group candles by 15-min windows (9:15-9:30, 9:30-9:45, etc.)
  - Open = first 5M open, High = max of 3 highs, Low = min of 3 lows, Close = last 5M close, Volume = sum
- **5M → 1H:** Group candles by 1-hour windows (9:15-10:15, 10:15-11:15, etc.)
  - Same OHLCV aggregation as 15M but with 12 candles
- Market hours: 9:15 AM to 3:30 PM IST (375 minutes = 75 five-minute candles per day)

### Existing Backtest Infrastructure (Epic 14)
- `BacktestJob` model exists in `backend/models/backtest_job.py` with status: PENDING/RUNNING/COMPLETED/FAILED
- `BacktestRunRequest` schema in `backend/schemas/backtest.py`
- API routes in `backend/api/routes/backtest.py` with CRUD operations
- Frontend backtesting UI in `frontend/src/pages/Backtesting.tsx`

### Project Structure Notes
- New files go in `backend/services/` for data loader and reconstructor
- New model in `backend/models/backtest_candle.py`
- Migration in `database/schemas/migrations/034_create_backtest_candles.sql`
- Tests in `tests/` directory matching module names

### References
- [Source: _bmad-output/planning-artifacts/epics.md#Story 15.1]
- [Source: backend/models/backtest_job.py - existing backtest model]
- [Source: backend/api/routes/backtest.py - existing backtest API]
- [Source: backend/schemas/backtest.py - existing backtest schemas]

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6 (1M context)

### Completion Notes List
- Ultimate context engine analysis completed - comprehensive developer guide created
