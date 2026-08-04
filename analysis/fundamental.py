"""Fundamental factor calculations."""

import pandas as pd
import numpy as np


def pe_score(series: pd.Series) -> pd.Series:
    """Lower PE = higher score (rank). Negative PE excluded."""
    s = series.copy()
    s[s <= 0] = np.nan
    # ascending=False: smallest PE gets the largest pct-rank (= highest score)
    return s.rank(ascending=False, pct=True)


def pb_score(series: pd.Series) -> pd.Series:
    """Lower PB = higher score."""
    s = series.copy()
    s[s <= 0] = np.nan
    return s.rank(ascending=False, pct=True)


def roe_score(series: pd.Series) -> pd.Series:
    """Higher ROE = higher score.

    Note: rank(ascending=True, pct=True) gives the LARGEST value the
    largest pct (rank=n -> pct=1.0). ascending=False would invert it.
    """
    return series.rank(ascending=True, pct=True)


def revenue_growth_score(series: pd.Series) -> pd.Series:
    """Higher revenue YoY growth = higher score."""
    return series.rank(ascending=True, pct=True)


def profit_growth_score(series: pd.Series) -> pd.Series:
    """Higher net profit YoY growth = higher score."""
    return series.rank(ascending=True, pct=True)


def gross_margin_score(series: pd.Series) -> pd.Series:
    """Higher gross margin = higher score."""
    return series.rank(ascending=True, pct=True)


def calc_dynamic_pe_pb(
    df_kline: pd.DataFrame,
    df_financials: pd.DataFrame,
) -> pd.DataFrame:
    """Merge daily kline with latest financials and compute dynamic PE / PB.

    Dynamic PE = close / eps_ttm, where eps_ttm is the latest reported
    trailing-twelve-month earnings per share.
    Dynamic PB = close / bps, where bps is the latest book value per share.

    Parameters
    ----------
    df_kline : pd.DataFrame
        Must contain columns [code, date, close].
        One row per stock per trading day (e.g. from daily_kline table).
    df_financials : pd.DataFrame
        Must contain columns [code, report_date, eps, bps].
        One row per stock per reporting period (e.g. from financials table).

    Returns
    -------
    pd.DataFrame
        Input df_kline with two additional columns:
        - dynamic_pe : float (NaN when eps is None, <= 0, or missing)
        - dynamic_pb : float (NaN when bps is None, <= 0, or missing)
        Row count unchanged; stocks without financials get NaN.
    """
    required_kline = {"code", "date", "close"}
    required_fin = {"code", "report_date", "eps", "bps"}
    if not required_kline.issubset(df_kline.columns):
        raise ValueError(
            f"df_kline missing columns: {required_kline - set(df_kline.columns)}"
        )
    if not required_fin.issubset(df_financials.columns):
        raise ValueError(
            f"df_financials missing columns: {required_fin - set(df_financials.columns)}"
        )

    # 1) Take the most recent financial report per stock
    latest_fin = (
        df_financials.sort_values("report_date")
        .groupby("code", as_index=False)
        .last()
    )

    # 2) Left-merge latest eps/bps onto every kline row (broadcast by code)
    merged = df_kline.merge(
        latest_fin[["code", "eps", "bps"]],
        on="code",
        how="left",
    )

    # 3) Vectorised PE / PB calculation
    #    eps <= 0 → negative earnings → PE undefined → NaN
    #    bps <= 0 → negative equity → PB undefined → NaN
    merged["dynamic_pe"] = np.where(
        merged["eps"].notna() & (merged["eps"] > 0),
        merged["close"] / merged["eps"],
        np.nan,
    )
    merged["dynamic_pb"] = np.where(
        merged["bps"].notna() & (merged["bps"] > 0),
        merged["close"] / merged["bps"],
        np.nan,
    )

    return merged
