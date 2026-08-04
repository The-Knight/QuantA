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
    # East Money rejects requests without a browser User-Agent
    self.headers.setdefault(
        "User-Agent",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    )


requests.Session.__init__ = _patched_init

# Also patch the module-level requests.get used by akshare
_original_get = requests.get


def _patched_get(url, *args, **kwargs):
    kwargs.setdefault("headers", {})
    kwargs["headers"].setdefault(
        "User-Agent",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    )
    return _original_get(url, *args, **kwargs)


requests.get = _patched_get
# ---- end proxy patch ----

import argparse
import time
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
    """Fetch market-wide capital flow snapshot from East Money directly.

    Notes
    -----
    - Uses push2delay.eastmoney.com: the primary push2.eastmoney.com host
      drops connections from this network (RemoteDisconnected), while the
      delay host works. Data is delayed a few minutes, which is fine for
      post-close updates.
    - Does NOT use akshare.stock_individual_fund_flow_rank: besides the host
      issue, that function's column mapping is wrong for "今日" (it treats
      the *net-ratio* fields as *net-amount* fields). We map fields directly.
    - Verified identity checks: f62 = f66 + f72 (main = super-large + large),
      and main inflow ≈ -(medium + small) outflow.

    Field map (East Money clist, indicator="今日"):
        f12 code | f14 name | f2 close | f3 pct_change
        f62 main_net_inflow | f184 main net ratio
        f66 super_large_inflow | f69 super-large net ratio
        f72 large_inflow      | f75 large net ratio
        f78 medium_inflow     | f81 medium net ratio
        f84 small_inflow      | f87 small net ratio
    """
    # indicator -> sort fid (unused for "今日" ranking by f62, kept for clarity)
    fid_map = {"今日": "f62", "3日": "f267", "5日": "f164", "10日": "f174"}
    fields = (
        "f12,f14,f2,f3,f62,f184,f66,f69,f72,f75,f78,f81,f84,f87"
    )
    url = "https://push2delay.eastmoney.com/api/qt/clist/get"
    params = {
        "fid": fid_map.get(indicator, "f62"),
        "po": "1",
        "pz": "100",
        "np": "1",
        "fltt": "2",
        "invt": "2",
        "ut": "bd1d9ddb04089700cf9c27f6f7426281",
        "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
        "fields": fields,
    }
    session = requests.Session()
    session.trust_env = False  # bypass broken local proxy
    session.headers["User-Agent"] = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "Chrome/120.0 Safari/537.36"
    )

    last_err = None
    for attempt in range(1, 4):
        try:
            print(f"  Fetching {indicator} capital flow ranking from East Money...")
            # Page 1 to get total
            r = session.get(url, params={**params, "pn": 1}, timeout=15)
            r.raise_for_status()
            data = r.json().get("data") or {}
            total = int(data.get("total") or 0)
            if total <= 0:
                print("  Warning: empty response (total=0)")
                return pd.DataFrame()

            diff = list(data.get("diff") or [])
            total_page = (total + 99) // 100
            print(f"  Total {total} stocks, {total_page} pages")

            for page in range(2, total_page + 1):
                r = session.get(url, params={**params, "pn": page}, timeout=15)
                r.raise_for_status()
                diff.extend((r.json().get("data") or {}).get("diff") or [])
                time.sleep(0.25)
                if page % 10 == 0:
                    print(f"    ...page {page}/{total_page} ({len(diff)} rows)")

            if not diff:
                print("  Warning: no rows collected")
                return pd.DataFrame()

            df = pd.DataFrame(diff)
            df = df.rename(columns={
                "f12": "code",
                "f62": "main_net_inflow",
                "f66": "super_large_inflow",
                "f72": "large_inflow",
                "f78": "medium_inflow",
                "f84": "small_inflow",
            })
            df["code"] = df["code"].astype(str).str.zfill(6)

            for col in FALLBACK_ZERO:
                if col not in df.columns:
                    df[col] = 0.0
                else:
                    df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

            print(f"  Received {len(df)} stocks")
            return df
        except Exception as e:
            last_err = e
            print(f"  Attempt {attempt}/3 failed: {type(e).__name__}: {str(e)[:120]}")
            time.sleep(2 * attempt)

    if last_err is not None:
        raise last_err
    return pd.DataFrame()


def upsert_batch(db, rows: list[dict]):
    """Batch UPSERT capital_flow rows using SQLite ON CONFLICT syntax.

    SQLite caps bound parameters at 999 per statement, so large snapshots
    (~5500 stocks x 7 cols) are split into batches of 100 rows (700 params).
    A fresh statement is built per batch: Insert.values() MERGES on repeated
    calls, so building once with all rows and re-calling values() would grow
    the statement instead of shrinking it.
    """
    if not rows:
        return
    BATCH = 100
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        stmt = sqlite_insert(CapitalFlow).values(chunk)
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
