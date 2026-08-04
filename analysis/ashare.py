"""A-share specific factors: capital flow, turnover anomaly, limit-up frequency."""

import pandas as pd
import numpy as np


def main_fund_flow_score(df_flow: pd.DataFrame, days: int = 5) -> pd.Series:
    """Rank by cumulative main net inflow over last N days.

    Higher cumulative inflow = higher score: rank(ascending=True, pct=True)
    gives the largest value the largest pct.

    Expects columns: code, date, main_net_inflow.
    Returns Series indexed by code.
    """
    if df_flow.empty:
        return pd.Series(dtype=float)
    df = df_flow.sort_values("date")
    recent = df.groupby("code").tail(days)
    cum = recent.groupby("code")["main_net_inflow"].sum()
    return cum.rank(ascending=True, pct=True)


def turnover_anomaly_score(df_kline: pd.DataFrame,
                           short: int = 3, long: int = 20) -> pd.Series:
    """Turnover ratio: avg(short) / avg(long). Higher = more active recently.

    Expects columns: code, date, turnover_rate.
    Returns Series indexed by code.
    """
    if df_kline.empty:
        return pd.Series(dtype=float)
    df = df_kline.sort_values(["code", "date"])
    grouped = df.groupby("code")["turnover_rate"]
    ma_short = grouped.transform(lambda s: s.rolling(short).mean())
    ma_long = grouped.transform(lambda s: s.rolling(long).mean())
    df["to_ratio"] = ma_short / ma_long.replace(0, np.nan)
    latest = df.groupby("code")["to_ratio"].last()
    return latest.rank(ascending=True, pct=True)


def volume_price_score(df_kline: pd.DataFrame) -> pd.Series:
    """Volume-price agreement: rising price + rising volume = high score.

    Simple metric: pct_change_5d * volume_change_5d.
    """
    if df_kline.empty:
        return pd.Series(dtype=float)
    df = df_kline.sort_values(["code", "date"])
    grouped = df.groupby("code")
    df["price_chg5"] = grouped["close"].pct_change(5)
    df["vol_chg5"] = grouped["volume"].pct_change(5)
    df["vp_raw"] = df["price_chg5"] * df["vol_chg5"]
    latest = df.groupby("code")["vp_raw"].last()
    return latest.rank(ascending=True, pct=True)
