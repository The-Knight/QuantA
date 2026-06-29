"""Batch update: incremental kline, capital flow, financials."""

from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from models import Stock, DailyKline, CapitalFlow, Financial
from data.fetcher import fetch_kline, fetch_capital_flow
import pandas as pd


def _latest_date(db: Session, code: str) -> str | None:
    """Return the latest date for a stock in daily_kline, or None."""
    row = (
        db.query(DailyKline.date)
        .filter(DailyKline.code == code)
        .order_by(DailyKline.date.desc())
        .first()
    )
    return row[0] if row else None


def update_kline(db: Session, code: str, market: str = "sz") -> int:
    """Fetch and upsert kline data for one stock. Returns rows inserted/updated."""
    latest = _latest_date(db, code)
    if latest:
        start = datetime.strptime(latest, "%Y-%m-%d") + timedelta(days=1)
        start_str = start.strftime("%Y%m%d")
    else:
        start_str = (datetime.now() - timedelta(days=365 * 3)).strftime("%Y%m%d")

    df = fetch_kline(code, start_date=start_str)
    if df.empty:
        return 0

    rows = 0
    for _, r in df.iterrows():
        stmt = (
            sqlite_insert(DailyKline)
            .values(code=r["code"], date=r["date"], open=r["open"],
                    high=r["high"], low=r["low"], close=r["close"],
                    volume=r["volume"], amount=r["amount"],
                    turnover_rate=r["turnover_rate"],
                    amplitude=r["amplitude"], pct_change=r["pct_change"])
            .on_conflict_do_update(
                index_elements=["code", "date"],
                set_={"close": r["close"], "volume": r["volume"],
                       "amount": r["amount"], "turnover_rate": r["turnover_rate"],
                       "pct_change": r["pct_change"]},
            )
        )
        db.execute(stmt)
        rows += 1
    db.commit()
    return rows


def update_capital_flow(db: Session, code: str, market: str = "sz") -> int:
    """Fetch and upsert capital flow data for one stock."""
    df = fetch_capital_flow(code, market=market)
    if df.empty:
        return 0

    rows = 0
    for _, r in df.iterrows():
        vals = {k: (r[k] if k in r.index else None)
                for k in ["main_net_inflow", "super_large_inflow",
                           "large_inflow", "medium_inflow", "small_inflow"]}
        stmt = (
            sqlite_insert(CapitalFlow)
            .values(code=r["code"], date=r["date"], **vals)
            .on_conflict_do_update(index_elements=["code", "date"], set_=vals)
        )
        db.execute(stmt)
        rows += 1
    db.commit()
    return rows


def update_financials_from_kline(db: Session, code: str) -> int:
    """Extract basic financial info from kline data.

    NOTE: For a full MVP we derive PE/PB from spot data or kline.
    A proper approach uses stock_financial_analysis_indicator, but it is slow.
    This placeholder stores a stub so scoring can work.
    """
    existing = db.query(Financial).filter(Financial.code == code).first()
    if existing:
        return 0
    fin = Financial(
        code=code, report_date="2024-12-31",
        pe_ttm=None, pb=None, roe=None,
        revenue_yoy=None, net_profit_yoy=None, gross_margin=None,
    )
    db.add(fin)
    db.commit()
    return 1


def update_stock_batch(db: Session, limit: int = 50) -> dict:
    """Update kline + capital flow for a batch of stocks. Returns stats."""
    stocks = db.query(Stock).limit(limit).all()
    stats = {"stocks": len(stocks), "kline_rows": 0, "flow_rows": 0}
    for s in stocks:
        stats["kline_rows"] += update_kline(db, s.code, s.market)
        stats["flow_rows"] += update_capital_flow(db, s.code, s.market)
    return stats
