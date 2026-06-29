"""
Incremental capital flow update.

Usage (after market close):
    python scripts/update_capital_flow.py
    python scripts/update_capital_flow.py --date 20250624   # backfill specific date
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# ---- proxy patch (same pattern as fetch_data.py) ----
os.environ.pop("HTTP_PROXY", None)
os.environ.pop("HTTPS_PROXY", None)
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)
os.environ["NO_PROXY"] = "*"

import requests

_original_init = requests.Session.__init__


def _patched_init(self, *args, **kwargs):
    _original_init(self, *args, **kwargs)
    self.trust_env = False


requests.Session.__init__ = _patched_init
# ---- end proxy patch ----

import argparse
from datetime import datetime, date
import pandas as pd
import akshare as ak
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from database import SessionLocal, init_db
from models import CapitalFlow


# Column mapping from stock_individual_fund_flow_rank(indicator="今日") to CapitalFlow table
COLUMN_MAP = {
    "代码": "code",
    "今日主力净流入-净额": "main_net_inflow",
    "今日超大单净流入-净额": "super_large_inflow",
    "今日大单净流入-净额": "large_inflow",
    "今日中单净流入-净额": "medium_inflow",
    "今日小单净流入-净额": "small_inflow",
}

# Default values for columns that might be missing from the API response
FALLBACK_ZERO = {"main_net_inflow", "super_large_inflow", "large_inflow", "medium_inflow", "small_inflow"}


def fetch_all_capital_flow(indicator: str = "今日") -> pd.DataFrame:
    """Fetch market-wide capital flow snapshot from East Money via AKShare.

    Returns DataFrame with columns mapped to English names.
    """
    print(f"  Fetching {indicator} capital flow ranking from East Money...")
    df = ak.stock_individual_fund_flow_rank(indicator=indicator)

    if df.empty:
        print("  Warning: empty response from AKShare")
        return df

    # Keep only mapped columns, rename to English
    available = {col: eng for col, eng in COLUMN_MAP.items() if col in df.columns}
    if "代码" not in available:
        print("  Error: '代码' column not found in API response")
        print(f"  Available columns: {list(df.columns)}")
        return pd.DataFrame()

    df = df[list(available.keys())].rename(columns=available)

    # Normalise code to 6-digit zero-padded string
    df["code"] = df["code"].astype(str).str.zfill(6)

    # Ensure float columns exist; fill missing with 0
    for col in FALLBACK_ZERO:
        if col not in df.columns:
            df[col] = 0.0
        else:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    return df


def upsert_batch(db, rows: list[dict]):
    """Batch UPSERT capital_flow rows using SQLite ON CONFLICT syntax."""
    stmt = sqlite_insert(CapitalFlow).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["code", "date"],
        set_={
            "main_net_inflow": stmt.excluded.main_net_inflow,
            "super_large_inflow": stmt.excluded.super_large_inflow,
            "large_inflow": stmt.excluded.large_inflow,
            "medium_inflow": stmt.excluded.medium_inflow,
            "small_inflow": stmt.excluded.small_inflow,
        },
    )
    db.execute(stmt)
    db.commit()


def main():
    parser = argparse.ArgumentParser(
        description="Incremental daily capital flow update for A-share stocks."
    )
    parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Target date in YYYYMMDD format (default: today)",
    )
    parser.add_argument(
        "--indicator",
        type=str,
        default="今日",
        choices=["今日", "3日", "5日", "10日"],
        help="AKShare indicator period (default: 今日)",
    )
    args = parser.parse_args()

    target_date = args.date or datetime.now().strftime("%Y%m%d")
    date_str = f"{target_date[:4]}-{target_date[4:6]}-{target_date[6:]}"

    print(f"[QuantA] Capital flow update for {date_str}")
    print(f"[1/4] Initialising DB...")
    init_db()
    db = SessionLocal()

    try:
        print(f"[2/4] Fetching market-wide capital flow data...")
        df = fetch_all_capital_flow(indicator=args.indicator)
        if df.empty:
            print("  No data fetched. Exiting.")
            return

        print(f"  Received {len(df)} stocks from East Money")

        # Build row list with date attached
        rows = []
        for _, r in df.iterrows():
            rows.append({
                "code": r["code"],
                "date": date_str,
                "main_net_inflow": r["main_net_inflow"],
                "super_large_inflow": r["super_large_inflow"],
                "large_inflow": r["large_inflow"],
                "medium_inflow": r["medium_inflow"],
                "small_inflow": r["small_inflow"],
            })

        print(f"[3/4] Upserting {len(rows)} rows into capital_flow table...")
        upsert_batch(db, rows)

        # Verify
        from sqlalchemy import func
        count = db.query(CapitalFlow).filter(CapitalFlow.date == date_str).count()
        total = db.query(CapitalFlow).count()

        print(f"[4/4] Done!")
        print(f"  Date:     {date_str}")
        print(f"  Inserted: {len(rows)} stocks")
        print(f"  In DB today: {count} rows")
        print(f"  Total capital_flow: {total} rows")

    except Exception as e:
        db.rollback()
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
