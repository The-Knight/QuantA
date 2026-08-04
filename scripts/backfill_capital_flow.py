"""
Backfill historical capital flow (last N trading days) for all A-share stocks.

Uses East Money's individual stock fund-flow daily kline endpoint
(push2his /api/qt/stock/fflow/daykline/get) directly via requests —
akshare's wrapper uses the same host but inherits the broken local proxy.

Field order in each kline line (comma separated):
    date, main(f52), small(f53), medium(f54), large(f55), super_large(f56),
    ...net-ratio fields, close, pct_change...
Verified against the 2026-08-03 snapshot: values match exactly.

Usage:
    python scripts/backfill_capital_flow.py              # all stocks, 60 days
    python scripts/backfill_capital_flow.py --days 60    # custom window
    python scripts/backfill_capital_flow.py --limit 100  # first 100 stocks
    python scripts/backfill_capital_flow.py --offset 100 # resume after first 100
    python scripts/backfill_capital_flow.py --workers 8  # concurrency
"""

import sys
import os
import time
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# ---- bypass broken local proxy (direct connection works) ----
os.environ.pop("HTTP_PROXY", None)
os.environ.pop("HTTPS_PROXY", None)
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)
os.environ["NO_PROXY"] = "*"

import requests
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from database import SessionLocal, init_db
from models import Stock, CapitalFlow

API_URL = "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
    "Accept": "*/*",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": "https://data.eastmoney.com/zjlx/detail.html",
    "Connection": "keep-alive",
}
# East Money intermittently drops connections (RemoteDisconnected) when
# this network hits its rate limit. Retry with backoff to ride it out.
RETRIES = 4
RETRY_BACKOFF = [5, 15, 40, 90]  # seconds between retries
FALLBACK_ZERO = {"main_net_inflow", "super_large_inflow", "large_inflow",
                 "medium_inflow", "small_inflow"}


def market_to_secid_prefix(market: str) -> str:
    """East Money secid prefix: sh=1, sz/bj=0."""
    return "1" if market == "sh" else "0"


def fetch_one(code: str, market: str, days: int, session: requests.Session) -> list[dict] | None:
    """Fetch last N days of capital flow for one stock (with retry/backoff)."""
    secid = f"{market_to_secid_prefix(market)}.{code}"
    params = {
        "lmt": str(days),
        "klt": "101",
        "secid": secid,
        "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65",
        "_": str(int(time.time() * 1000)),
    }
    for attempt in range(RETRIES):
        try:
            r = session.get(API_URL, params=params, timeout=15)
            if r.status_code != 200:
                break
            klines = (r.json() or {}).get("data") or {}
            kline_list = klines.get("klines") or []
            if not kline_list:
                return None

            records = []
            for line in kline_list:
                p = line.split(",")
                if len(p) < 6:
                    continue
                try:
                    main = float(p[1]); small = float(p[2])
                    medium = float(p[3]); large = float(p[4]); super_large = float(p[5])
                except (TypeError, ValueError):
                    continue
                records.append({
                    "code": code,
                    "date": p[0],
                    "main_net_inflow": main,
                    "super_large_inflow": super_large,
                    "large_inflow": large,
                    "medium_inflow": medium,
                    "small_inflow": small,
                })
            return records
        except Exception as e:
            if attempt < RETRIES - 1:
                time.sleep(RETRY_BACKOFF[attempt])
    return None


def upsert_batch(db, rows: list[dict]):
    """Batch UPSERT capital_flow rows (100 rows/batch — SQLite 999-var limit)."""
    if not rows:
        return
    for i in range(0, len(rows), 100):
        chunk = rows[i:i + 100]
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
    parser = argparse.ArgumentParser(description="Backfill historical capital flow.")
    parser.add_argument("--days", type=int, default=60, help="Trading days to fetch (default 60)")
    parser.add_argument("--limit", type=int, default=0, help="Only first N stocks")
    parser.add_argument("--offset", type=int, default=0, help="Skip first N stocks (resume)")
    parser.add_argument("--workers", type=int, default=6, help="Concurrency (default 6)")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()
    session = requests.Session()
    session.trust_env = False
    session.headers.update(HEADERS)

    try:
        stocks = db.query(Stock).order_by(Stock.code).all()
        if args.offset > 0:
            stocks = stocks[args.offset:]
        if args.limit > 0:
            stocks = stocks[:args.limit]
        print(f"[1/3] Fetching {args.days}-day capital flow for {len(stocks)} stocks "
              f"(workers={args.workers})...")

        t0 = time.time()
        done, failed, total_rows = 0, 0, 0
        buffer: list[dict] = []

        def work(s):
            return s.code, s.market, fetch_one(s.code, s.market, args.days, session)

        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futures = [ex.submit(work, s) for s in stocks]
            for i, fut in enumerate(as_completed(futures), 1):
                try:
                    code, market, records = fut.result()
                except Exception:
                    failed += 1
                    continue
                if records:
                    buffer.extend(records)
                    done += 1
                    total_rows += len(records)
                else:
                    failed += 1

                if len(buffer) >= 500:
                    upsert_batch(db, buffer)
                    buffer = []

                if i % 200 == 0 or i == len(stocks):
                    elapsed = time.time() - t0
                    rate = i / elapsed if elapsed > 0 else 0
                    remain = (len(stocks) - i) / rate if rate > 0 else 0
                    print(f"  {i}/{len(stocks)}  ok={done}  fail={failed}  rows={total_rows}  "
                          f"{elapsed:.0f}s  ETA={remain:.0f}s")

        if buffer:
            upsert_batch(db, buffer)

        elapsed = time.time() - t0
        print(f"[2/3] Done: {done} ok, {failed} failed, {total_rows} rows in {elapsed:.0f}s")

        # Verify
        print("[3/3] Verifying...")
        total = db.query(CapitalFlow).count()
        dates = db.query(CapitalFlow.date).distinct().count()
        print(f"  capital_flow total rows: {total}")
        print(f"  distinct dates: {dates}")
        sample = (db.query(CapitalFlow)
                  .filter(CapitalFlow.code == "000001")
                  .order_by(CapitalFlow.date.desc()).limit(3).all())
        for r in sample:
            print(f"  000001 {r.date}: main={r.main_net_inflow/1e8:.2f}亿 "
                  f"super={r.super_large_inflow/1e8:.2f}亿 large={r.large_inflow/1e8:.2f}亿 "
                  f"medium={r.medium_inflow/1e8:.2f}亿 small={r.small_inflow/1e8:.2f}亿")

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
