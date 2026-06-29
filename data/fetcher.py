"""AKShare data fetching wrappers with unified column names."""

import time
import os
import akshare as ak
import pandas as pd
from config import FETCH_DELAY

# Disable system proxy for all requests
os.environ.pop("HTTP_PROXY", None)
os.environ.pop("HTTPS_PROXY", None)
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)
os.environ["NO_PROXY"] = "*"


def _sleep():
    time.sleep(FETCH_DELAY)


def fetch_stock_list() -> pd.DataFrame:
    """Return all A-share stocks with columns: code, name, market."""
    df = ak.stock_zh_a_spot_em()
    df = df.rename(columns={"代码": "code", "名称": "name"})
    df["code"] = df["code"].astype(str).str.zfill(6)
    # Derive market from code prefix
    def _market(code):
        if code.startswith(("60", "68")):
            return "sh"
        elif code.startswith(("00", "30")):
            return "sz"
        else:
            return "bj"
    df["market"] = df["code"].apply(_market)
    _sleep()
    return df[["code", "name", "market"]]


def fetch_kline(code: str, start_date: str = "19700101",
                end_date: str = "20500101", adjust: str = "qfq") -> pd.DataFrame:
    """Fetch daily kline for a stock. Returns standardized columns."""
    df = ak.stock_zh_a_hist(symbol=code, period="daily",
                            start_date=start_date, end_date=end_date,
                            adjust=adjust)
    if df.empty:
        return df
    col_map = {
        "日期": "date", "开盘": "open", "收盘": "close",
        "最高": "high", "最低": "low", "成交量": "volume",
        "成交额": "amount", "换手率": "turnover_rate",
        "振幅": "amplitude", "涨跌幅": "pct_change",
    }
    df = df.rename(columns=col_map)
    df["code"] = code
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    _sleep()
    return df[["code", "date", "open", "high", "low", "close",
               "volume", "amount", "turnover_rate", "amplitude", "pct_change"]]


def fetch_capital_flow(code: str, market: str = "sz") -> pd.DataFrame:
    """Fetch individual stock capital flow."""
    try:
        df = ak.stock_individual_fund_flow(stock=code, market=market)
    except Exception:
        return pd.DataFrame()
    if df.empty:
        return df
    col_map = {
        "日期": "date",
        "主力净流入-净额": "main_net_inflow",
        "超大单净流入-净额": "super_large_inflow",
        "大单净流入-净额": "large_inflow",
        "中单净流入-净额": "medium_inflow",
        "小单净流入-净额": "small_inflow",
    }
    df = df.rename(columns=col_map)
    df["code"] = code
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    keep = ["code", "date", "main_net_inflow", "super_large_inflow",
            "large_inflow", "medium_inflow", "small_inflow"]
    keep = [c for c in keep if c in df.columns]
    _sleep()
    return df[keep]


def fetch_zt_pool(date_str: str) -> pd.DataFrame:
    """Fetch limit-up pool for a given date (YYYYMMDD)."""
    try:
        df = ak.stock_zt_pool_em(date=date_str)
    except Exception:
        return pd.DataFrame()
    _sleep()
    return df


def fetch_north_fund() -> pd.DataFrame:
    """Fetch northbound capital flow history."""
    try:
        df = ak.stock_hsgt_hist_em(symbol="北向资金")
    except Exception:
        return pd.DataFrame()
    _sleep()
    return df


def fetch_market_pe() -> pd.DataFrame:
    """Fetch full market TTM PE."""
    df = ak.stock_a_ttm_lyr()
    _sleep()
    return df


def fetch_market_pb() -> pd.DataFrame:
    """Fetch full market PB."""
    df = ak.stock_a_all_pb()
    _sleep()
    return df


def fetch_industry_list() -> pd.DataFrame:
    """Fetch industry name list (申万)."""
    df = ak.stock_board_industry_name_em()
    _sleep()
    return df
