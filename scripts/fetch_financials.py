"""Fetch financial data from Tonghuashun (THS) for all stocks."""
import sys, os, json, time, traceback
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import SessionLocal, init_db
from models import Stock, Financial
from sqlalchemy import text
from sqlalchemy.dialects.sqlite import insert as sqlite_insert


def fetch_one(code):
    try:
        import akshare as ak
        df = ak.stock_financial_abstract_ths(symbol=code)
        if df.empty:
            return None
        df = df.sort_values(by=df.columns[0], ascending=False)
        row = df.iloc[0]
        vals = {}
        for idx, name in [(0, "report_date"), (2, "net_profit_yoy"),
                          (6, "revenue_yoy"), (8, "bvs"),
                          (13, "gross_margin"), (14, "roe")]:
            v = row.iloc[idx]
            if v is None or v is False:
                continue
            if name == "report_date":
                vals[name] = str(v)
            elif isinstance(v, (int, float)):
                vals[name] = float(v)
            else:
                try:
                    cleaned = str(v).replace("\u0025", "").strip()
                    vals[name] = float(cleaned)
                except (ValueError, TypeError):
                    pass
        if "report_date" not in vals:
            return None
        # Calculate TTM EPS
        eps_map = {}
        for i in range(len(df)):
            d = str(df.iloc[i, 0])
            e = df.iloc[i, 7]
            if e is not None and e is not False:
                try:
                    eps_map[d] = float(str(e).replace("%", "").strip())
                except:
                    pass
        if eps_map:
            ful = None
            for d, e in eps_map.items():
                if d.endswith("-12-31"):
                    ful = (d, e)
                    break
            lat = list(eps_map.keys())[0]
            le = eps_map[lat]
            sd = str(int(lat[:4]) - 1) + lat[4:]
            se = eps_map.get(sd)
            if ful and se is not None:
                vals["eps"] = ful[1] + le - se
            elif ful:
                vals["eps"] = ful[1]
            else:
                vals["eps"] = le
        vals["code"] = code
        return vals
    except Exception:
        traceback.print_exc()
        return None


def compute_pe_pb(db, code, eps, bvs):
    if eps is None and bvs is None:
        return None, None
    try:
        close = db.execute(
            text("SELECT close FROM daily_kline WHERE code = :c ORDER BY date DESC LIMIT 1"),
            {"c": code}
        ).scalar()
        if close is None or close == 0:
            return None, None
        pe = round(float(close) / eps, 2) if eps > 0 else None
        pb = round(float(close) / bvs, 2) if bvs > 0 else None
        return pe, pb
    except Exception:
        return None, None


def main():
    init_db()
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    offset = int(sys.argv[2]) if len(sys.argv) > 2 else 0

    db = SessionLocal()
    try:
        total = db.query(Stock).count()
        existing = db.execute(text("SELECT COUNT(DISTINCT code) FROM financials")).scalar() or 0
        print(f"Stocks: {total}, with financials: {existing}")

        stocks = db.query(Stock).order_by(Stock.code).limit(limit).offset(offset).all()
        print(f"Processing {len(stocks)} stocks...")

        ok = 0
        for i, s in enumerate(stocks):
            result = fetch_one(s.code)
            if result:
                pe, pb = compute_pe_pb(db, s.code, result.get("eps"), result.get("bvs"))
                try:
                    stmt = (
                        sqlite_insert(Financial)
                        .values(
                            code=s.code,
                            report_date=result["report_date"],
                            pe_ttm=pe,
                            pb=pb,
                            roe=result.get("roe"),
                            revenue_yoy=result.get("revenue_yoy"),
                            net_profit_yoy=result.get("net_profit_yoy"),
                            gross_margin=result.get("gross_margin"),
                            eps=result.get("eps"),
                            bps=result.get("bvs"),
                        )
                        .on_conflict_do_update(
                            index_elements=["code", "report_date"],
                            set_={
                                "pe_ttm": pe,
                                "pb": pb,
                                "roe": result.get("roe"),
                                "revenue_yoy": result.get("revenue_yoy"),
                                "net_profit_yoy": result.get("net_profit_yoy"),
                                "gross_margin": result.get("gross_margin"),
                                "eps": result.get("eps"),
                                "bps": result.get("bvs"),
                            },
                        )
                    )
                    db.execute(stmt)
                    db.commit()
                    ok += 1
                except Exception as e:
                    db.rollback()
            if (i + 1) % 10 == 0 or i == len(stocks) - 1:
                print(f"  {i+1}/{len(stocks)} done ({ok} ok)")
            time.sleep(0.5)

        print(f"Done! {ok}/{len(stocks)} imported")
    finally:
        db.close()


if __name__ == "__main__":
    main()
