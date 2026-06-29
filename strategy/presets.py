"""Pre-built strategy presets."""

import pandas as pd
import numpy as np
from analysis.technical import calc_macd, calc_rsi, calc_sma


def _crossover(fast: pd.Series, slow: pd.Series) -> pd.Series:
    """Return 1 on golden cross, -1 on death cross, 0 otherwise."""
    prev_fast = fast.shift(1)
    prev_slow = slow.shift(1)
    cross_up = (prev_fast <= prev_slow) & (fast > slow)
    cross_down = (prev_fast >= prev_slow) & (fast < slow)
    sig = pd.Series(0, index=fast.index)
    sig[cross_up] = 1
    sig[cross_down] = -1
    return sig


# ---- Strategy functions ----
# Each takes df [date, open, close, high, low, volume] and returns signal Series

def dual_ma(df: pd.DataFrame, fast: int = 5, slow: int = 20, **kw) -> pd.Series:
    """Dual moving average crossover: MA fast x MA slow."""
    tmp = calc_sma(df, periods=[fast, slow])
    return _crossover(tmp[f"ma{fast}"], tmp[f"ma{slow}"])


def macd_cross(df: pd.DataFrame, **kw) -> pd.Series:
    """MACD strategy: DIF crosses DEA upward → buy, downward → sell."""
    tmp = calc_macd(df)
    return _crossover(tmp["dif"], tmp["dea"])


def rsi_reversal(df: pd.DataFrame, buy_threshold: int = 20,
                 sell_threshold: int = 80, **kw) -> pd.Series:
    """RSI over-sold/over-bought reversal."""
    tmp = calc_rsi(df, periods=[6])
    sig = pd.Series(0, index=df.index)
    sig[tmp["rsi6"] < buy_threshold] = 1
    sig[tmp["rsi6"] > sell_threshold] = -1
    return sig


def buy_and_hold(df: pd.DataFrame, **kw) -> pd.Series:
    """Buy on day 1, hold forever (benchmark)."""
    sig = pd.Series(0, index=df.index)
    sig.iloc[0] = 1
    return sig


# ---- Registry ----

_STRATEGIES = {
    "dual_ma": {
        "fn": dual_ma,
        "name": "双均线金叉",
        "desc": "MA快线上穿慢线买入，下穿卖出",
        "params": [
            {"key": "fast", "label": "快线周期", "type": "int", "default": 5},
            {"key": "slow", "label": "慢线周期", "type": "int", "default": 20},
        ],
    },
    "macd_cross": {
        "fn": macd_cross,
        "name": "MACD 金叉",
        "desc": "DIF 上穿 DEA 买入，下穿卖出",
        "params": [],
    },
    "rsi_reversal": {
        "fn": rsi_reversal,
        "name": "RSI 超卖反弹",
        "desc": "RSI(6)<20 买入, >80 卖出",
        "params": [
            {"key": "buy_threshold", "label": "买入阈值", "type": "int", "default": 20},
            {"key": "sell_threshold", "label": "卖出阈值", "type": "int", "default": 80},
        ],
    },
    "buy_and_hold": {
        "fn": buy_and_hold,
        "name": "买入持有",
        "desc": "第一天买入，一直持有（基准）",
        "params": [],
    },
}


def get_strategy(name: str):
    """Return strategy function by name, or None."""
    entry = _STRATEGIES.get(name)
    return entry["fn"] if entry else None


def list_strategies() -> list[dict]:
    """Return metadata for all strategies."""
    return [
        {"key": k, "name": v["name"], "desc": v["desc"], "params": v["params"]}
        for k, v in _STRATEGIES.items()
    ]
