"""Unit tests for analysis/scoring.py — multi-factor composite scoring."""
import pandas as pd
import pytest

from analysis.scoring import compute_factor_scores


def _sample_data():
    # 3 stocks: A cheap+profitable, B expensive+loss-making, C missing data
    df_fin = pd.DataFrame({
        "code": ["000001", "000002", "000003"],
        "report_date": ["2026-03-31"] * 3,
        "pe_ttm": [8.0, 60.0, None],
        "pb": [0.8, 3.0, None],
        "roe": [15.0, 2.0, None],
        "revenue_yoy": [20.0, -5.0, None],
        "net_profit_yoy": [25.0, -10.0, None],
    })
    dates = ["2026-07-27", "2026-07-28", "2026-07-29", "2026-07-30", "2026-07-31"]
    df_kl = pd.DataFrame({
        "code": ["000001"] * 5 + ["000002"] * 5 + ["000003"] * 5,
        "date": dates * 3,
        "close": [10, 10.1, 10.2, 10.3, 10.4] * 3,
        "volume": [1e6] * 15,
        "turnover_rate": [1.0] * 15,
        "pct_change": [0.0] * 15,
    })
    df_fl = pd.DataFrame({
        "code": ["000001"] * 5 + ["000002"] * 5,
        "date": dates * 2,
        "main_net_inflow": [1e7, 2e7, 3e7, 4e7, 5e7,   # A: strong inflow
                            -1e7, -2e7, -3e7, -4e7, -5e7],  # B: outflow
    })
    return df_fin, df_kl, df_fl


def test_scoring_output_columns():
    df_fin, df_kl, df_fl = _sample_data()
    scores = compute_factor_scores(df_fin, df_kl, df_fl)
    for col in ["code", "composite_score", "rank",
                "pe_score", "pb_score", "roe_score", "revenue_growth_score",
                "profit_growth_score", "main_fund_flow_score",
                "turnover_anomaly_score", "volume_price_score"]:
        assert col in scores.columns, f"missing {col}"


def test_better_stock_ranks_first():
    df_fin, df_kl, df_fl = _sample_data()
    scores = compute_factor_scores(df_fin, df_kl, df_fl)
    row_a = scores[scores["code"] == "000001"].iloc[0]
    row_b = scores[scores["code"] == "000002"].iloc[0]
    # A: low PE/PB, high ROE/growth, strong inflow -> higher score & better rank
    assert row_a["composite_score"] > row_b["composite_score"]
    assert row_a["rank"] < row_b["rank"]


def test_missing_data_does_not_crash():
    # Only kline, no financials / no flow -> should still return a table
    df_fin, df_kl, df_fl = _sample_data()
    scores = compute_factor_scores(pd.DataFrame(), df_kl, pd.DataFrame())
    assert not scores.empty
    assert scores["composite_score"].notna().all()


def test_composite_score_is_weighted_mean():
    df_fin, df_kl, df_fl = _sample_data()
    weights = {"pe_score": 2.0, "pb_score": 0.0}
    scores = compute_factor_scores(df_fin, df_kl, df_fl, weights=weights)
    # With only pe active (weight 2, total 2), composite == pe_score
    row = scores[scores["code"] == "000001"].iloc[0]
    assert row["composite_score"] == pytest.approx(row["pe_score"], rel=1e-6)
