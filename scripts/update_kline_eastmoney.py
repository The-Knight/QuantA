"""
Fetch kline data for BJ (北交所) stocks via East Money API,
and as a fallback for any stocks missing data.

Usage:
    python scripts/update_kline_eastmoney.py              # BJ + missing stocks
    python scripts/update_kline_eastmoney.py --only-bj     # BJ stocks only
"""

import sys, os, time, json, argparse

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

API_URL = "https://push2delay.eastmoney.com/api/qt/stock/kline/get"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
# Number of daily bars requested from the Sina fallback. Was 10 — same
# historical-gap bug as the Tencent script: if the DB was more than 10
# trading days behind, the skipped window was never returned.
KLINE_COUNT = 60


def code_to_secid(code: str, market: str) -> str:
    """Convert stock code + market to East Money secid."""
    if market == "bj":
        return f"0.{code}"
    elif market == "sh":
        return f"1.{code}"
    else:  # sz
        return f"0.{code}"


def fetch_one(code: str, market: str) -> list[dict] | None:
    """Fetch last 10 daily kline records from East Money."""
    secid = code_to_secid(code, market)
    try:
        params = {
            "secid": secid,
            "klt": "101",       # daily
            "fqt": "1",         # 前复权
            "lmt": str(KLINE_COUNT),  # last N records
            "end": "20500101",
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
            "_": str(int(time.time() * 1000)),
        }
        r = requests.get(API_URL, params=params, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None
        data = r.json()
        klines = data.get("data", {})
        if not klines:
            return None
        kline_list = klines.get("klines", [])
        if not kline_list:
            return None

        records = []
        for line in kline_list:
            parts = line.split(",")
            # f51=date, f52=open, f53=close, f54=high, f55=low, f56=vol, f57=amount,
            # f58=amplitude, f59=pct_change, f60=change, f61=turnover_rate
            records.append({
                "code": code,
                "date": parts[0],
                "open": float(parts[1]),
                "close": float(parts[2]),
                "high": float(parts[3]),
                "low": float(parts[4]),
                "volume": float(parts[5]) if parts[5] else 0,
                "amount": float(parts[6]) if parts[6] else 0,
                "amplitude": float(parts[7]) if parts[7] else 0,
                "pct_change": float(parts[8]) if parts[8] else 0,
                "turnover_rate": float(parts[10]) if len(parts) > 10 and parts[10] else 0,
            })
        return records
    except Exception:
        return None


def fetch_one_sina(db, code: str, market: str) -> list[dict] | None:
    """Fetch daily kline from Sina Finance (supports BJ exchange).

    East Money's kline host (push2his) is intermittently blocked on this
    network and push2delay does not serve kline data, so BJ stocks are
    fetched from Sina: quotes.sina.cn CN_MarketDataService.getKLineData.
    Sina returns day/open/high/low/close/volume; pct_change/amplitude are
    derived from consecutive closes, turnover_rate is left 0 (Sina omits it).
    """
    prefix = {"bj": "bj", "sh": "sh", "sz": "sz"}.get(market)
    if not prefix:
        return None
    try:
        url = "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
        r = requests.get(url, params={
            "symbol": f"{prefix}{code}",
            "scale": "240",   # daily
            "ma": "no",
            "datalen": str(KLINE_COUNT),
        }, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return None
        items = r.json()
        if not items:
            return None

        # Previous close from DB just before the earliest returned date,
        # so pct_change is correct for the whole backfilled window.
        earliest = items[0].get("day", "")
        prev_close = db.execute(
            text("SELECT close FROM daily_kline WHERE code=:c AND date < :d "
                 "ORDER BY date DESC LIMIT 1"),
            {"c": code, "d": earliest},
        ).scalar()

        records = []
        for it in items:
            try:
                day = str(it.get("day", ""))
                o = float(it.get("open", 0) or 0)
                c = float(it.get("close", 0) or 0)
                h = float(it.get("high", 0) or 0)
                l = float(it.get("low", 0) or 0)
                v = float(it.get("volume", 0) or 0)
            except (TypeError, ValueError):
                continue
            if not day:
                continue
            if prev_close and prev_close > 0:
                pct = round((c - prev_close) / prev_close * 100, 2)
            else:
                pct = 0.0
            records.append({
                "code": code,
                "date": day,
                "open": o,
                "close": c,
                "high": h,
                "low": l,
                "volume": v,
                "amount": 0.0,
                "amplitude": round((h - l) / c * 100, 2) if c else 0.0,
                "pct_change": pct,
                "turnover_rate": 0.0,
            })
            prev_close = c
        return records
    except Exception:
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only-bj", action="store_true", help="Only fetch BJ stocks")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()

    try:
        latest = db.execute(text("SELECT MAX(date) FROM daily_kline")).scalar()
        print(f"Latest date in DB: {latest}")

        if args.only_bj:
            stocks = db.query(Stock).filter(Stock.market == "bj").order_by(Stock.code).all()
            print(f"Fetching kline for {len(stocks)} BJ stocks via East Money...")
        else:
            # Fetch BJ stocks + any stocks missing data for latest date
            bj_stocks = db.query(Stock).filter(Stock.market == "bj").order_by(Stock.code).all()
            missing = db.execute(text(f"""
                SELECT s.code, s.market, s.name
                FROM stocks s
                WHERE s.market != 'bj'
                AND NOT EXISTS (
                    SELECT 1 FROM daily_kline k
                    WHERE k.code = s.code AND k.date = '{latest}'
                )
                ORDER BY s.code
            """)).fetchall()
            missing_stocks = [Stock(code=r[0], market=r[1], name=r[2]) for r in missing]
            stocks = bj_stocks + missing_stocks
            print(f"Fetching kline for {len(bj_stocks)} BJ + {len(missing_stocks)} missing = {len(stocks)} stocks via East Money...")

        t0 = time.time()
        all_rows = []
        done, failed, total_rows = 0, 0, 0

        for i, s in enumerate(stocks):
            try:
                if s.market == "bj":
                    records = fetch_one_sina(db, s.code, s.market)
                else:
                    records = fetch_one(s.code, s.market)
                if records:
                    all_rows.extend(records)
                    done += 1
                    total_rows += len(records)
                else:
                    failed += 1
            except Exception:
                failed += 1

            if (i + 1) % 50 == 0 or i == len(stocks) - 1:
                elapsed = time.time() - t0
                rate = (i + 1) / elapsed if elapsed > 0 else 0
                remain = (len(stocks) - i - 1) / rate if rate > 0 else 0
                print(f"  {i+1}/{len(stocks)}  ok={done}  fail={failed}  rows={total_rows}  "
                      f"{elapsed:.0f}s  ETA={remain:.0f}s")
                if len(all_rows) >= 200:
                    upsert_batch(db, all_rows)
                    all_rows = []

        if all_rows:
            upsert_batch(db, all_rows)

        elapsed = time.time() - t0
        print(f"\nDone: {done} ok, {failed} failed, {total_rows} new rows in {elapsed:.0f}s")

        new_latest = db.execute(text("SELECT MAX(date) FROM daily_kline")).scalar()
        total = db.execute(text("SELECT COUNT(*) FROM daily_kline")).scalar()
        print(f"Latest date: {new_latest}, Total rows: {total}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
