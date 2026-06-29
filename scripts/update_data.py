"""Daily data update script."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import SessionLocal
from data.importer import import_stock_list
from data.updater import update_stock_batch


def main():
    db = SessionLocal()
    try:
        # Import new stocks first
        print("Importing new stocks...")
        new = import_stock_list(db)
        print(f"  New stocks added: {new}")

        # Update kline + capital flow
        limit = int(sys.argv[1]) if len(sys.argv) > 1 else 50
        print(f"Updating kline + capital flow for {limit} stocks...")
        stats = update_stock_batch(db, limit=limit)
        print(f"  Done: {stats}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
