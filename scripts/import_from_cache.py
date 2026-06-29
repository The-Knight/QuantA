"""Import stock codes from local cache (data_cache/stocks.json) into DB."""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pathlib import Path
from database import SessionLocal, init_db
from models import Stock

CACHE = Path(__file__).resolve().parent.parent / "data_cache" / "stocks.json"


def main():
    init_db()
    data = json.load(open(CACHE, encoding="utf-8"))
    db = SessionLocal()
    count = 0
    try:
        for item in data:
            code = str(item["code"]).zfill(6)
            name = item.get("name", "")
            market = item.get("market", "sz")
            exists = db.query(Stock).filter(Stock.code == code).first()
            if not exists:
                db.add(Stock(code=code, name=name, market=market))
                count += 1
        db.commit()
        total = db.query(Stock).count()
        print(f"Imported {count} new stocks. Total in DB: {total}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
