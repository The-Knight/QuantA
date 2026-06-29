"""Lightweight vectorised backtest engine."""

import numpy as np
import pandas as pd
from config import DEFAULT_COMMISSION, DEFAULT_SLIPPAGE


def run_backtest(
    df: pd.DataFrame,
    signals: pd.Series,
    initial_capital: float = 1_000_000,
    commission: float = DEFAULT_COMMISSION,
    slippage: float = DEFAULT_SLIPPAGE,
) -> dict:
    """Run a backtest on a single stock.

    Args:
        df: DataFrame with columns [date, open, close, high, low, volume]
        signals: Series aligned to df index; 1 = buy, -1 = sell, 0 = hold
        initial_capital: starting cash
        commission: per-trade commission rate
        slippage: per-trade slippage rate

    Returns:
        dict with equity_curve, trades, and performance metrics
    """
    df = df.copy().reset_index(drop=True)
    signals = signals.reindex(df.index).fillna(0).astype(int)

    cash = initial_capital
    shares = 0
    equity = []
    trades = []
    entry_price = 0.0

    for i in range(len(df)):
        price = df.loc[i, "close"]
        sig = signals.iloc[i]
        date = df.loc[i, "date"]

        if sig == 1 and shares == 0:
            # Buy at next day open (approximate with close for simplicity)
            buy_price = price * (1 + slippage)
            cost = buy_price * (1 + commission)
            shares = int(cash / cost)
            if shares > 0:
                cash -= shares * buy_price * (1 + commission)
                entry_price = buy_price
                trades.append({"date": date, "action": "BUY",
                               "price": round(buy_price, 2), "shares": shares})

        elif sig == -1 and shares > 0:
            # Sell
            sell_price = price * (1 - slippage)
            cash += shares * sell_price * (1 - commission)
            pnl = (sell_price - entry_price) / entry_price * 100
            trades.append({"date": date, "action": "SELL",
                           "price": round(sell_price, 2), "shares": shares,
                           "pnl_pct": round(pnl, 2)})
            shares = 0

        equity.append(cash + shares * price)

    # Performance metrics
    equity_arr = np.array(equity)
    total_return = (equity_arr[-1] / initial_capital - 1) * 100
    days = len(equity_arr)
    annual_return = ((equity_arr[-1] / initial_capital) ** (252 / max(days, 1)) - 1) * 100

    # Max drawdown
    peak = np.maximum.accumulate(equity_arr)
    drawdown = (peak - equity_arr) / peak * 100
    max_drawdown = drawdown.max()

    # Sharpe ratio (daily returns → annualized)
    daily_ret = np.diff(equity_arr) / equity_arr[:-1]
    if len(daily_ret) > 1 and daily_ret.std() > 0:
        sharpe = (daily_ret.mean() / daily_ret.std()) * np.sqrt(252)
    else:
        sharpe = 0.0

    # Win rate
    sell_trades = [t for t in trades if t["action"] == "SELL"]
    wins = [t for t in sell_trades if t.get("pnl_pct", 0) > 0]
    win_rate = len(wins) / len(sell_trades) * 100 if sell_trades else 0.0

    # Profit/loss ratio
    avg_win = np.mean([t["pnl_pct"] for t in wins]) if wins else 0
    losses = [t for t in sell_trades if t.get("pnl_pct", 0) <= 0]
    avg_loss = abs(np.mean([t["pnl_pct"] for t in losses])) if losses else 1
    profit_loss_ratio = avg_win / avg_loss if avg_loss > 0 else 0

    # Equity curve for charting
    curve = []
    for i, v in enumerate(equity):
        if i % 5 == 0 or i == len(equity) - 1:  # downsample
            curve.append({"date": df.loc[i, "date"], "value": round(v, 2)})

    return {
        "total_return": total_return,
        "annual_return": annual_return,
        "max_drawdown": max_drawdown,
        "sharpe": sharpe,
        "win_rate": win_rate,
        "trade_count": len(trades),
        "profit_loss_ratio": profit_loss_ratio,
        "equity_curve": curve,
        "trades": trades,
    }
