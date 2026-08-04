"""
Backfill stocks.industry from East Money industry board constituents.

Fetches the East Money industry board list (push2delay host, direct connection
without proxy — the primary push2 host drops connections from this network),
then for every board fetches its constituents and writes the board name into
stocks.industry.

Usage:
    python scripts/backfill_industry.py              # full run (~496 boards)
    python scripts/backfill_industry.py --limit 10   # first 10 boards (test)
"""

import sys
import os
import time
import argparse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# ---- proxy patch (bypass broken local proxy) ----
os.environ.pop("HTTP_PROXY", None)
os.environ.pop("HTTPS_PROXY", None)
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)
os.environ["NO_PROXY"] = "*"

import requests
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy import text

from database import SessionLocal, init_db
from models import Stock

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "Chrome/120.0 Safari/537.36")
BASE = "https://push2delay.eastmoney.com/api/qt/clist/get"
PAGE_SIZE = 100


def make_session() -> requests.Session:
    s = requests.Session()
    s.trust_env = False  # bypass proxy; direct connection works on push2delay
    s.headers["User-Agent"] = UA
    return s


def fetch_all(session: requests.Session, params: dict, retries: int = 3) -> list[dict]:
    """Fetch every page of a clist endpoint, merging `diff` rows."""
    rows: list[dict] = []
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            r = session.get(BASE, params={**params, "pn": 1, "pz": PAGE_SIZE}, timeout=15)
            r.raise_for_status()
            data = r.json().get("data") or {}
            total = int(data.get("total") or 0)
            rows = list(data.get("diff") or [])
            total_page = (total + PAGE_SIZE - 1) // PAGE_SIZE
            for page in range(2, total_page + 1):
                r = session.get(BASE, params={**params, "pn": page, "pz": PAGE_SIZE}, timeout=15)
                r.raise_for_status()
                rows.extend((r.json().get("data") or {}).get("diff") or [])
                time.sleep(0.2)
            return rows
        except Exception as e:
            last_err = e
            time.sleep(1.5 * attempt)
    if last_err is not None:
        raise last_err
    return rows


def main():
    parser = argparse.ArgumentParser(description="Backfill stocks.industry from East Money boards.")
    parser.add_argument("--limit", type=int, default=0,
                        help="Only process first N boards (for testing)")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()
    session = make_session()

    try:
        # 1) Industry board list (m:90 t:2 = industry boards)
        print("[1/3] Fetching industry board list...")
        boards = fetch_all(session, {
            "po": "1", "np": "1", "fltt": "2", "invt": "2", "fid": "f3",
            "fs": "m:90+t:2+f:!50",
            "fields": "f12,f14",
        })
        print(f"  Found {len(boards)} boards")
        if args.limit > 0:
            boards = boards[:args.limit]
            print(f"  Testing with first {len(boards)} boards")

        # 2) For each board, fetch constituents and update stocks.industry
        print("[2/3] Fetching constituents and updating stocks.industry...")
        updated = 0
        failed = 0
        t0 = time.time()
        for i, board in enumerate(boards):
            bk = str(board.get("f12", ""))
            name = str(board.get("f14", "")).strip()
            if not bk or not name:
                failed += 1
                continue
            try:
                members = fetch_all(session, {
                    "po": "1", "np": "1", "fltt": "2", "invt": "2", "fid": "f3",
                    "fs": f"b:{bk}",
                    "fields": "f12",
                })
                for m in members:
                    code = str(m.get("f12", "")).zfill(6)
                    if len(code) != 6:
                        continue
                    db.execute(
                        text("UPDATE stocks SET industry = :ind WHERE code = :code"),
                        {"ind": name, "code": code},
                    )
                updated += len(members)
            except Exception as e:
                failed += 1
                print(f"  Board {name} ({bk}) failed: {type(e).__name__}: {str(e)[:80]}")

            db.commit()  # commit per board to keep progress

            if (i + 1) % 20 == 0 or i == len(boards) - 1:
                elapsed = time.time() - t0
                print(f"  ...board {i+1}/{len(boards)}  stocks_updated={updated}  "
                      f"failed_boards={failed}  {elapsed:.0f}s")

        # 3) Verify coverage
        print("[3/3] Verifying coverage...")
        total = db.query(Stock).count()
        with_industry = db.query(Stock).filter(Stock.industry.isnot(None)).count()
        pct = with_industry / total * 100 if total else 0
        print(f"  stocks total: {total}")
        print(f"  stocks with industry: {with_industry} ({pct:.1f}%)")
        print(f"  boards failed: {failed}")
        print("  Done!")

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
