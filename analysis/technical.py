"""Technical indicators — pure pandas/numpy, no TA-Lib dependency."""

import numpy as np
import pandas as pd


def calc_sma(df: pd.DataFrame, periods: list[int] | None = None) -> pd.DataFrame:
    """Add SMA columns (ma5, ma10, …)."""
    if periods is None:
        periods = [5, 10, 20, 60, 120, 250]
    out = df.copy()
    for n in periods:
        out[f"ma{n}"] = out["close"].rolling(n).mean()
    return out


def calc_ema(df: pd.DataFrame, periods: list[int] | None = None) -> pd.DataFrame:
    """Add EMA columns."""
    if periods is None:
        periods = [12, 26]
    out = df.copy()
    for n in periods:
        out[f"ema{n}"] = out["close"].ewm(span=n, adjust=False).mean()
    return out


def calc_macd(df: pd.DataFrame, fast: int = 12, slow: int = 26,
              signal: int = 9) -> pd.DataFrame:
    """Add DIF / DEA / MACD histogram columns."""
    out = df.copy()
    ema_fast = out["close"].ewm(span=fast, adjust=False).mean()
    ema_slow = out["close"].ewm(span=slow, adjust=False).mean()
    out["dif"] = ema_fast - ema_slow
    out["dea"] = out["dif"].ewm(span=signal, adjust=False).mean()
    out["macd"] = 2 * (out["dif"] - out["dea"])
    return out


def calc_rsi(df: pd.DataFrame, periods: list[int] | None = None) -> pd.DataFrame:
    """Add RSI columns."""
    if periods is None:
        periods = [6, 12, 24]
    out = df.copy()
    delta = out["close"].diff()
    for n in periods:
        gain = delta.clip(lower=0).rolling(n).mean()
        loss = (-delta.clip(upper=0)).rolling(n).mean()
        rs = gain / loss.replace(0, np.nan)
        out[f"rsi{n}"] = 100 - 100 / (1 + rs)
    return out


def calc_kdj(df: pd.DataFrame, n: int = 9, m1: int = 3,
             m2: int = 3) -> pd.DataFrame:
    """Add K / D / J columns."""
    out = df.copy()
    low_n = out["low"].rolling(n).min()
    high_n = out["high"].rolling(n).max()
    rsv = (out["close"] - low_n) / (high_n - low_n).replace(0, np.nan) * 100
    out["k"] = rsv.ewm(com=m1 - 1, adjust=False).mean()
    out["d"] = out["k"].ewm(com=m2 - 1, adjust=False).mean()
    out["j"] = 3 * out["k"] - 2 * out["d"]
    return out


def calc_bollinger(df: pd.DataFrame, n: int = 20,
                   k: float = 2.0) -> pd.DataFrame:
    """Add Bollinger Bands: boll_mid, boll_upper, boll_lower."""
    out = df.copy()
    out["boll_mid"] = out["close"].rolling(n).mean()
    std = out["close"].rolling(n).std()
    out["boll_upper"] = out["boll_mid"] + k * std
    out["boll_lower"] = out["boll_mid"] - k * std
    return out


def calc_volume_ma(df: pd.DataFrame, periods: list[int] | None = None) -> pd.DataFrame:
    """Add volume moving averages and volume ratio."""
    if periods is None:
        periods = [5, 10]
    out = df.copy()
    for n in periods:
        out[f"vol_ma{n}"] = out["volume"].rolling(n).mean()
    if 5 in periods:
        out["volume_ratio"] = out["volume"] / out["vol_ma5"].replace(0, np.nan)
    return out


def calc_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Apply all technical indicators at once."""
    out = calc_sma(df)
    out = calc_ema(out)
    out = calc_macd(out)
    out = calc_rsi(out)
    out = calc_kdj(out)
    out = calc_bollinger(out)
    out = calc_volume_ma(out)
    return out
