"""Unit tests for analysis/technical.py — pure pandas indicator math.

Expected values are computed independently with pandas in the tests so a
regression in the indicator implementation will be caught.
"""
import numpy as np
import pandas as pd
import pytest

from analysis.technical import (
    calc_sma, calc_ema, calc_macd, calc_rsi, calc_kdj,
    calc_bollinger, calc_volume_ma, calc_all_indicators,
)


@pytest.fixture
def df():
    # Deterministic 40-day OHLCV series
    n = 40
    close = np.round(np.linspace(10.0, 20.0, n) + np.sin(np.arange(n)) * 0.5, 4)
    open_ = np.round(close - 0.2, 4)
    high = np.round(close + 0.5, 4)
    low = np.round(close - 0.5, 4)
    volume = np.full(n, 1_000_000.0)
    return pd.DataFrame({
        "date": pd.date_range("2026-01-01", periods=n, freq="B").strftime("%Y-%m-%d"),
        "open": open_, "close": close, "high": high, "low": low, "volume": volume,
    })


def test_calc_sma_matches_pandas(df):
    out = calc_sma(df, periods=[5, 20])
    assert "ma5" in out.columns and "ma20" in out.columns
    pd.testing.assert_series_equal(
        out["ma5"].dropna(),
        df["close"].rolling(5).mean().dropna(),
        check_names=False,
    )


def test_calc_ema_matches_pandas(df):
    out = calc_ema(df, periods=[12, 26])
    pd.testing.assert_series_equal(
        out["ema12"].dropna(),
        df["close"].ewm(span=12, adjust=False).mean().dropna(),
        check_names=False,
    )


def test_macd_dif_equals_ema12_minus_ema26(df):
    out = calc_macd(df)
    ema12 = df["close"].ewm(span=12, adjust=False).mean()
    ema26 = df["close"].ewm(span=26, adjust=False).mean()
    pd.testing.assert_series_equal(
        out["dif"].dropna(), (ema12 - ema26).dropna(), check_names=False
    )
    # MACD histogram = 2 * (DIF - DEA)
    pd.testing.assert_series_equal(
        out["macd"].dropna(),
        (2 * (out["dif"] - out["dea"])).dropna(),
        check_names=False,
    )


def test_rsi_in_0_100_range(df):
    out = calc_rsi(df, periods=[6, 12])
    for col in ["rsi6", "rsi12"]:
        vals = out[col].dropna()
        assert vals.between(0, 100).all(), f"{col} outside [0,100]"
    assert out["rsi6"].iloc[-1] == pytest.approx(100 - 100 / (1 + _manual_rs(df, 6)), rel=1e-6)


def _manual_rs(df, n):
    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(n).mean().iloc[-1]
    loss = (-delta.clip(upper=0)).rolling(n).mean().iloc[-1]
    return gain / loss if loss else np.nan


def test_kdj_values_in_range(df):
    out = calc_kdj(df)
    for col in ["k", "d", "j"]:
        assert out[col].notna().any()
    # J can exceed [0,100]; K/D must stay within
    assert out["k"].dropna().between(0, 100).all()
    assert out["d"].dropna().between(0, 100).all()


def test_bollinger_band_mid_is_sma20(df):
    out = calc_bollinger(df, n=20, k=2.0)
    pd.testing.assert_series_equal(
        out["boll_mid"].dropna(),
        df["close"].rolling(20).mean().dropna(),
        check_names=False,
    )


def test_volume_ratio(df):
    out = calc_volume_ma(df, periods=[5])
    # constant volume -> ratio = 1 everywhere
    assert np.allclose(out["volume_ratio"].dropna(), 1.0)


def test_calc_all_indicators_adds_columns(df):
    out = calc_all_indicators(df)
    for col in ["ma5", "ma20", "ema12", "dif", "dea", "macd", "rsi6", "k", "d", "j",
                "boll_upper", "boll_mid", "boll_lower", "vol_ma5", "volume_ratio"]:
        assert col in out.columns, f"missing {col}"
