"""Add explicit indexes for daily_kline, capital_flow, financials tables.

Usage:
    python scripts/migrate_indexes.py
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import engine
from sqlalchemy import text

INDEXES = {
    "ix_daily_kline_code": (
        "CREATE INDEX IF NOT EXISTS ix_daily_kline_code "
        "ON daily_kline (code)"
    ),
    "ix_daily_kline_code_date": (
        "CREATE INDEX IF NOT EXISTS ix_daily_kline_code_date "
        "ON daily_kline (code, date)"
    ),
    "ix_capital_flow_code": (
        "CREATE INDEX IF NOT EXISTS ix_capital_flow_code "
        "ON capital_flow (code)"
    ),
    "ix_financials_code": (
        "CREATE INDEX IF NOT EXISTS ix_financials_code "
        "ON financials (code)"
    ),
}


def main():
    print("[Migrate] Adding explicit indexes...")
    with engine.connect() as conn:
        for name, sql in INDEXES.items():
            try:
                conn.execute(text(sql))
                print(f"  [OK] {name}")
            except Exception as e:
                print(f"  [FAIL] {name}: {e}")
        conn.commit()

    # Verify
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT name FROM sqlite_master "
                "WHERE type='index' AND name LIKE 'ix_%'"
            )
        ).fetchall()
        print(f"  Now {len(rows)} explicit indexes: {[r[0] for r in rows]}")
    print("[Migrate] Done.")


if __name__ == "__main__":
    main()
