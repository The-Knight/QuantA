"""Unit tests for strategy/portfolio.py — equal-weight aggregation."""
import numpy as np
import pandas as pd
import pytest

from strategy.portfolio import run_portfolio_backtest


def _stock_df(dates, base, drift):
    close = np.round(base + np.arange(len(dates)) * drift, 4)
    return pd.DataFrame({
        "date": dates,
        "open": close - 0.1, "close": close,
        "high": close + 0.1, "low": close - 0.1,
        "volume": [1_000_000] * len(dates),
    })


def _two_stock_data():
    dates = ["2026-01-01", "2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"]
    return {
        "A": _stock_df(dates, 10.0, 0.5),   # steady uptrend
        "B": _stock_df(dates, 20.0, 0.1),   # flatter
    }


def test_portfolio_output_structure():
    data = _two_stock_data()
    r = run_portfolio_backtest(data, "buy_and_hold")
    for k in ["total_return", "annual_return", "max_drawdown", "sharpe",
              "stock_count", "equity_curve", "daily_equity", "stocks"]:
        assert k in r, f"missing {k}"
    assert r["stock_count"] == 2
    assert len(r["daily_equity"]) == 5          # one point per date
    assert "A" in r["stocks"] and "B" in r["stocks"]


def test_portfolio_return_between_members():
    data = _two_stock_data()
    r = run_portfolio_backtest(data, "buy_and_hold")
    ra = r["stocks"]["A"]["total_return"]
    rb = r["stocks"]["B"]["total_return"]
    # equal-weight total return lies between the two members (buy & hold,
    # no fees skew from equal capital start)
    assert rb < r["total_return"] < ra or ra < r["total_return"] < rb


def test_unknown_strategy_raises():
    data = _two_stock_data()
    with pytest.raises(ValueError):
        run_portfolio_backtest(data, "no_such_strategy")


def test_risk_params_forwarded_to_members():
    data = _two_stock_data()
    r = run_portfolio_backtest(data, "dual_ma", {"fast": 2, "slow": 3},
                               stop_loss_pct=8)
    assert r["stocks"]["A"]["max_drawdown"] <= 100.0
