"""Lightweight vectorised backtest engine."""

import numpy as np
import pandas as pd
from config import (DEFAULT_COMMISSION, DEFAULT_SLIPPAGE, DEFAULT_STAMP_TAX,
                    DEFAULT_MIN_COMMISSION, DEFAULT_TRANSFER_FEE)


def run_backtest(
    df: pd.DataFrame,
    signals: pd.Series,
    initial_capital: float = 1_000_000,
    commission: float = DEFAULT_COMMISSION,
    slippage: float = DEFAULT_SLIPPAGE,
    trade_on: str = "next_open",
    stop_loss_pct: float | None = None,
    take_profit_pct: float | None = None,
    trailing_stop_pct: float | None = None,
    stamp_tax: float = DEFAULT_STAMP_TAX,
    min_commission: float = DEFAULT_MIN_COMMISSION,
    transfer_fee: float = DEFAULT_TRANSFER_FEE,
    return_daily: bool = False,
) -> dict:
    """Run a backtest on a single stock.

    Args:
        df: DataFrame with columns [date, open, close, high, low, volume]
        signals: Series aligned to df index; 1 = buy, -1 = sell, 0 = hold
        initial_capital: starting cash
        commission: per-trade commission rate (a minimum of
            `min_commission` CNY applies per side)
        slippage: per-trade slippage rate
        trade_on: "next_open" (default) executes on the day AFTER the
            signal at the OPEN price — the earliest a real trader can act
            after a signal computed from the close. "close" keeps the old
            (optimistic) same-day close execution for comparison.
        stop_loss_pct: percent drawdown from entry that force-sells
            (e.g. 8 = sell when price <= entry*(1-0.08)). None disables.
        take_profit_pct: percent gain from entry that force-sells
            (e.g. 20 = sell when price >= entry*(1+0.20)). None disables.
        trailing_stop_pct: sell when close falls this % below the highest
            close since entry (moving stop). None disables.
        stamp_tax: sell-side stamp duty rate (A-share 0.05% = 0.0005)
        min_commission: minimum commission per trade side (CNY, usually 5)
        transfer_fee: both-side transfer fee (A-share 0.001% = 0.00001)
        return_daily: if True, also return the full (un-downsampled) daily
            equity series under key "daily_equity" — used by the portfolio
            backtest to aggregate per-stock daily returns.
        Risk exits are checked BEFORE strategy signals; a stop-loss hit on
        the same day as a take-profit hit wins. Each SELL records its
        trigger in the "reason" field.

    Returns:
        dict with equity_curve, trades, and performance metrics
    """
    df = df.copy().reset_index(drop=True)
    signals = signals.reindex(df.index).fillna(0).astype(int)

    if trade_on == "next_open":
        # Signal decided at T's close -> execute at T+1's open
        signals = signals.shift(1).fillna(0).astype(int)
        exec_col = "open"
    else:
        exec_col = "close"

    cash = initial_capital
    shares = 0
    equity = []
    trades = []
    entry_price = 0.0
    max_price = 0.0

    def _record_sell(date, sell_price, reason):
        nonlocal cash, shares, entry_price, max_price
        sell_amount = shares * sell_price
        fee = max(sell_amount * commission, min_commission)
        stamp = sell_amount * stamp_tax
        transfer = sell_amount * transfer_fee
        cash += sell_amount - fee - stamp - transfer
        pnl = (sell_price - entry_price) / entry_price * 100
        trades.append({"date": date, "action": "SELL",
                       "price": round(sell_price, 2), "shares": shares,
                       "pnl_pct": round(pnl, 2), "reason": reason})
        shares = 0
        entry_price = 0.0
        max_price = 0.0

    for i in range(len(df)):
        close = df.loc[i, "close"]
        raw_px = df.loc[i, exec_col]
        # Invalid execution price (e.g. suspension day: NaN / 0) -> skip
        # trading but keep marking to market at close.
        valid = raw_px is not None and not (
            isinstance(raw_px, float) and (raw_px != raw_px or raw_px <= 0)
        ) and not (isinstance(raw_px, int) and raw_px <= 0)
        if not valid:
            equity.append(cash + shares * close)
            continue
        price = float(raw_px)
        sig = signals.iloc[i]
        date = df.loc[i, "date"]

        # ---- risk exits (priority over strategy signals) ----
        exit_reason = None
        exit_price = None
        if shares > 0:
            if close > max_price:
                max_price = close
            if stop_loss_pct is not None:
                stop_px = entry_price * (1 - stop_loss_pct / 100)
                low = df.loc[i, "low"]
                if low is not None and not (isinstance(low, float) and low != low) and low <= stop_px:
                    exit_reason, exit_price = "stop_loss", stop_px
            if exit_reason is None and take_profit_pct is not None:
                tp_px = entry_price * (1 + take_profit_pct / 100)
                high = df.loc[i, "high"]
                if high is not None and not (isinstance(high, float) and high != high) and high >= tp_px:
                    exit_reason, exit_price = "take_profit", tp_px
            if exit_reason is None and trailing_stop_pct is not None:
                if close <= max_price * (1 - trailing_stop_pct / 100):
                    exit_reason, exit_price = "trailing", close

        if exit_reason is not None:
            _record_sell(date, exit_price * (1 - slippage), exit_reason)
            equity.append(cash)
            continue

        if sig == 1 and shares == 0:
            buy_price = price * (1 + slippage)
            per_share_cost = buy_price * (1 + commission + transfer_fee)
            shares = int(cash / per_share_cost)
            if shares > 0:
                buy_amount = shares * buy_price
                fee = max(buy_amount * commission, min_commission)
                transfer = buy_amount * transfer_fee
                cash -= buy_amount + fee + transfer
                entry_price = buy_price
                max_price = close
                trades.append({"date": date, "action": "BUY",
                               "price": round(buy_price, 2), "shares": shares})

        elif sig == -1 and shares > 0:
            _record_sell(date, price * (1 - slippage), "signal")

        equity.append(cash + shares * close)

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

    result = {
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
    if return_daily:
        result["daily_equity"] = [
            {"date": df.loc[i, "date"], "value": round(v, 2)}
            for i, v in enumerate(equity)
        ]
    return result
