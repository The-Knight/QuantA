"""Backfill eps/bps for existing financials rows.

Reads the latest financial report from AKShare and writes eps + bps
into the financials table.  Runs per-stock with UPSERT so existing
rows are updated in-place.

Usage:
    python scripts/backfill_eps_bps.py              # all stocks
    python scripts/backfill_eps_bps.py --limit 50   # first 50 stocks
"""

import sys, os, time, traceback

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# ---- proxy patch ----
# ---- proxy patch ----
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
# ---- end proxy patch ----

import argparse
import pandas as pd
import numpy as np
from sqlalchemy import text

from database import SessionLocal, init_db
from models import Stock, Financial


def main():
    parser = argparse.ArgumentParser(
        description="Derive eps/bps from existing pe_ttm/pb + latest close price."
    )
    parser.add_argument("--limit", type=int, default=0, help="Max stocks to process")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()

    try:
        print("[1/3] Loading financials with pe_ttm and pb...")
        fin_rows = db.execute(
            text("SELECT code, report_date, pe_ttm, pb FROM financials "
                 "WHERE pe_ttm IS NOT NULL AND pe_ttm > 0 AND pb IS NOT NULL AND pb > 0")
        ).fetchall()
        print(f"  {len(fin_rows)} financials rows with valid PE/PB")

        # Restrict by limit
        if args.limit > 0:
            fin_rows = fin_rows[:args.limit]

        codes = list({r[0] for r in fin_rows})
        print(f"[2/3] Loading latest close price for {len(codes)} unique stocks...")
        placeholders = ",".join(f":c{i}" for i in range(len(codes)))
        params = {f"c{i}": c for i, c in enumerate(codes)}
        kline_rows = db.execute(
            text(f"""
                SELECT code, close FROM daily_kline
                WHERE code IN ({placeholders})
                AND date = (SELECT MAX(date) FROM daily_kline AS dk2 WHERE dk2.code = daily_kline.code)
            """),
            params,
        ).fetchall()
        close_map = {r[0]: r[1] for r in kline_rows}
        print(f"  Got close prices for {len(close_map)} stocks")

        print(f"[3/3] Computing eps/bps and updating database...")
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        updated = 0
        for fin in fin_rows:
            code, report_date, pe_ttm, pb = fin
            close = close_map.get(code)
            if close is None or close <= 0:
                continue
            eps = round(float(close) / float(pe_ttm), 4) if pe_ttm else None
            bps = round(float(close) / float(pb), 4) if pb else None
            if eps is None and bps is None:
                continue

            stmt = (
                sqlite_insert(Financial)
                .values(code=code, report_date=report_date, eps=eps, bps=bps)
                .on_conflict_do_update(
                    index_elements=["code", "report_date"],
                    set_={"eps": eps, "bps": bps},
                )
            )
            db.execute(stmt)
            updated += 1

        db.commit()

        filled_eps = db.execute(text("SELECT COUNT(*) FROM financials WHERE eps IS NOT NULL")).scalar()
        filled_bps = db.execute(text("SELECT COUNT(*) FROM financials WHERE bps IS NOT NULL")).scalar()
        print(f"\nDone! {updated} rows updated")
        print(f"Financials with eps: {filled_eps}, with bps: {filled_bps} (out of {len(fin_rows)} processed)")

    finally:
        db.close()


if __name__ == "__main__":
    main()
