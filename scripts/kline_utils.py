"""Shared kline utilities."""

import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from models import DailyKline


def upsert_batch(db, rows: list[dict]):
    """Batch UPSERT kline rows.

    SQLite caps bound parameters at 999 per statement, so large batches are
    split into chunks of 100 rows (11 cols = 1100 params -> use 90 to stay
    safely under the limit). A fresh statement is built per chunk:
    Insert.values() MERGES on repeated calls, so reusing one statement
    would grow instead of shrink the SQL.
    """
    if not rows:
        return
    CHUNK = 90
    for i in range(0, len(rows), CHUNK):
        chunk = rows[i:i + CHUNK]
        stmt = sqlite_insert(DailyKline)
        stmt = stmt.values(chunk)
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
