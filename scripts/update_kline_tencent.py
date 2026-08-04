"""
Fast incremental kline update using Tencent QQ Finance API.

Fetches latest kline data (last 10 trading days) for ALL A-share stocks
via Tencent's proxy.finance.qq.com API, then UPSERTs into daily_kline DB.

Usage:
    python scripts/update_kline_tencent.py              # incremental update
    python scripts/update_kline_tencent.py --limit 100  # first 100 stocks
"""

import sys, os, time, re, json, traceback
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

# ---- bypass broken local proxy (direct connection works) ----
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
# ---- end proxy bypass ----

import pandas as pd
from sqlalchemy import text

from database import SessionLocal, init_db
from models import Stock, DailyKline
from kline_utils import upsert_batch

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
API_URL = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
# Number of daily bars requested per call. Was 10 — too small: if the DB is
# more than 10 trading days behind (e.g. the scheduler was off for a while),
# the gap between the last stored date and "now" is never returned by the
# API and gets silently skipped (this caused the 2026-07-09~07-20 hole).
KLINE_COUNT = 60


def fetch_one(code: str, market: str, backfill: bool = False) -> list[dict] | None:
    """Fetch up to KLINE_COUNT kline points from Tencent QQ Finance API.

    Parameters
    ----------
    code, market : str
        Stock identity. BJ stocks are skipped (not on Tencent).
    backfill : bool
        False (default): incremental — only return rows newer than the
        latest row already in DB for this stock.
        True: force-return all KLINE_COUNT rows regardless of DB state,
        used to repair historical gaps (e.g. a window that was skipped when
        the DB was more than 10 trading days behind and the old count=10
        request never returned it).
    """
    if market == "bj":
        return None  # Beijing stocks not on Tencent
    prefix = "sh" if market == "sh" else "sz"
    symbol = prefix + code
    year = datetime.now().year
    try:
        url = (f"{API_URL}?_var=kline_dayqfq{year}"
               f"&param={symbol},day,{year}-01-01,{year+1}-12-31,{KLINE_COUNT},qfq"
               f"&r=0.8205")
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=15)
        if r.status_code != 200:
            return None
        m = re.search(r'=\{(.*)', r.text)
        if not m:
            return None
        data = json.loads("{" + m[1])
        sd = data.get("data", {}).get(symbol, {})
        day_key = "qfqday" if "qfqday" in sd else ("day" if "day" in sd else None)
        if not day_key:
            return None
        raw = sd[day_key]
        records = []
        for item in raw:
            records.append({
                "code": code,
                "date": item[0],
                "open": float(item[1]),
                "close": float(item[2]),
                "high": float(item[3]),
                "low": float(item[4]),
                "volume": float(item[5]) if isinstance(item[5], (int, float)) else 0,
                "amount": float(item[8]) * 10000 if len(item) > 8 and item[8] else 0,
            })

        if backfill:
            # Keep everything, compute pct_change relative to the DB row just
            # before the earliest returned date (if any).
            new_records = records
            new_records.sort(key=lambda x: x["date"])
            from sqlalchemy import text as sql_text
            _db = SessionLocal()
            try:
                prev_close = _db.execute(sql_text(
                    "SELECT close FROM daily_kline WHERE code=:c AND date < :d "
                    "ORDER BY date DESC LIMIT 1"),
                    {"c": code, "d": new_records[0]["date"]}).scalar()
            finally:
                _db.close()
            prev_close = prev_close or 0.0
            for j in range(len(new_records)):
                if prev_close > 0:
                    new_records[j]["pct_change"] = round(
                        (new_records[j]["close"] - prev_close) / prev_close * 100, 2)
                else:
                    new_records[j]["pct_change"] = 0.0
                prev_close = new_records[j]["close"]
            for r_ in new_records:
                r_["turnover_rate"] = 0.0
                r_["amplitude"] = round((r_["high"] - r_["low"]) / r_["close"] * 100, 2)
            return new_records

        # Incremental: only dates newer than what we already have
        from sqlalchemy import text as sql_text
        _db = SessionLocal()
        try:
            latest = _db.execute(sql_text("SELECT MAX(date) FROM daily_kline WHERE code=:code"), {"code": code}).scalar()
        finally:
            _db.close()
        cutoff = latest or "2020-01-01"
        new_records = [r for r in records if r["date"] > cutoff]
        if not new_records:
            return None
        # Calculate pct_change from previous close
        new_records.sort(key=lambda x: x["date"])
        prev_close = records[-2]["close"] if len(records) >= 2 else 0
        for j in range(len(new_records)):
            if j == 0 and prev_close > 0:
                new_records[j]["pct_change"] = round((new_records[j]["close"] - prev_close) / prev_close * 100, 2)
            elif j > 0:
                p = new_records[j - 1]["close"]
                new_records[j]["pct_change"] = round((new_records[j]["close"] - p) / p * 100, 2) if p > 0 else 0
            else:
                new_records[j]["pct_change"] = 0.0
        # Tencent API doesn't provide turnover_rate or amplitude
        for r in new_records:
            r["turnover_rate"] = 0.0
            r["amplitude"] = round((r["high"] - r["low"]) / r["close"] * 100, 2)
        return new_records
    except Exception:
        return None


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Tencent kline update")
    parser.add_argument("--limit", type=int, default=0, help="Only first N stocks")
    parser.add_argument("--backfill", action="store_true",
                        help="Force refetch last %d days for every stock "
                             "(repairs historical gaps, UPSERT overwrites)" % KLINE_COUNT)
    args = parser.parse_args()

    init_db()
    db = SessionLocal()

    try:
        stocks = db.query(Stock).order_by(Stock.code).all()
        if args.limit > 0:
            stocks = stocks[:args.limit]

        mode = "BACKFILL" if args.backfill else "incremental"
        print(f"Fetching kline ({mode}) for {len(stocks)} stocks...")

        t0 = time.time()
        all_rows, done, failed, total_rows = [], 0, 0, 0

        for i, s in enumerate(stocks):
            try:
                records = fetch_one(s.code, s.market, backfill=args.backfill)
                if records:
                    all_rows.extend(records)
                    done += 1
                    total_rows += len(records)
                else:
                    failed += 1
            except Exception as e:
                failed += 1

            if (i + 1) % 200 == 0 or i == len(stocks) - 1:
                elapsed = time.time() - t0
                rate = (i + 1) / elapsed if elapsed > 0 else 0
                remain = (len(stocks) - i - 1) / rate if rate > 0 else 0
                print(f"  {i+1}/{len(stocks)}  ok={done}  fail={failed}  rows={total_rows}  "
                      f"{elapsed:.0f}s  ETA={remain:.0f}s")
                # Flush every 1000 rows
                if len(all_rows) >= 500:
                    upsert_batch(db, all_rows)
                    all_rows = []

        # Final flush
        if all_rows:
            upsert_batch(db, all_rows)

        elapsed = time.time() - t0
        print(f"  Done: {done} ok, {failed} failed, {total_rows} new rows in {elapsed:.0f}s")

        latest = db.execute(text("SELECT MAX(date) FROM daily_kline")).scalar()
        total = db.execute(text("SELECT COUNT(*) FROM daily_kline")).scalar()
        print(f"  Latest date: {latest}, Total rows: {total}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
