"""Command-line stock screener."""

import sys, os, argparse
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import SessionLocal
from models import Stock, DailyKline, CapitalFlow, Financial
from analysis.scoring import compute_factor_scores
import pandas as pd


def main():
    parser = argparse.ArgumentParser(description="A-share multi-factor screener")
    parser.add_argument("--top", type=int, default=10, help="Number of results")
    parser.add_argument("--industry", type=str, default=None, help="Filter by industry")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        q = db.query(Stock)
        if args.industry:
            q = q.filter(Stock.industry.contains(args.industry))
        stocks = q.all()
        if not stocks:
            print("No stocks found.")
            return

        codes = [s.code for s in stocks]
        code_name = {s.code: s.name for s in stocks}
        code_ind = {s.code: s.industry for s in stocks}

        fins = db.query(Financial).filter(Financial.code.in_(codes)).all()
        df_fin = pd.DataFrame([{
            "code": f.code, "report_date": f.report_date,
            "pe_ttm": f.pe_ttm, "pb": f.pb, "roe": f.roe,
            "revenue_yoy": f.revenue_yoy, "net_profit_yoy": f.net_profit_yoy,
        } for f in fins]) if fins else pd.DataFrame()

        kl = db.query(DailyKline).filter(DailyKline.code.in_(codes)).all()
        df_kl = pd.DataFrame([{
            "code": k.code, "date": k.date, "close": k.close,
            "volume": k.volume, "turnover_rate": k.turnover_rate,
            "pct_change": k.pct_change,
        } for k in kl]) if kl else pd.DataFrame()

        flows = db.query(CapitalFlow).filter(CapitalFlow.code.in_(codes)).all()
        df_fl = pd.DataFrame([{
            "code": f.code, "date": f.date, "main_net_inflow": f.main_net_inflow,
        } for f in flows]) if flows else pd.DataFrame()

        scores = compute_factor_scores(df_fin, df_kl, df_fl)
        scores = scores.head(args.top)

        header = f"{'#':>3} {'Code':>6} {'Name':<8} {'Industry':<10} {'Close':>8} {'Pct%':>7} {'Score':>7}"
        print(header)
        print("-" * len(header))
        for _, row in scores.iterrows():
            c = row["code"]
            kl_latest = df_kl[df_kl["code"] == c].sort_values("date").tail(1)
            close = f"{kl_latest['close'].values[0]:.2f}" if len(kl_latest) else "--"
            pct = f"{kl_latest['pct_change'].values[0]:.2f}" if len(kl_latest) else "--"
            print(f"{int(row['rank']):>3} {c:>6} {code_name.get(c,''):<8} "
                  f"{(code_ind.get(c,'') or ''):<10} {close:>8} {pct:>7} "
                  f"{row['composite_score']:>7.3f}")
        print(f"\nTotal stocks scanned: {len(stocks)}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
