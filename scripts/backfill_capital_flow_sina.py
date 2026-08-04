"""
Backfill historical capital flow from Sina Finance (fallback while East
Money's push2his host is blocked).

Sina's MoneyFlow API (MoneyFlow.ssl_qsfx_zjlrqs) returns per-stock daily
MAIN net inflow (r0_net) for the full history — but WITHOUT the
super/large/medium/small breakdown that East Money provides. Only
main_net_inflow is filled; the other four columns stay 0.

Existing rows are NEVER overwritten (ON CONFLICT DO NOTHING), so:
  - today's East Money snapshot (2026-08-03) keeps its exact values
  - once push2his is unblocked, re-running scripts/backfill_capital_flow.py
    (East Money version) upgrades the history to the 5-field breakdown.

Usage:
    python scripts/backfill_capital_flow_sina.py             # all stocks, 60 days
    python scripts/backfill_capital_flow_sina.py --days 60
    python scripts/backfill_capital_flow_sina.py --limit 100
    python scripts/backfill_capital_flow_sina.py --offset 1000
"""

import sys
import os
import time
import json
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

API_URL = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           "MoneyFlow.ssl_qsfx_zjlrqs")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0"}


def sina_symbol(code: str, market: str) -> str:
    """Sina symbol prefix: sh/sz/bj + 6-digit code."""
    return f"{market}{code}"


# Sina throttles aggressive bursts (6 workers x instant requests -> ~all
# requests dropped). Keep it gentle: one request every ~0.5s per worker,
# plus retries for the occasional timeout.
REQUEST_INTERVAL = 0.5   # seconds between requests per worker
RETRIES = 3
RETRY_BACKOFF = [2, 5, 10]


def fetch_one(code: str, market: str, days: int, session: requests.Session) -> list[dict] | None:
    """Fetch last N days of main net inflow for one stock from Sina."""
    time.sleep(REQUEST_INTERVAL)
    for attempt in range(RETRIES):
        try:
            r = session.get(API_URL, params={
                "daima": sina_symbol(code, market),
                "page": "1",
                "num": str(days),
            }, timeout=20)
            if r.status_code != 200:
                return None
            items = json.loads(r.text)
            if not items:
                return None

            records = []
            for it in items[:days]:  # newest first
                day = str(it.get("opendate", "")).strip()
                raw = it.get("r0_net")
                if not day or raw is None:
                    continue
                try:
                    main = float(raw)
                except (TypeError, ValueError):
                    continue
                records.append({
                    "code": code,
                    "date": day,
                    "main_net_inflow": main,
                    "super_large_inflow": 0.0,
                    "large_inflow": 0.0,
                    "medium_inflow": 0.0,
                    "small_inflow": 0.0,
                })
            return records
        except Exception:
            if attempt < RETRIES - 1:
                time.sleep(RETRY_BACKOFF[attempt])
    return None


def upsert_batch(db, rows: list[dict]):
    """Insert rows, skipping any that already exist (preserve East Money data)."""
    if not rows:
        return
    for i in range(0, len(rows), 100):
        chunk = rows[i:i + 100]
        stmt = sqlite_insert(CapitalFlow).values(chunk)
        stmt = stmt.on_conflict_do_nothing(index_elements=["code", "date"])
        db.execute(stmt)
    db.commit()


def main():
    parser = argparse.ArgumentParser(description="Backfill main capital flow from Sina.")
    parser.add_argument("--days", type=int, default=60, help="Trading days to fill (default 60)")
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
        # Extract plain (code, market) tuples — never hand ORM objects to
        # worker threads; commits inside upsert_batch would expire them and
        # cross-thread attribute access raises InvalidRequestError.
        stocks = [(c, m) for c, m in
                  db.query(Stock.code, Stock.market).order_by(Stock.code).all()]
        if args.offset > 0:
            stocks = stocks[args.offset:]
        if args.limit > 0:
            stocks = stocks[:args.limit]
        print(f"[1/3] Fetching {args.days}-day main capital flow (Sina) for "
              f"{len(stocks)} stocks (workers={args.workers})...")

        t0 = time.time()
        done, failed, total_rows, skipped = 0, 0, 0, 0
        buffer: list[dict] = []
        from collections import Counter
        status_counts: Counter = Counter()

        def work(s):
            code, market = s
            return code, market, fetch_one(code, market, args.days, session)

        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futures = [ex.submit(work, s) for s in stocks]
            for i, fut in enumerate(as_completed(futures), 1):
                try:
                    code, market, records = fut.result()
                except Exception as e:
                    failed += 1
                    status_counts["EXC-" + type(e).__name__] += 1
                    continue
                if records:
                    buffer.extend(records)
                    done += 1
                    total_rows += len(records)
                    status_counts["OK"] += 1
                else:
                    failed += 1
                    status_counts["EMPTY/None"] += 1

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
        for k, v in status_counts.most_common():
            print(f"  status {k}: {v}")

        # Verify
        print("[3/3] Verifying...")
        total = db.query(CapitalFlow).count()
        dates = db.query(CapitalFlow.date).distinct().count()
        print(f"  capital_flow total rows: {total}")
        print(f"  distinct dates: {dates}")
        sample = (db.query(CapitalFlow)
                  .filter(CapitalFlow.code == "000001")
                  .order_by(CapitalFlow.date.desc()).limit(5).all())
        for r in sample:
            print(f"  000001 {r.date}: main={r.main_net_inflow/1e8:.2f}亿 "
                  f"super={r.super_large_inflow/1e8:.2f} large={r.large_inflow/1e8:.2f} "
                  f"medium={r.medium_inflow/1e8:.2f} small={r.small_inflow/1e8:.2f}")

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
