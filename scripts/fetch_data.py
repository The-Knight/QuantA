"""Data fetch launcher that monkey-patches requests to bypass system proxy."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Patch BEFORE importing anything else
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

# Now safe to import
from database import SessionLocal, init_db
from data.importer import import_stock_list
from data.updater import update_stock_batch


def main():
    init_db()
    db = SessionLocal()
    try:
        # Step 1: Import stock list
        print("[1/3] Importing stock codes...")
        new = import_stock_list(db)
        print(f"  -> {new} new stocks imported")

        # Step 2: Update kline data
        limit = int(sys.argv[1]) if len(sys.argv) > 1 else 100
        print(f"[2/3] Updating kline + capital flow for {limit} stocks...")
        stats = update_stock_batch(db, limit=limit)
        print(f"  -> kline rows: {stats['kline_rows']}, flow rows: {stats['flow_rows']}")

        # Step 3: Summary
        from models import Stock, DailyKline, CapitalFlow
        sc = db.query(Stock).count()
        kc = db.query(DailyKline).count()
        fc = db.query(CapitalFlow).count()
        print(f"[3/3] Done! Stocks: {sc}, Klines: {kc}, Flows: {fc}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
