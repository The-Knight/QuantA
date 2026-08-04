"""Global configuration for the A-share quant analysis tool.

All key settings can be overridden via QUANT_* environment variables,
e.g. `QUANT_WEB_PORT=9000 python scripts/run_scheduler.py`.
Defaults match the original hard-coded values — without env vars the
behaviour is identical to before.
"""

import os
from pathlib import Path


def _env_str(name: str, default: str) -> str:
    return os.getenv(name, default)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


# Project root
BASE_DIR = Path(__file__).resolve().parent

# Database
DB_PATH = Path(_env_str("QUANT_DB_PATH", str(BASE_DIR / "quant.db")))
DB_URL = f"sqlite:///{DB_PATH}"

# AKShare fetch settings
FETCH_DELAY = _env_float("QUANT_FETCH_DELAY", 0.5)   # seconds between API calls
DEFAULT_HISTORY_YEARS = _env_int("QUANT_HISTORY_YEARS", 3)

# Backtest defaults
DEFAULT_COMMISSION = _env_float("QUANT_COMMISSION", 0.0003)
DEFAULT_SLIPPAGE = _env_float("QUANT_SLIPPAGE", 0.001)
DEFAULT_INITIAL_CAPITAL = _env_float("QUANT_INITIAL_CAPITAL", 1_000_000)

# Risk management defaults (percent; None = disabled)
DEFAULT_STOP_LOSS = None
DEFAULT_TAKE_PROFIT = None
DEFAULT_TRAILING_STOP = None

# Realistic A-share trading costs
DEFAULT_STAMP_TAX = _env_float("QUANT_STAMP_TAX", 0.0005)       # sell-side stamp duty 0.05%
DEFAULT_MIN_COMMISSION = _env_float("QUANT_MIN_COMMISSION", 5.0)  # minimum commission per side (CNY)
DEFAULT_TRANSFER_FEE = _env_float("QUANT_TRANSFER_FEE", 0.00001)  # transfer fee 0.001% both sides

# Scoring defaults
DEFAULT_SCORE_WEIGHTS = {
    "pe_score": 1.0,
    "pb_score": 1.0,
    "roe_score": 1.0,
    "revenue_growth_score": 1.0,
    "profit_growth_score": 1.0,
    "main_fund_flow_score": 1.5,
    "turnover_anomaly_score": 1.0,
    "volume_price_score": 0.5,
}

# Scheduler
REALTIME_CACHE_INTERVAL = _env_int("QUANT_REALTIME_INTERVAL", 30)  # 盘中实时行情缓存间隔（秒）
AUTO_UPDATE_HOUR = _env_int("QUANT_UPDATE_HOUR", 16)               # 自动更新K线时间（小时）
AUTO_UPDATE_MINUTE = _env_int("QUANT_UPDATE_MINUTE", 30)           # 自动更新K线时间（分钟）
REALTIME_CACHE_TTL = _env_int("QUANT_REALTIME_TTL", 60)            # 实时行情缓存过期时间（秒）

# Web
WEB_HOST = _env_str("QUANT_WEB_HOST", "127.0.0.1")
WEB_PORT = _env_int("QUANT_WEB_PORT", 8000)
