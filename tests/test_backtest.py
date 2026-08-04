"""Unit tests for strategy/backtest.py — execution timing, risk exits,
and fee accounting. Key assertions reuse values verified during P1."""
import numpy as np
import pandas as pd
import pytest

from strategy.backtest import run_backtest


def _df(dates, open_, close, high=None, low=None, volume=None):
    return pd.DataFrame({
        "date": dates,
        "open": open_, "close": close,
        "high": high if high is not None else close,
        "low": low if low is not None else close,
        "volume": volume if volume is not None else [1_000_000] * len(dates),
    })


# ---------- execution timing ----------

def test_next_open_executes_on_next_day():
    dates = ["2026-01-01", "2026-01-02", "2026-01-05", "2026-01-06"]
    df = _df(dates, [10.0, 11.0, 12.0, 13.0], [10.0, 11.0, 12.0, 13.0])
    sig = pd.Series([1, 0, -1, 0])  # buy on day0, sell signal day2
    r = run_backtest(df, sig, trade_on="next_open")
    buy = next(t for t in r["trades"] if t["action"] == "BUY")
    sell = next(t for t in r["trades"] if t["action"] == "SELL")
    # buy executes at day1's open (11.0 * 1.001), not day0
    assert buy["date"] == "2026-01-02"
    assert buy["price"] == pytest.approx(11.0 * 1.001, rel=1e-3)
    # sell signal on day2 -> executes day3 open
    assert sell["date"] == "2026-01-06"
    assert sell["price"] == pytest.approx(13.0 * 0.999, rel=1e-3)


def test_close_mode_preserves_old_behavior():
    dates = ["2026-01-01", "2026-01-02"]
    df = _df(dates, [10.0, 10.5], [10.0, 10.5])
    sig = pd.Series([1, -1])
    r = run_backtest(df, sig, trade_on="close")
    buy = r["trades"][0]
    assert buy["date"] == "2026-01-01"  # same-day execution


# ---------- risk exits ----------

def test_stop_loss_triggers_at_expected_price():
    # Buy at 10 (open 10 * 1.001), then price crashes below -8%
    dates = ["2026-01-01", "2026-01-02", "2026-01-05"]
    df = _df(dates, [10.0, 9.2, 9.0], [10.0, 9.2, 9.0],
             high=[10.0, 9.2, 9.0], low=[10.0, 9.0, 8.9])
    sig = pd.Series([1, 0, 0])
    r = run_backtest(df, sig, trade_on="close", stop_loss_pct=8)
    sells = [t for t in r["trades"] if t["action"] == "SELL"]
    assert len(sells) == 1
    assert sells[0]["reason"] == "stop_loss"
    # entry = 10 * 1.001; stop price = entry * 0.92; sell at stop*(1-0.001)
    entry = 10.0 * 1.001
    expected = entry * 0.92 * 0.999
    assert sells[0]["price"] == pytest.approx(expected, rel=1e-3)
    assert sells[0]["pnl_pct"] == pytest.approx((expected - entry) / entry * 100, rel=1e-3)


def test_take_profit_triggers():
    dates = ["2026-01-01", "2026-01-02", "2026-01-05"]
    df = _df(dates, [10.0, 11.0, 12.0], [10.0, 11.0, 12.0],
             high=[10.0, 12.6, 12.0], low=[10.0, 10.9, 12.0])
    sig = pd.Series([1, 0, 0])
    r = run_backtest(df, sig, trade_on="close", take_profit_pct=20)
    sells = [t for t in r["trades"] if t["action"] == "SELL"]
    assert len(sells) == 1
    assert sells[0]["reason"] == "take_profit"


def test_trailing_stop_triggers_after_drawdown_from_peak():
    dates = ["2026-01-01", "2026-01-02", "2026-01-05", "2026-01-06"]
    # peak close 12 -> trailing 15% sells when close <= 12*0.85 = 10.2
    df = _df(dates, [10.0, 11.0, 12.0, 10.1], [10.0, 11.0, 12.0, 10.1])
    sig = pd.Series([1, 0, 0, 0])
    r = run_backtest(df, sig, trade_on="close", trailing_stop_pct=15)
    sells = [t for t in r["trades"] if t["action"] == "SELL"]
    assert len(sells) == 1
    assert sells[0]["reason"] == "trailing"


def test_risk_exit_has_priority_over_signal():
    # Same day has a sell signal AND a stop-loss hit -> stop wins
    dates = ["2026-01-01", "2026-01-02"]
    df = _df(dates, [10.0, 9.0], [10.0, 9.0], high=[10.0, 9.1], low=[10.0, 8.9])
    sig = pd.Series([1, -1])
    r = run_backtest(df, sig, trade_on="close", stop_loss_pct=8)
    sell = next(t for t in r["trades"] if t["action"] == "SELL")
    assert sell["reason"] == "stop_loss"


# ---------- fees (values verified in P1-3) ----------

def test_fee_accounting_precise():
    df = _df(["2026-01-01", "2026-01-02"], [10.0, 10.5], [10.0, 10.5])
    sig = pd.Series([1, -1])
    r = run_backtest(df, sig, initial_capital=20000, trade_on="close",
                     stamp_tax=0.0005, min_commission=5.0, transfer_fee=0.00001)
    buy, sell = r["trades"][0], r["trades"][1]
    buy_amt = buy["shares"] * buy["price"]
    sell_amt = sell["shares"] * sell["price"]
    cash_final = (20000 - buy_amt - max(buy_amt * 0.0003, 5.0) - buy_amt * 0.00001
                  + sell_amt - max(sell_amt * 0.0003, 5.0)
                  - sell_amt * 0.0005 - sell_amt * 0.00001)
    assert abs(cash_final - r["equity_curve"][-1]["value"]) < 1.0


def test_min_commission_floor_applies():
    df = _df(["2026-01-01", "2026-01-02"], [10.0, 10.5], [10.0, 10.5])
    sig = pd.Series([1, 0])
    r = run_backtest(df, sig, initial_capital=12000, trade_on="close",
                     min_commission=5.0, return_daily=True)
    buy = r["trades"][0]
    amt = buy["shares"] * buy["price"]
    assert amt * 0.0003 < 5.0          # proportional fee below floor
    # first day equity = cash after buy + holdings marked at close(10.0)
    cash_after = 12000 - amt - 5.0 - amt * 0.00001
    expected = cash_after + buy["shares"] * 10.0
    assert abs(expected - r["daily_equity"][0]["value"]) < 1.0


# ---------- metrics sanity ----------

def test_metrics_fields_present():
    df = _df(["2026-01-01", "2026-01-02", "2026-01-05"], [10.0, 11.0, 12.0], [10.0, 11.0, 12.0])
    sig = pd.Series([1, 0, -1])
    r = run_backtest(df, sig, trade_on="close")
    for k in ["total_return", "annual_return", "max_drawdown", "sharpe",
              "win_rate", "trade_count", "profit_loss_ratio", "equity_curve", "trades"]:
        assert k in r
    assert r["max_drawdown"] >= 0
