"""
Retry fetching kline for stocks that are missing data for the latest trading day.
Identifies stocks without data for today, then re-fetches from Tencent API.
"""

import sys, os, time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from sqlalchemy import text
from database import SessionLocal, init_db
from models import Stock

from kline_utils import upsert_batch
from update_kline_tencent import fetch_one


def main():
    init_db()
    db = SessionLocal()

    try:
        # Find the latest date in daily_kline
        latest = db.execute(text("SELECT MAX(date) FROM daily_kline")).scalar()
        print(f"Latest date in DB: {latest}")

        # Find stocks that have NO data for the latest date
        missing_codes = db.execute(text(f"""
            SELECT s.code, s.market, s.name
            FROM stocks s
            WHERE NOT EXISTS (
                SELECT 1 FROM daily_kline k
                WHERE k.code = s.code AND k.date = '{latest}'
            )
            ORDER BY s.code
        """)).fetchall()

        if not missing_codes:
            print("All stocks have data for the latest date. Nothing to retry.")
            return

        print(f"Found {len(missing_codes)} stocks missing data for {latest}. Retrying...")

        t0 = time.time()
        all_rows = []
        done, failed, total_rows = 0, 0, 0
        failed_list = []

        for i, (code, market, name) in enumerate(missing_codes):
            try:
                records = fetch_one(code, market)
                if records:
                    all_rows.extend(records)
                    done += 1
                    total_rows += len(records)
                else:
                    failed += 1
                    failed_list.append(f"{code} {name}")
            except Exception:
                failed += 1
                failed_list.append(f"{code} {name}")

            if (i + 1) % 50 == 0 or i == len(missing_codes) - 1:
                elapsed = time.time() - t0
                print(f"  {i+1}/{len(missing_codes)}  ok={done}  fail={failed}  rows={total_rows}  {elapsed:.0f}s")
                if len(all_rows) >= 200:
                    upsert_batch(db, all_rows)
                    all_rows = []

        if all_rows:
            upsert_batch(db, all_rows)

        elapsed = time.time() - t0
        print(f"\nRetry done: {done} ok, {failed} failed, {total_rows} new rows in {elapsed:.0f}s")

        new_latest = db.execute(text("SELECT MAX(date) FROM daily_kline")).scalar()
        total = db.execute(text("SELECT COUNT(*) FROM daily_kline")).scalar()
        print(f"Latest date: {new_latest}, Total rows: {total}")

        if failed_list:
            print(f"\nStill failed ({len(failed_list)}):")
            for item in failed_list[:20]:
                print(f"  {item}")
            if len(failed_list) > 20:
                print(f"  ... and {len(failed_list) - 20} more")

    finally:
        db.close()


if __name__ == "__main__":
    main()
