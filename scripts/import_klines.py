"""Import kline JSON files from data_cache/klines into SQLite database."""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pathlib import Path
from database import SessionLocal, init_db
from models import DailyKline
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

KLINE_DIR = Path(__file__).resolve().parent.parent / "data_cache" / "klines"


def main():
    init_db()
    kline_files = sorted(KLINE_DIR.glob("*.json"))
    if not kline_files:
        print("No kline JSON files found in data_cache/klines/")
        print("Run: node scripts/node_fetch_data.js [count]")
        return

    db = SessionLocal()
    total = 0
    errors = 0
    try:
        for f in kline_files:
            code = f.stem
            records = json.loads(f.read_text(encoding="utf-8"))
            count = 0
            for r in records:
                stmt = (
                    sqlite_insert(DailyKline)
                    .values(
                        code=code,
                        date=r["date"],
                        open=r["open"],
                        high=r["high"],
                        low=r["low"],
                        close=r["close"],
                        volume=r["volume"],
                        amount=r["amount"],
                        turnover_rate=r.get("turnover_rate", 0),
                        amplitude=r.get("amplitude", 0),
                        pct_change=r.get("pct_change", 0),
                    )
                    .on_conflict_do_update(
                        index_elements=["code", "date"],
                        set_={
                            "close": r["close"],
                            "volume": r["volume"],
                            "amount": r["amount"],
                            "turnover_rate": r.get("turnover_rate", 0),
                            "pct_change": r.get("pct_change", 0),
                        },
                    )
                )
                db.execute(stmt)
                count += 1
            db.commit()
            total += count
            if (len(kline_files) - errors) % 20 == 0:
                print(f"  Imported {code}: {count} rows ({total} total)")
        print(f"\nDone! {len(kline_files)} files processed, {total} kline rows imported ({errors} errors)")
    except Exception as e:
        db.rollback()
        print(f"Error: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
