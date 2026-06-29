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

import requests
import pandas as pd
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy import text

from database import SessionLocal, init_db
from models import Stock, DailyKline

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
API_URL = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"


def fetch_one(code: str, market: str) -> list[dict] | None:
    """Fetch last 10 kline data points from Tencent QQ Finance API."""
    if market == "bj":
        return None  # Beijing stocks not on Tencent
    prefix = "sh" if market == "sh" else "sz"
    symbol = prefix + code
    year = datetime.now().year
    try:
        url = (f"{API_URL}?_var=kline_dayqfq{year}"
               f"&param={symbol},day,{year}-01-01,{year+1}-12-31,10,qfq"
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
        # Filter: only dates newer than what we already have
        cutoff = "2026-06-22"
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


def upsert_batch(db, rows: list[dict]):
    """Batch UPSERT kline rows."""
    stmt = sqlite_insert(DailyKline)
    stmt = stmt.values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["code", "date"],
        set_={
            "open": stmt.excluded.open,
            "close": stmt.excluded.close,
            "high": stmt.excluded.high,
            "low": stmt.excluded.low,
            "volume": stmt.excluded.volume,
            "amount": stmt.excluded.amount,
            "turnover_rate": stmt.excluded.turnover_rate,
            "amplitude": stmt.excluded.amplitude,
            "pct_change": stmt.excluded.pct_change,
        },
    )
    db.execute(stmt)
    db.commit()


def main():
    init_db()
    db = SessionLocal()

    try:
        stocks = db.query(Stock).order_by(Stock.code).all()

        print(f"Fetching kline for {len(stocks)} stocks...")

        t0 = time.time()
        all_rows, done, failed, total_rows = [], 0, 0, 0

        for i, s in enumerate(stocks):
            try:
                records = fetch_one(s.code, s.market)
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
