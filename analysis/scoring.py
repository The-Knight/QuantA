"""Multi-factor composite scoring and ranking."""

import pandas as pd
import numpy as np
from config import DEFAULT_SCORE_WEIGHTS
from analysis.fundamental import (
    pe_score, pb_score, roe_score,
    revenue_growth_score, profit_growth_score,
)
from analysis.ashare import main_fund_flow_score, turnover_anomaly_score, volume_price_score


def _winsorize_zscore(s: pd.Series) -> pd.Series:
    """Winsorize at 3σ then z-score standardize."""
    s = s.copy()
    mu, sigma = s.mean(), s.std()
    if sigma == 0 or pd.isna(sigma):
        return pd.Series(0, index=s.index)
    s = s.clip(mu - 3 * sigma, mu + 3 * sigma)
    return (s - s.mean()) / s.std()


def compute_factor_scores(
    df_financials: pd.DataFrame,
    df_kline: pd.DataFrame,
    df_flow: pd.DataFrame,
    weights: dict | None = None,
) -> pd.DataFrame:
    """Compute composite score from all available factors.

    Args:
        df_financials: columns [code, pe_ttm, pb, roe, revenue_yoy, net_profit_yoy]
        df_kline: columns [code, date, close, volume, turnover_rate, pct_change]
        df_flow: columns [code, date, main_net_inflow]
        weights: factor weight overrides; defaults to DEFAULT_SCORE_WEIGHTS

    Returns:
        DataFrame with columns: code, pe_score, pb_score, roe_score,
        revenue_growth_score, profit_growth_score, main_fund_flow_score,
        turnover_anomaly_score, volume_price_score, composite_score, rank
    """
    if weights is None:
        weights = DEFAULT_SCORE_WEIGHTS.copy()

    # Latest financials per stock
    if df_financials.empty:
        codes = df_kline["code"].unique() if not df_kline.empty else []
        df_fin = pd.DataFrame({"code": codes})
    else:
        df_fin = (
            df_financials.sort_values("report_date")
            .groupby("code")
            .last()
            .reset_index()
        )

    scores = pd.DataFrame({"code": df_fin["code"]})
    scores = scores.set_index("code")

    # Fundamental scores
    if "pe_ttm" in df_fin.columns:
        scores["pe_score"] = _winsorize_zscore(pe_score(df_fin.set_index("code")["pe_ttm"]))
    else:
        scores["pe_score"] = 0.0
    if "pb" in df_fin.columns:
        scores["pb_score"] = _winsorize_zscore(pb_score(df_fin.set_index("code")["pb"]))
    else:
        scores["pb_score"] = 0.0
    if "roe" in df_fin.columns:
        scores["roe_score"] = _winsorize_zscore(roe_score(df_fin.set_index("code")["roe"]))
    else:
        scores["roe_score"] = 0.0
    if "revenue_yoy" in df_fin.columns:
        scores["revenue_growth_score"] = _winsorize_zscore(
            revenue_growth_score(df_fin.set_index("code")["revenue_yoy"]))
    else:
        scores["revenue_growth_score"] = 0.0
    if "net_profit_yoy" in df_fin.columns:
        scores["profit_growth_score"] = _winsorize_zscore(
            profit_growth_score(df_fin.set_index("code")["net_profit_yoy"]))
    else:
        scores["profit_growth_score"] = 0.0

    # A-share factors
    flow_ranks = main_fund_flow_score(df_flow)
    scores["main_fund_flow_score"] = _winsorize_zscore(flow_ranks.reindex(scores.index))

    to_ranks = turnover_anomaly_score(df_kline)
    scores["turnover_anomaly_score"] = _winsorize_zscore(to_ranks.reindex(scores.index))

    vp_ranks = volume_price_score(df_kline)
    scores["volume_price_score"] = _winsorize_zscore(vp_ranks.reindex(scores.index))

    # Fill NaN with 0
    scores = scores.fillna(0)

    # Weighted composite
    total_weight = 0
    scores["composite_score"] = 0.0
    for col, w in weights.items():
        if col in scores.columns:
            scores["composite_score"] += scores[col] * w
            total_weight += w
    if total_weight > 0:
        scores["composite_score"] /= total_weight

    scores = scores.reset_index()
    scores["rank"] = scores["composite_score"].rank(ascending=False, method="min").astype(int)
    scores = scores.sort_values("rank")
    return scores.reset_index(drop=True)
