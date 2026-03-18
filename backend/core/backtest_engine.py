"""Frozen backtesting engine with zero lookahead bias.

Story 15.2: Processes historical candles sequentially using production-identical
logic. Order Flow dimension is excluded (no WebSocket data in backtest).
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.backtest_trade import BacktestTrade

logger = logging.getLogger(__name__)


@dataclass
class BacktestConfig:
    """Configuration for a backtest run."""

    job_id: str
    initial_capital: float = 100000.0
    risk_per_trade: float = 1.0  # percent
    max_positions: int = 3
    confidence_threshold: int = 65
    pattern_filters: list[str] = field(default_factory=list)


@dataclass
class SimulatedPosition:
    """An open position during backtest simulation."""

    symbol: str
    timeframe: str
    direction: str
    pattern_name: str
    entry_price: float
    stop_loss: float
    quantity: int
    confidence_score: float
    entry_time: datetime
    peak_price: float = 0.0

    def __post_init__(self):
        self.peak_price = self.entry_price


@dataclass
class BacktestResult:
    """Results from a backtest run."""

    job_id: str
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_pnl: float = 0.0
    max_drawdown: float = 0.0
    trades: list[dict[str, Any]] = field(default_factory=list)


class FrozenBacktestEngine:
    """Engine that replays historical candles with production logic.

    Key design principles:
    - Process candles one at a time, chronologically
    - Never access future data (zero lookahead)
    - Use production-identical indicator calculations
    - Order Flow dimension excluded (scored as 0)
    """

    def __init__(self, config: BacktestConfig):
        self.config = config
        self.capital = config.initial_capital
        self.positions: list[SimulatedPosition] = []
        self.closed_trades: list[dict[str, Any]] = []
        self.equity_curve: list[dict[str, Any]] = []
        self.peak_equity = config.initial_capital
        self.max_drawdown = 0.0

        # Indicator buffers (per symbol) - only past data
        self._price_history: dict[str, list[float]] = {}
        self._high_history: dict[str, list[float]] = {}
        self._low_history: dict[str, list[float]] = {}
        self._volume_history: dict[str, list[int]] = {}
        self._last_prices: dict[str, float] = {}  # Track last known price per symbol

    def _update_indicators(
        self, symbol: str, candle: dict[str, Any]
    ) -> dict[str, Any]:
        """Update indicator buffers with new candle data.

        Only uses data available up to (and including) the current candle.
        Returns computed indicator values.
        """
        prices = self._price_history.setdefault(symbol, [])
        highs = self._high_history.setdefault(symbol, [])
        lows = self._low_history.setdefault(symbol, [])
        volumes = self._volume_history.setdefault(symbol, [])

        prices.append(candle["close"])
        highs.append(candle["high"])
        lows.append(candle["low"])
        volumes.append(candle["volume"])

        indicators: dict[str, Any] = {}

        # EMA calculations (only from available history)
        if len(prices) >= 20:
            ema_9 = self._ema(prices, 9)
            ema_21 = self._ema(prices, 21)
            indicators["ema_9"] = ema_9
            indicators["ema_21"] = ema_21
            indicators["ema_aligned"] = ema_9 > ema_21

        # RSI (14-period)
        if len(prices) >= 15:
            indicators["rsi"] = self._rsi(prices, 14)

        # ATR (14-period)
        if len(prices) >= 15:
            indicators["atr"] = self._atr(prices, 14, highs=highs, lows=lows)

        # Volume average
        if len(volumes) >= 20:
            indicators["avg_volume"] = sum(volumes[-20:]) / 20
            indicators["volume_ratio"] = candle["volume"] / indicators["avg_volume"]

        return indicators

    @staticmethod
    def _ema(prices: list[float], period: int) -> float:
        """Calculate EMA using only available historical data."""
        if len(prices) < period:
            return prices[-1]
        multiplier = 2.0 / (period + 1)
        ema = sum(prices[:period]) / period
        for price in prices[period:]:
            ema = (price - ema) * multiplier + ema
        return ema

    @staticmethod
    def _rsi(prices: list[float], period: int = 14) -> float:
        """Calculate RSI using only available historical data."""
        if len(prices) < period + 1:
            return 50.0

        gains = []
        losses = []
        for i in range(1, len(prices)):
            change = prices[i] - prices[i - 1]
            gains.append(max(0, change))
            losses.append(max(0, -change))

        avg_gain = sum(gains[-period:]) / period
        avg_loss = sum(losses[-period:]) / period

        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))

    @staticmethod
    def _atr(
        prices: list[float],
        period: int = 14,
        highs: list[float] | None = None,
        lows: list[float] | None = None,
    ) -> float:
        """Calculate Average True Range.

        Uses true range (high-low, |high-prev_close|, |low-prev_close|)
        when high/low data is available; falls back to close-to-close.
        """
        if len(prices) < period + 1:
            return 0.0
        true_ranges = []
        for i in range(1, len(prices)):
            if highs and lows and len(highs) > i and len(lows) > i:
                tr = max(
                    highs[i] - lows[i],
                    abs(highs[i] - prices[i - 1]),
                    abs(lows[i] - prices[i - 1]),
                )
            else:
                tr = abs(prices[i] - prices[i - 1])
            true_ranges.append(tr)
        return sum(true_ranges[-period:]) / period

    def _evaluate_entry(
        self, symbol: str, candle: dict[str, Any], indicators: dict[str, Any],
        timeframe: str,
    ) -> SimulatedPosition | None:
        """Evaluate if current candle warrants a trade entry.

        Simplified confidence scoring for backtest using available indicators.
        Order Flow dimension is excluded (scored as 0).
        """
        if len(self.positions) >= self.config.max_positions:
            return None

        # Check if already in position for this symbol
        if any(p.symbol == symbol for p in self.positions):
            return None

        # Need minimum indicator data
        if "ema_9" not in indicators or "rsi" not in indicators:
            return None

        # Simple confidence scoring (production-like but without Order Flow)
        score = 0.0

        # EMA alignment (max 20)
        if indicators.get("ema_aligned"):
            score += 20.0

        # RSI in optimal range 40-60 (max 15)
        rsi = indicators.get("rsi", 50)
        if 40 <= rsi <= 60:
            score += 15.0
        elif 30 <= rsi <= 70:
            score += 8.0

        # Volume above average (max 10)
        vol_ratio = indicators.get("volume_ratio", 1.0)
        if vol_ratio >= 1.5:
            score += 10.0
        elif vol_ratio >= 1.0:
            score += 5.0

        # EMA gradient steepness bonus (max 15) — different from alignment
        ema_9 = indicators["ema_9"]
        ema_21 = indicators["ema_21"]
        if ema_21 > 0:
            gradient = (ema_9 - ema_21) / ema_21 * 100
            if gradient > 1.0:      # Strong upward gradient >1%
                score += 15.0
            elif gradient > 0.3:    # Moderate gradient
                score += 8.0

        # Minimum confidence check
        if score < self.config.confidence_threshold:
            return None

        # Calculate position size based on risk
        atr = indicators.get("atr", candle["close"] * 0.02)
        stop_distance = max(atr * 2, candle["close"] * 0.01)
        risk_amount = self.capital * (self.config.risk_per_trade / 100)
        quantity = max(1, int(risk_amount / stop_distance))

        position = SimulatedPosition(
            symbol=symbol,
            timeframe=timeframe,
            direction="LONG",
            pattern_name="backtest_signal",
            entry_price=candle["close"],
            stop_loss=candle["close"] - stop_distance,
            quantity=quantity,
            confidence_score=score,
            entry_time=candle["timestamp"],
        )
        return position

    def _evaluate_exits(
        self, candle: dict[str, Any], symbol: str
    ) -> list[SimulatedPosition]:
        """Check if any open positions should be exited."""
        to_close = []

        for pos in self.positions:
            if pos.symbol != symbol:
                continue

            current_price = candle["close"]

            # Update peak price for trailing stop
            if current_price > pos.peak_price:
                pos.peak_price = current_price

            # Stop loss hit
            if current_price <= pos.stop_loss:
                to_close.append(pos)
                continue

            # Trailing stop (80% of peak profit)
            if pos.peak_price > pos.entry_price:
                profit = pos.peak_price - pos.entry_price
                trailing_stop = pos.peak_price - (profit * 0.20)
                if current_price <= trailing_stop:
                    to_close.append(pos)
                    continue

            # Target: 3x ATR from entry
            atr = self._atr(
                self._price_history.get(symbol, [current_price]), 14,
                highs=self._high_history.get(symbol),
                lows=self._low_history.get(symbol),
            )
            target = pos.entry_price + (atr * 3)
            if current_price >= target and atr > 0:
                to_close.append(pos)

        return to_close

    def _close_position(
        self, pos: SimulatedPosition, exit_price: float, exit_time: datetime,
        exit_reason: str,
    ) -> dict[str, Any]:
        """Close a position and record the trade."""
        pnl = (exit_price - pos.entry_price) * pos.quantity
        pnl_percent = ((exit_price - pos.entry_price) / pos.entry_price) * 100

        self.capital += pnl

        trade = {
            "symbol": pos.symbol,
            "timeframe": pos.timeframe,
            "direction": pos.direction,
            "pattern_name": pos.pattern_name,
            "entry_price": pos.entry_price,
            "exit_price": exit_price,
            "stop_loss": pos.stop_loss,
            "quantity": pos.quantity,
            "confidence_score": pos.confidence_score,
            "entry_time": pos.entry_time,
            "exit_time": exit_time,
            "exit_reason": exit_reason,
            "pnl": round(pnl, 2),
            "pnl_percent": round(pnl_percent, 4),
        }

        self.positions.remove(pos)
        self.closed_trades.append(trade)
        return trade

    def process_candle(
        self, symbol: str, candle: dict[str, Any], timeframe: str = "5M"
    ) -> None:
        """Process a single candle - the core of zero-lookahead simulation.

        This method is called once per candle in chronological order.
        """
        # Update indicators with this candle's data
        indicators = self._update_indicators(symbol, candle)

        # Check exits first (before entries)
        exits = self._evaluate_exits(candle, symbol)
        for pos in exits:
            reason = "stop_loss" if candle["close"] <= pos.stop_loss else "target_or_trailing"
            self._close_position(pos, candle["close"], candle["timestamp"], reason)

        # Check for new entries
        new_pos = self._evaluate_entry(symbol, candle, indicators, timeframe)
        if new_pos:
            self.positions.append(new_pos)

        # Update last known price for this symbol
        self._last_prices[symbol] = candle["close"]

        # Track equity curve — include ALL open positions using last known prices
        unrealized = sum(
            (self._last_prices.get(p.symbol, p.entry_price) - p.entry_price) * p.quantity
            for p in self.positions
        )
        current_equity = self.capital + unrealized
        if current_equity > self.peak_equity:
            self.peak_equity = current_equity
        drawdown = (
            (self.peak_equity - current_equity) / self.peak_equity * 100
            if self.peak_equity > 0 else 0
        )
        if drawdown > self.max_drawdown:
            self.max_drawdown = drawdown

        self.equity_curve.append({
            "timestamp": candle["timestamp"],
            "equity": round(current_equity, 2),
        })

    async def run(
        self,
        historical_data: dict[str, dict[str, list[dict[str, Any]]]],
        primary_timeframe: str = "5M",
    ) -> BacktestResult:
        """Run the backtest on loaded historical data.

        Args:
            historical_data: Dict from load_historical_data() keyed by symbol,
                each containing {"5M": [...], "15M": [...], "1H": [...]}.
            primary_timeframe: Timeframe to iterate candles on.

        Returns:
            BacktestResult with trade statistics.
        """
        # Collect all candles across symbols, sorted by time
        all_candles: list[tuple[str, dict]] = []
        for symbol, timeframes in historical_data.items():
            candles = timeframes.get(primary_timeframe, [])
            for candle in candles:
                all_candles.append((symbol, candle))

        # Sort by timestamp for chronological processing
        all_candles.sort(key=lambda x: x[1]["timestamp"])

        logger.info(
            "Starting backtest: %d candles across %d symbols",
            len(all_candles), len(historical_data),
        )

        # Process each candle sequentially (zero lookahead)
        for symbol, candle in all_candles:
            self.process_candle(symbol, candle, primary_timeframe)

        # Force-close any remaining positions at last price
        for pos in list(self.positions):
            last_candle = all_candles[-1][1] if all_candles else {"close": 0, "timestamp": datetime.now()}
            self._close_position(
                pos, last_candle["close"], last_candle["timestamp"], "backtest_end"
            )

        winning = sum(1 for t in self.closed_trades if t["pnl"] > 0)
        losing = sum(1 for t in self.closed_trades if t["pnl"] <= 0)

        result = BacktestResult(
            job_id=self.config.job_id,
            total_trades=len(self.closed_trades),
            winning_trades=winning,
            losing_trades=losing,
            total_pnl=round(sum(t["pnl"] for t in self.closed_trades), 2),
            max_drawdown=round(self.max_drawdown, 2),
            trades=self.closed_trades,
        )

        logger.info(
            "Backtest complete: %d trades, %d wins, %d losses, P&L=%.2f, MaxDD=%.2f%%",
            result.total_trades, result.winning_trades, result.losing_trades,
            result.total_pnl, result.max_drawdown,
        )
        return result


async def save_backtest_trades(
    db: AsyncSession, job_id: str, trades: list[dict[str, Any]]
) -> None:
    """Save backtest trades to database."""
    for trade in trades:
        bt = BacktestTrade(
            job_id=job_id,
            symbol=trade["symbol"],
            timeframe=trade["timeframe"],
            direction=trade["direction"],
            pattern_name=trade["pattern_name"],
            entry_price=trade["entry_price"],
            exit_price=trade["exit_price"],
            stop_loss=trade["stop_loss"],
            quantity=trade["quantity"],
            confidence_score=trade["confidence_score"],
            entry_time=trade["entry_time"],
            exit_time=trade["exit_time"],
            exit_reason=trade["exit_reason"],
            pnl=trade["pnl"],
            pnl_percent=trade["pnl_percent"],
        )
        db.add(bt)
    await db.commit()
    logger.info("Saved %d backtest trades for job %s", len(trades), job_id)
