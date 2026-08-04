"""Equal-weight portfolio backtest built on the single-stock engine.

For every stock we run the (risk-aware, cost-aware) single-stock backtest
and collect its full daily equity series. The portfolio's daily return is
the equal-weight mean of the members' daily returns (members without a
quote on a given date contribute 0, i.e. treated as flat/cash), and the
portfolio equity curve is built by compounding.

Usage (from the web layer or scripts):
    from strategy.portfolio import run_portfolio_backtest
    result = run_portfolio_backtest(data, "dual_ma", {"fast": 5, "slow": 20})
"""

import numpy as np
import pandas as pd

from strategy.backtest import run_backtest
from strategy.presets import get_strategy


def run_portfolio_backtest(
    data: dict[str, pd.DataFrame],
    strategy_name: str,
    params: dict | None = None,
    initial_capital: float = 1_000_000,
    **bt_kwargs,
) -> dict:
    """Run an equal-weight portfolio backtest.

    Args:
        data: mapping {code: DataFrame[date, open, close, high, low, volume]}
        strategy_name: strategy key from strategy.presets
        params: strategy kwargs
        initial_capital: portfolio starting capital
        **bt_kwargs: forwarded to run_backtest (trade_on, stop_loss_pct,
            take_profit_pct, trailing_stop_pct, stamp_tax, min_commission,
            transfer_fee, slippage, commission)

    Returns:
        dict with:
            total_return / annual_return / max_drawdown / sharpe
            equity_curve: portfolio net-value curve (downsampled for charts)
            daily_equity: full daily portfolio values
            stocks: per-stock performance summary for comparison
    """
    params = params or {}
    strategy_fn = get_strategy(strategy_name)
    if strategy_fn is None:
        raise ValueError(f"unknown strategy: {strategy_name}")

    # 1) Per-stock backtests -> daily equity series
    daily_series: dict[str, pd.DataFrame] = {}   # code -> DataFrame[date, value]
    stock_perf: dict[str, dict] = {}
    for code, df in data.items():
        df = df.copy().reset_index(drop=True)
        if df.empty:
            continue
        signals = strategy_fn(df, **params)
        res = run_backtest(df, signals, initial_capital=initial_capital,
                           return_daily=True, **bt_kwargs)
        de = pd.DataFrame(res["daily_equity"])
        de["date"] = pd.to_datetime(de["date"])
        daily_series[code] = de.set_index("date")["value"]
        stock_perf[code] = {
            "total_return": res["total_return"],
            "max_drawdown": res["max_drawdown"],
            "sharpe": res["sharpe"],
            "win_rate": res["win_rate"],
            "trade_count": res["trade_count"],
        }

    if not daily_series:
        return {"error": "no data"}

    # 2) Align on the union of trading dates
    all_dates = sorted(set().union(*[s.index for s in daily_series.values()]))
    idx = pd.to_datetime(all_dates)
    equity_matrix = pd.DataFrame(index=idx)
    for code, s in daily_series.items():
        # forward-fill? No: missing date = flat (0 return), keep NaN to mark
        equity_matrix[code] = s.reindex(idx)

    # 3) Daily returns per stock, then equal-weight mean
    ret_matrix = equity_matrix.pct_change(fill_method=None)
    ret_matrix = ret_matrix.replace([np.inf, -np.inf], np.nan)
    # first day has NaN -> 0; missing quotes -> 0 (flat)
    ret_matrix = ret_matrix.fillna(0.0)
    port_ret = ret_matrix.mean(axis=1)

    # 4) Compound portfolio equity
    port_value = initial_capital * np.cumprod(1 + port_ret.to_numpy())
    daily = pd.Series(port_value, index=idx)

    # 5) Metrics (same formulas as single-stock engine)
    equity_arr = daily.to_numpy()
    total_return = (equity_arr[-1] / initial_capital - 1) * 100
    days = len(equity_arr)
    annual_return = ((equity_arr[-1] / initial_capital) ** (252 / max(days, 1)) - 1) * 100
    peak = np.maximum.accumulate(equity_arr)
    drawdown = (peak - equity_arr) / peak * 100
    max_drawdown = drawdown.max()
    daily_ret = np.diff(equity_arr) / equity_arr[:-1]
    sharpe = (daily_ret.mean() / daily_ret.std()) * np.sqrt(252) if len(daily_ret) > 1 and daily_ret.std() > 0 else 0.0

    # 6) Chart curve (downsampled) + full daily
    dates_list = [d.strftime("%Y-%m-%d") for d in daily.index]
    curve = [
        {"date": dates_list[i], "value": round(v, 2)}
        for i, v in enumerate(equity_arr)
        if i % 5 == 0 or i == len(equity_arr) - 1
    ]
    daily_equity = [
        {"date": dates_list[i], "value": round(v, 2)}
        for i, v in enumerate(equity_arr)
    ]

    return {
        "total_return": round(total_return, 2),
        "annual_return": round(annual_return, 2),
        "max_drawdown": round(max_drawdown, 2),
        "sharpe": round(sharpe, 3),
        "stock_count": len(stock_perf),
        "equity_curve": curve,
        "daily_equity": daily_equity,
        "stocks": stock_perf,
    }
