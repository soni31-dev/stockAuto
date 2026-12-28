"""Backtest job CRUD endpoints.

Story 14.7: Backtesting UI with Job Configuration and Results
Story 15.1: Historical Data Loader integration
"""

import logging
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.dependencies import get_current_user, get_db
from backend.core.trading_settings import PAPER
from backend.database import get_async_session
from backend.models.account import Account
from backend.models.backtest_job import BacktestJob
from backend.schemas.backtest import (
    BacktestJobListResponse,
    BacktestJobResponse,
    BacktestRunRequest,
)
from backend.services.trading_account import SettingsUnavailable, load_settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/backtest", tags=["backtest"])

WARMUP_DAYS = 45    # the scan looks back 30 days


def _job_to_response(job: BacktestJob) -> BacktestJobResponse:
    """Convert BacktestJob ORM instance to response schema."""
    return BacktestJobResponse(
        id=str(job.id),
        name=job.name,
        status=job.status,
        config=job.config or {},
        results=job.results,
        error_message=job.error_message,
        created_at=job.created_at.isoformat() if job.created_at else "",
        completed_at=job.completed_at.isoformat() if job.completed_at else None,
    )


@router.post("/run", response_model=BacktestJobResponse, status_code=201)
async def run_backtest(
    payload: BacktestRunRequest,
    background_tasks: BackgroundTasks,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new backtest job and immediately start execution.

    Saves the job as PENDING, then kicks off the background task
    which fetches historical data from FYERS and runs the engine.
    """
    config = {
        "start_date": str(payload.start_date),
        "end_date": str(payload.end_date),
        "symbols": payload.symbols,
    }

    job = BacktestJob(name=payload.name, config=config)
    db.add(job)
    await db.commit()
    await db.refresh(job)

    # Auto-start execution in background
    background_tasks.add_task(_run_backtest_task, str(job.id))
    logger.info("Backtest job created and started: %s (id=%s)", job.name, job.id)
    return _job_to_response(job)


@router.get("", response_model=BacktestJobListResponse)
async def list_backtest_jobs(
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all backtest jobs ordered by creation date (newest first)."""
    query = select(BacktestJob).order_by(BacktestJob.created_at.desc())
    result = await db.execute(query)
    jobs = result.scalars().all()

    return BacktestJobListResponse(
        jobs=[_job_to_response(j) for j in jobs],
        count=len(jobs),
    )


@router.get("/{job_id}", response_model=BacktestJobResponse)
async def get_backtest_job(
    job_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a single backtest job by ID."""
    result = await db.execute(
        select(BacktestJob).where(BacktestJob.id == job_id)
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Backtest job not found")

    return _job_to_response(job)


@router.delete("/{job_id}", status_code=200)
async def delete_backtest_job(
    job_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a backtest job."""
    result = await db.execute(
        select(BacktestJob).where(BacktestJob.id == job_id)
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Backtest job not found")

    await db.delete(job)
    await db.commit()

    logger.info("Backtest job deleted: %s (id=%s)", job.name, job.id)
    return {"detail": "Backtest job deleted"}


async def _paper_profile(session: AsyncSession):
    """The first active account with usable Paper settings, and those settings."""
    accounts = (await session.execute(
        select(Account.id).where(Account.is_active.is_(True)).order_by(Account.account_name)
    )).scalars().all()
    for account_id in accounts:
        try:
            return str(account_id), await load_settings(session, str(account_id), PAPER)
        except SettingsUnavailable:
            continue
    raise RuntimeError("No account has Paper trading settings. Save them on the "
                       "Trading Settings page first.")


async def _run_backtest_task(job_id: str) -> None:
    """Background task to load historical data and run backtest engine."""
    from backend.core.backtest_engine import (
        BacktestConfig,
        FrozenBacktestEngine,
        save_backtest_trades,
    )
    from backend.services.historical_data_loader import load_historical_data

    db = get_async_session()
    try:
        async with db as session:
            result = await session.execute(
                select(BacktestJob).where(BacktestJob.id == job_id)
            )
            job = result.scalar_one_or_none()
            if not job:
                return

            try:
                job.status = "RUNNING"
                await session.commit()

                config = job.config or {}
                raw_symbols = config.get("symbols", [])
                # Normalize symbols: "RELIANCE" → "NSE:RELIANCE-EQ"
                symbols = []
                for s in raw_symbols:
                    s = s.strip()
                    if not s:
                        continue
                    if ":" not in s:
                        s = f"NSE:{s}-EQ"
                    symbols.append(s)
                start_date = date.fromisoformat(config.get("start_date", "2024-01-01"))
                end_date = date.fromisoformat(config.get("end_date", "2024-01-31"))

                # Get an authenticated FYERS client for historical data
                fyers_client = None
                try:
                    from backend.services.account_auth_manager import get_account_auth_manager

                    mgr = get_account_auth_manager()
                    for acct_id in mgr.authenticated_account_ids:
                        manager = mgr._managers.get(acct_id)
                        if manager and hasattr(manager, "_fyers_model") and manager._fyers_model:
                            fyers_client = manager._fyers_model
                            logger.info("Using FYERS client from account %s for backtest", acct_id)
                            break
                except Exception as e:
                    logger.warning("Could not get FYERS client for backtest: %s", e)

                if fyers_client is None:
                    raise RuntimeError(
                        "No authenticated FYERS account available. "
                        "Please connect an account on the Accounts page first."
                    )

                account_id, settings = await _paper_profile(session)
                job.config = {**config, "account_id": account_id,
                              "initial_capital": float(settings.total_capital)}
                await session.commit()

                # Load historical data from FYERS API (Story 15.1). The days
                # before the start only feed the indicators; they are asked for
                # separately, so the range FYERS allows is not used up by them.
                historical_data = await load_historical_data(
                    db=session,
                    symbols=symbols,
                    start_date=start_date,
                    end_date=end_date,
                    fyers_client=fyers_client,
                )
                warmup = await load_historical_data(
                    db=session,
                    symbols=symbols,
                    start_date=start_date - timedelta(days=WARMUP_DAYS),
                    end_date=start_date - timedelta(days=1),
                    fyers_client=fyers_client,
                )
                missing = [s for s in symbols
                           if not historical_data.get(s, {}).get("5M")
                           or not warmup.get(s, {}).get("5M")]
                if missing:
                    raise RuntimeError(
                        f"No candles from FYERS for {', '.join(missing)}; nothing was run")
                for symbol, frames in historical_data.items():
                    frames["5M"] = warmup.get(symbol, {}).get("5M", []) + frames.get("5M", [])

                # Run frozen backtest engine (Story 15.2)
                bt_config = BacktestConfig(
                    job_id=job_id,
                    settings=settings,
                    start_date=start_date,
                )
                engine = FrozenBacktestEngine(bt_config)
                bt_result = await engine.run(historical_data)
                if bt_result.error:
                    raise RuntimeError(f"Nothing was replayed: {bt_result.error}")

                # Save trades to database
                await save_backtest_trades(session, job_id, bt_result.trades)

                # Compute comprehensive metrics (Story 15.3)
                from backend.core.backtest_metrics import compute_backtest_metrics
                from datetime import datetime as dt, timezone as tz

                metrics = compute_backtest_metrics(
                    trades=bt_result.trades,
                    equity_curve=engine.equity_curve,
                    initial_capital=float(settings.total_capital),
                )

                # Ensure all values are JSON-serializable (convert datetimes)
                import json as _json

                def _make_serializable(obj):
                    if isinstance(obj, dict):
                        return {k: _make_serializable(v) for k, v in obj.items()}
                    elif isinstance(obj, (list, tuple)):
                        return [_make_serializable(v) for v in obj]
                    elif hasattr(obj, "isoformat"):  # datetime
                        return obj.isoformat()
                    elif isinstance(obj, Decimal):
                        return float(obj)
                    return obj

                metrics = _make_serializable(metrics)

                # Save results with a fresh session to avoid stale connection
                db_save = get_async_session()
                async with db_save as save_session:
                    save_result = await save_session.execute(
                        select(BacktestJob).where(BacktestJob.id == job_id)
                    )
                    save_job = save_result.scalar_one_or_none()
                    if save_job:
                        save_job.status = "COMPLETED"
                        save_job.completed_at = dt.now(tz.utc)
                        save_job.results = metrics
                        await save_session.commit()
                        logger.info("Backtest %s completed: %d trades", job_id, metrics.get("overall", {}).get("total_trades", 0))

            except Exception as exc:
                logger.exception("Backtest job %s failed", job_id)
                try:
                    db_fail = get_async_session()
                    async with db_fail as fail_session:
                        fail_result = await fail_session.execute(
                            select(BacktestJob).where(BacktestJob.id == job_id)
                        )
                        fail_job = fail_result.scalar_one_or_none()
                        if fail_job:
                            fail_job.status = "FAILED"
                            fail_job.error_message = str(exc)[:1000]
                            await fail_session.commit()
                except Exception:
                    logger.exception("Failed to update job status for %s", job_id)
    except Exception as e:
        logger.exception("Backtest task error for job %s", job_id)


@router.post("/{job_id}/start", response_model=BacktestJobResponse)
async def start_backtest(
    job_id: str,
    background_tasks: BackgroundTasks,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Start execution of a PENDING backtest job."""
    result = await db.execute(
        select(BacktestJob).where(BacktestJob.id == job_id)
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Backtest job not found")
    if job.status != "PENDING":
        raise HTTPException(
            status_code=400,
            detail=f"Job is {job.status}, only PENDING jobs can be started",
        )

    background_tasks.add_task(_run_backtest_task, job_id)
    logger.info("Backtest job started: %s (id=%s)", job.name, job.id)
    return _job_to_response(job)


@router.get("/{job_id}/results")
async def get_backtest_results(
    job_id: str,
    username: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get detailed backtest results including per-pattern and per-timeframe stats.

    Story 15.3: Performance Metrics and Per-Pattern Analysis
    """
    result = await db.execute(
        select(BacktestJob).where(BacktestJob.id == job_id)
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Backtest job not found")
    if job.status != "COMPLETED":
        raise HTTPException(
            status_code=400,
            detail=f"Job is {job.status}, results only available for COMPLETED jobs",
        )

    return {
        "job_id": str(job.id),
        "name": job.name,
        "config": job.config,
        "results": job.results,
    }
