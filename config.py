"""Global configuration for the A-share quant analysis tool."""

from pathlib import Path

# Project root
BASE_DIR = Path(__file__).resolve().parent

# Database
DB_PATH = BASE_DIR / "quant.db"
DB_URL = f"sqlite:///{DB_PATH}"

# AKShare fetch settings
FETCH_DELAY = 0.5          # seconds between API calls
DEFAULT_HISTORY_YEARS = 3

# Backtest defaults
DEFAULT_COMMISSION = 0.0003
DEFAULT_SLIPPAGE = 0.001
DEFAULT_INITIAL_CAPITAL = 1_000_000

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

# Web
WEB_HOST = "127.0.0.1"
WEB_PORT = 8000
