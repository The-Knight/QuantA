"""
Re-fetch financial data and compute correct TTM EPS/BPS.

Standalone script that fetches raw THS data, correctly calculates
TTM EPS (not latest-period EPS), and updates the financials table.

Usage:
    python scripts/refetch_eps_ttm.py --code 600379          # single stock
    python scripts/refetch_eps_ttm.py --limit 50             # first 50 stocks
    python scripts/refetch_eps_ttm.py                        # ALL stocks
"""
import sys, os, time, traceback

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# ---- proxy patch ----
os.environ.pop("HTTP_PROXY", None); os.environ.pop("HTTPS_PROXY", None)
os.environ.pop("http_proxy", None); os.environ.pop("https_proxy", None)
os.environ["NO_PROXY"] = "*"
import requests
_orig_init = requests.Session.__init__
def _patched_init(self, *a, **kw):
    _orig_init(self, *a, **kw); self.trust_env = False
requests.Session.__init__ = _patched_init
# ---- end proxy patch ----

import argparse
import akshare as ak
import pandas as pd
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy import text
from database import SessionLocal, init_db
from models import Stock, Financial


def compute_ttm_eps(df: pd.DataFrame) -> tuple[float, float, float]:
    """Return (ttm_eps, bvs, latest_report_date) from THS financial DataFrame.

    Columns of df:
      [0] 报告期, [1]净利润, [2]净利润同比增长率, [3]扣非净利润,
      [4]扣非净利润同比增长率, [5]营业总收入, [6]营业总收入同比增长率,
      [7]基本每股收益, [8]每股净资产, ..., [13]销售毛利率, [14]净资产收益率

    TTM EPS = latest_full_year_EPS + latest_period_EPS - same_period_last_year_EPS
    """
    # Build eps_map: {report_date: basic_eps}
    eps_map = {}
    for i in range(len(df)):
        d = df.iloc[i, 0]
        e = df.iloc[i, 7]
        if e is not None and e is not False:
            try:
                eps_map[str(d)] = float(str(e).replace("%", "").strip())
            except (ValueError, TypeError):
                pass
    if not eps_map:
        return None, None, None

    dates = sorted(eps_map.keys(), reverse=True)
    latest_d = dates[0]          # e.g. "2026-03-31"
    le = eps_map[latest_d]

    # Find full-year entries
    fy_entries = [(d, v) for d, v in eps_map.items() if d.endswith("-12-31")]
    fy_entries.sort(reverse=True)

    # Latest full year
    ful = fy_entries[0] if fy_entries else None

    # Same period last year
    sd = str(int(latest_d[:4]) - 1) + latest_d[4:]  # e.g. "2025-03-31"
    se = eps_map.get(sd)

    if ful and se is not None:
        ttm_eps = round(ful[1] + le - se, 4)
    elif ful:
        ttm_eps = round(ful[1], 4)
    else:
        ttm_eps = round(le, 4)

    # BVS: latest period's 每股净资产 (column 8)
    bvs = df.iloc[0, 8]
    if bvs is not None and bvs is not False:
        try:
            bvs = float(str(bvs).replace("%", "").strip())
        except (ValueError, TypeError):
            bvs = None

    return ttm_eps, bvs, latest_d


def main():
    parser = argparse.ArgumentParser(description="Re-fetch TTM EPS from AKShare")
    parser.add_argument("--code", type=str, default=None, help="Single stock code")
    parser.add_argument("--limit", type=int, default=0, help="Max stocks")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()

    try:
        if args.code:
            stocks = db.query(Stock).filter(Stock.code == args.code).all()
        else:
            q = db.query(Stock).order_by(Stock.code)
            if args.limit > 0:
                q = q.limit(args.limit)
            stocks = q.all()

        print(f"Processing {len(stocks)} stocks...")
        ok, fail = 0, 0

        for i, s in enumerate(stocks):
            try:
                df = ak.stock_financial_abstract_ths(symbol=s.code)
                if df.empty:
                    fail += 1
                    continue
                df = df.sort_values(by=df.columns[0], ascending=False)

                ttm_eps, bvs, report_date = compute_ttm_eps(df)
                if ttm_eps is None:
                    fail += 1
                    if (i + 1) % 20 == 0:
                        print(f"  {i+1}/{len(stocks)}  ok={ok}  fail={fail} (no eps data)")
                    continue

                # Compute PE / PB from latest close
                close = db.execute(
                    text("SELECT close FROM daily_kline WHERE code=:c ORDER BY date DESC LIMIT 1"),
                    {"c": s.code}
                ).scalar()

                pe = round(float(close) / ttm_eps, 2) if close and ttm_eps > 0 else None
                pb = round(float(close) / bvs, 2) if close and bvs and bvs > 0 else None

                stmt = (
                    sqlite_insert(Financial)
                    .values(
                        code=s.code, report_date=report_date,
                        pe_ttm=pe, pb=pb,
                        eps=ttm_eps, bps=bvs,
                    )
                    .on_conflict_do_update(
                        index_elements=["code", "report_date"],
                        set_={"pe_ttm": pe, "pb": pb, "eps": ttm_eps, "bps": bvs},
                    )
                )
                db.execute(stmt)
                db.commit()
                ok += 1
                time.sleep(0.5)

            except Exception as e:
                db.rollback()
                fail += 1
                print(f"  [{s.code}] Error: {e}")

            if (i + 1) % 20 == 0 or i == len(stocks) - 1:
                print(f"  {i+1}/{len(stocks)}  ok={ok}  fail={fail}")

        print(f"\nDone! {ok} ok, {fail} failed")

    finally:
        db.close()


if __name__ == "__main__":
    main()
