"""JSON API routes for ECharts and AJAX calls."""

import json
from datetime import datetime
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel

from database import get_db
from models import Stock, DailyKline, CapitalFlow, Financial, BacktestResult
from analysis.technical import calc_all_indicators, calc_macd, calc_rsi, calc_kdj
from analysis.scoring import compute_factor_scores
from strategy.backtest import run_backtest
from strategy.presets import get_strategy, list_strategies

router = APIRouter()


# ---------- Stock search ----------

@router.get("/search")
def search_stocks(q: str = Query(""), db: Session = Depends(get_db)):
    if not q:
        return []
    rows = (
        db.query(Stock)
        .filter((Stock.code.contains(q)) | (Stock.name.contains(q)))
        .limit(20)
        .all()
    )
    return [{"code": s.code, "name": s.name, "market": s.market} for s in rows]


# ---------- Kline + indicators ----------

@router.get("/kline/{code}")
def get_kline(code: str, days: int = 250, db: Session = Depends(get_db)):
    rows = (
        db.query(DailyKline)
        .filter(DailyKline.code == code)
        .order_by(DailyKline.date.desc())
        .limit(days)
        .all()
    )
    if not rows:
        return {"error": "no data"}

    import pandas as pd
    data = pd.DataFrame([{
        "date": r.date, "open": r.open, "close": r.close,
        "high": r.high, "low": r.low, "volume": r.volume,
        "amount": r.amount, "turnover_rate": r.turnover_rate,
        "pct_change": r.pct_change,
    } for r in reversed(rows)])

    data = calc_all_indicators(data).fillna(0)

    result = {
        "dates": data["date"].tolist(),
        "ohlc": data[["open", "close", "low", "high"]].values.tolist(),
        "volumes": data["volume"].tolist(),
        "pct_changes": data["pct_change"].tolist(),
        "ma5": data["ma5"].round(2).tolist(),
        "ma10": data["ma10"].round(2).tolist(),
        "ma20": data["ma20"].round(2).tolist(),
        "ma60": data["ma60"].round(2).tolist(),
        "boll_upper": data["boll_upper"].round(2).tolist(),
        "boll_mid": data["boll_mid"].round(2).tolist(),
        "boll_lower": data["boll_lower"].round(2).tolist(),
        "dif": data["dif"].round(4).tolist(),
        "dea": data["dea"].round(4).tolist(),
        "macd": data["macd"].round(4).tolist(),
        "rsi6": data["rsi6"].round(2).tolist(),
        "rsi12": data["rsi12"].round(2).tolist(),
        "k": data["k"].round(2).tolist(),
        "d": data["d"].round(2).tolist(),
        "j": data["j"].round(2).tolist(),
    }

    # Latest stock info
    stock = db.query(Stock).filter(Stock.code == code).first()
    result["stock"] = {
        "code": code,
        "name": stock.name if stock else code,
        "industry": stock.industry if stock else "",
    }
    if len(rows) > 0:
        r0 = rows[0]
        result["latest"] = {
            "close": r0.close, "open": r0.open,
            "high": r0.high, "low": r0.low,
            "pct_change": r0.pct_change, "volume": r0.volume,
            "turnover_rate": r0.turnover_rate,
        }

    # Latest financials
    fin = db.query(Financial).filter(Financial.code == code).order_by(Financial.report_date.desc()).first()
    if fin:
        result["financial"] = {
            "pe_ttm": fin.pe_ttm, "pb": fin.pb, "roe": fin.roe,
            "revenue_yoy": fin.revenue_yoy, "net_profit_yoy": fin.net_profit_yoy,
        }

    return result


# ---------- Minute data (time-sharing chart) ----------

@router.get("/minute/{code}")
def get_minute(code: str):
    """获取分时数据（来自腾讯财经API）"""
    try:
        import requests
        prefix = "sh" if code.startswith("6") else "sz"
        symbol = f"{prefix}{code}"
        url = f"https://web.ifzq.gtimg.cn/appstock/app/minute/query?code={symbol}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        if r.status_code != 200:
            return {"error": "request failed"}
        data = r.json()
        stock_data = data.get("data", {}).get(symbol, {}).get("data", {})
        if not stock_data:
            return {"error": "no data"}
        records = stock_data.get("data", [])
        prev_close = None
        # Get prev close from qt data
        qt = data.get("data", {}).get(symbol, {}).get("qt", {}).get(symbol, [])
        if len(qt) > 4:
            try:
                prev_close = float(qt[4])
            except (ValueError, IndexError):
                pass
        times, prices, volumes, amounts = [], [], [], []
        for rec in records:
            parts = rec.split()
            if len(parts) >= 4:
                times.append(parts[0])
                prices.append(float(parts[1]))
                volumes.append(int(parts[2]))
                amounts.append(float(parts[3]))
        # Convert cumulative values to per-minute values
        for i in range(len(volumes) - 1, 0, -1):
            volumes[i] = max(0, volumes[i] - volumes[i - 1])
            amounts[i] = max(0.0, amounts[i] - amounts[i - 1])
        return {
            "times": times,
            "prices": prices,
            "volumes": volumes,
            "amounts": amounts,
            "prev_close": prev_close,
            "date": stock_data.get("date", ""),
        }
    except Exception as e:
        return {"error": str(e)}


# ---------- Capital flow ----------

@router.get("/fund_flow/{code}")
def get_fund_flow(code: str, days: int = 20, db: Session = Depends(get_db)):
    rows = (
        db.query(CapitalFlow)
        .filter(CapitalFlow.code == code)
        .order_by(CapitalFlow.date.desc())
        .limit(days)
        .all()
    )
    rows = list(reversed(rows))
    return {
        "dates": [r.date for r in rows],
        "main_net": [r.main_net_inflow for r in rows],
        "super_large": [r.super_large_inflow for r in rows],
        "large": [r.large_inflow for r in rows],
        "medium": [r.medium_inflow for r in rows],
        "small": [r.small_inflow for r in rows],
    }


# ---------- Screener ----------

class ScreenRequest(BaseModel):
    industry: str | None = None
    top_n: int = 30
    weights: dict | None = None


@router.post("/screen")
def run_screen(req: ScreenRequest, db: Session = Depends(get_db)):
    # Get stocks
    q = db.query(Stock)
    if req.industry:
        q = q.filter(Stock.industry == req.industry)
    stocks = q.all()
    if not stocks:
        return {"results": [], "total": 0}

    codes = [s.code for s in stocks]
    code_name = {s.code: s.name for s in stocks}
    code_industry = {s.code: s.industry for s in stocks}

    import pandas as pd

    # Financials
    fins = db.query(Financial).filter(Financial.code.in_(codes)).all()
    df_fin = pd.DataFrame([{
        "code": f.code, "report_date": f.report_date,
        "pe_ttm": f.pe_ttm, "pb": f.pb, "roe": f.roe,
        "revenue_yoy": f.revenue_yoy, "net_profit_yoy": f.net_profit_yoy,
    } for f in fins]) if fins else pd.DataFrame()

    # Kline (latest data)
    kl = db.query(DailyKline).filter(DailyKline.code.in_(codes)).all()
    df_kl = pd.DataFrame([{
        "code": k.code, "date": k.date, "close": k.close,
        "volume": k.volume, "turnover_rate": k.turnover_rate,
        "pct_change": k.pct_change,
    } for k in kl]) if kl else pd.DataFrame()

    # Capital flow
    flows = db.query(CapitalFlow).filter(CapitalFlow.code.in_(codes)).all()
    df_fl = pd.DataFrame([{
        "code": f.code, "date": f.date, "main_net_inflow": f.main_net_inflow,
    } for f in flows]) if flows else pd.DataFrame()

    scores = compute_factor_scores(df_fin, df_kl, df_fl, weights=req.weights)
    scores = scores.head(req.top_n)

    # Enrich with stock info
    results = []
    for _, row in scores.iterrows():
        c = row["code"]
        # latest kline
        latest_kl = df_kl[df_kl["code"] == c].sort_values("date").tail(1)
        close = latest_kl["close"].values[0] if len(latest_kl) else None
        pct = latest_kl["pct_change"].values[0] if len(latest_kl) else None
        results.append({
            "code": c,
            "name": code_name.get(c, c),
            "industry": code_industry.get(c, ""),
            "close": round(float(close), 2) if close is not None else None,
            "pct_change": round(float(pct), 2) if pct is not None else None,
            "composite_score": round(float(row["composite_score"]), 3),
            "rank": int(row["rank"]),
            "pe_score": round(float(row["pe_score"]), 3),
            "pb_score": round(float(row["pb_score"]), 3),
            "roe_score": round(float(row["roe_score"]), 3),
            "revenue_growth_score": round(float(row["revenue_growth_score"]), 3),
            "profit_growth_score": round(float(row["profit_growth_score"]), 3),
            "main_fund_flow_score": round(float(row["main_fund_flow_score"]), 3),
            "turnover_anomaly_score": round(float(row["turnover_anomaly_score"]), 3),
        })
    return {"results": results, "total": len(stocks)}


# ---------- Backtest ----------

class BacktestRequest(BaseModel):
    code: str
    strategy: str
    params: dict | None = None
    start_date: str = "2023-01-01"
    end_date: str = "2026-12-31"
    initial_capital: float = 1_000_000
    trade_on: str = "next_open"   # next_open: signal T -> execute T+1 open; close: same-day close
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    trailing_stop_pct: float | None = None
    stamp_tax: float | None = None       # None -> config default
    min_commission: float | None = None  # None -> config default


class PortfolioBacktestRequest(BaseModel):
    codes: list[str] | None = None       # manual stock list
    top_n: int | None = None             # auto-pick top N by factor score
    weights: dict | None = None          # screener weights for top_n mode
    industry: str | None = None          # industry filter for top_n mode
    strategy: str = "dual_ma"
    params: dict | None = None
    start_date: str = "2023-01-01"
    end_date: str = "2026-12-31"
    initial_capital: float = 1_000_000
    trade_on: str = "next_open"
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    trailing_stop_pct: float | None = None


@router.post("/portfolio_backtest")
def run_portfolio_backtest_api(req: PortfolioBacktestRequest, db: Session = Depends(get_db)):
    """Equal-weight portfolio backtest. Either pass `codes` explicitly or
    set `top_n` to auto-pick the highest-scoring stocks (same factor engine
    as /api/screen)."""
    import pandas as pd
    from analysis.scoring import compute_factor_scores
    from strategy.portfolio import run_portfolio_backtest
    from config import DEFAULT_STAMP_TAX, DEFAULT_MIN_COMMISSION

    # 1) Determine member codes
    codes = list(req.codes) if req.codes else []
    if not codes and req.top_n:
        q = db.query(Stock)
        if req.industry:
            q = q.filter(Stock.industry == req.industry)
        pool = q.all()
        pool_codes = [s.code for s in pool]
        if not pool_codes:
            return {"error": "no stocks match filter"}
        # Factor scoring only needs the latest ~120 days of kline/flow
        # (5-day flow, turnover anomaly windows); pulling the full history
        # (millions of rows) makes this endpoint time out.
        from datetime import datetime, timedelta
        latest_date = db.query(DailyKline.date).order_by(DailyKline.date.desc()).first()
        latest_date = latest_date[0] if latest_date else datetime.now().strftime("%Y-%m-%d")
        min_date = (datetime.strptime(latest_date, "%Y-%m-%d") - timedelta(days=120)).strftime("%Y-%m-%d")
        fins = db.query(Financial).filter(Financial.code.in_(pool_codes)).all()
        kl = (db.query(DailyKline)
              .filter(DailyKline.code.in_(pool_codes), DailyKline.date >= min_date)
              .all())
        fl = (db.query(CapitalFlow)
              .filter(CapitalFlow.code.in_(pool_codes), CapitalFlow.date >= min_date)
              .all())
        df_fin = pd.DataFrame([{"code": f.code, "report_date": f.report_date,
                                "pe_ttm": f.pe_ttm, "pb": f.pb, "roe": f.roe,
                                "revenue_yoy": f.revenue_yoy,
                                "net_profit_yoy": f.net_profit_yoy} for f in fins]) if fins else pd.DataFrame()
        df_kl = pd.DataFrame([{"code": k.code, "date": k.date, "close": k.close,
                               "volume": k.volume, "turnover_rate": k.turnover_rate,
                               "pct_change": k.pct_change} for k in kl]) if kl else pd.DataFrame()
        df_fl = pd.DataFrame([{"code": f.code, "date": f.date,
                               "main_net_inflow": f.main_net_inflow} for f in fl]) if fl else pd.DataFrame()
        scores = compute_factor_scores(df_fin, df_kl, df_fl, weights=req.weights)
        codes = scores.head(req.top_n)["code"].tolist()

    if not codes:
        return {"error": "provide codes or top_n"}

    # 2) Fetch klines per member
    rows = (db.query(DailyKline)
            .filter(DailyKline.code.in_(codes))
            .filter(DailyKline.date >= req.start_date)
            .filter(DailyKline.date <= req.end_date)
            .order_by(DailyKline.date)
            .all())
    data: dict[str, pd.DataFrame] = {}
    for code in codes:
        sub = [r for r in rows if r.code == code]
        if not sub:
            continue
        data[code] = pd.DataFrame([{
            "date": r.date, "open": r.open, "close": r.close,
            "high": r.high, "low": r.low, "volume": r.volume,
        } for r in sub])

    # 3) Run portfolio
    result = run_portfolio_backtest(
        data, req.strategy, req.params or {}, initial_capital=req.initial_capital,
        trade_on=req.trade_on, stop_loss_pct=req.stop_loss_pct,
        take_profit_pct=req.take_profit_pct, trailing_stop_pct=req.trailing_stop_pct,
        stamp_tax=DEFAULT_STAMP_TAX, min_commission=DEFAULT_MIN_COMMISSION,
    )
    result["codes"] = codes
    return result


@router.post("/backtest")
def run_backtest_api(req: BacktestRequest, db: Session = Depends(get_db)):
    # Fetch kline
    rows = (
        db.query(DailyKline)
        .filter(DailyKline.code == req.code)
        .filter(DailyKline.date >= req.start_date)
        .filter(DailyKline.date <= req.end_date)
        .order_by(DailyKline.date)
        .all()
    )
    if not rows:
        return {"error": "no data for this period"}

    import pandas as pd
    df = pd.DataFrame([{
        "date": r.date, "open": r.open, "close": r.close,
        "high": r.high, "low": r.low, "volume": r.volume,
    } for r in rows])

    strategy_fn = get_strategy(req.strategy)
    if strategy_fn is None:
        return {"error": f"unknown strategy: {req.strategy}"}

    params = req.params or {}
    signals = strategy_fn(df, **params)
    from config import DEFAULT_STAMP_TAX, DEFAULT_MIN_COMMISSION
    result = run_backtest(df, signals, initial_capital=req.initial_capital,
                          trade_on=req.trade_on,
                          stop_loss_pct=req.stop_loss_pct,
                          take_profit_pct=req.take_profit_pct,
                          trailing_stop_pct=req.trailing_stop_pct,
                          stamp_tax=req.stamp_tax if req.stamp_tax is not None else DEFAULT_STAMP_TAX,
                          min_commission=req.min_commission if req.min_commission is not None else DEFAULT_MIN_COMMISSION)

    # Save result
    bt = BacktestResult(
        strategy=req.strategy,
        params=json.dumps(params),
        run_date=datetime.now().strftime("%Y-%m-%d"),
        total_return=result["total_return"],
        annual_return=result["annual_return"],
        max_drawdown=result["max_drawdown"],
        sharpe=result["sharpe"],
        win_rate=result["win_rate"],
        trade_count=result["trade_count"],
        equity_curve=json.dumps(result["equity_curve"]),
    )
    db.add(bt)
    db.commit()

    return {
        "total_return": round(result["total_return"], 2),
        "annual_return": round(result["annual_return"], 2),
        "max_drawdown": round(result["max_drawdown"], 2),
        "sharpe": round(result["sharpe"], 3),
        "win_rate": round(result["win_rate"], 2),
        "trade_count": result["trade_count"],
        "profit_loss_ratio": round(result["profit_loss_ratio"], 2),
        "equity_curve": result["equity_curve"],
        "trades": result["trades"],
    }


@router.get("/strategies")
def get_strategies():
    return list_strategies()


# ---------- Market overview ----------

@router.get("/market_overview")
def market_overview(db: Session = Depends(get_db)):
    from datetime import datetime

    stock_count = db.query(Stock).count()
    kline_count = db.query(DailyKline).count()
    fin_with_pe = db.query(Financial).filter(Financial.pe_ttm.isnot(None)).count()

    # Latest kline date for rankings
    latest_date_row = db.query(DailyKline.date).order_by(DailyKline.date.desc()).first()
    latest_date = latest_date_row[0] if latest_date_row else None

    def _fetch_rankings(order_col, limit=10, extra_filter=None):
        if not latest_date:
            return []
        q = (
            db.query(DailyKline, Stock)
            .join(Stock, DailyKline.code == Stock.code)
            .filter(DailyKline.date == latest_date)
            .filter(DailyKline.pct_change.isnot(None))
        )
        if extra_filter is not None:
            q = q.filter(extra_filter)
        q = q.order_by(order_col).limit(limit)
        return [
            {
                "code": k.code, "name": s.name,
                "industry": s.industry or "",
                "close": round(k.close, 2) if k.close else None,
                "pct_change": round(k.pct_change, 2) if k.pct_change else None,
                "amount": round(k.amount, 2) if k.amount else None,
            }
            for k, s in q.all()
        ]

    return {
        "stock_count": stock_count,
        "kline_records": kline_count,
        "financials_with_pe": fin_with_pe,
        "today": datetime.now().strftime("%Y-%m-%d"),
        "top_gainers": _fetch_rankings(DailyKline.pct_change.desc(), 20),
        "top_losers": _fetch_rankings(DailyKline.pct_change.asc(), 20),
        "top_volume": _fetch_rankings(DailyKline.amount.desc(), 20, DailyKline.amount.isnot(None)),
    }


# ---------- Full rankings ----------

@router.get("/rankings")
def get_rankings(limit: int = 100, db: Session = Depends(get_db)):
    from datetime import datetime
    latest_date_row = db.query(DailyKline.date).order_by(DailyKline.date.desc()).first()
    latest_date = latest_date_row[0] if latest_date_row else None

    def _fetch(order_col, extra_filter=None):
        if not latest_date:
            return []
        q = (
            db.query(DailyKline, Stock)
            .join(Stock, DailyKline.code == Stock.code)
            .filter(DailyKline.date == latest_date)
            .filter(DailyKline.pct_change.isnot(None))
        )
        if extra_filter is not None:
            q = q.filter(extra_filter)
        q = q.order_by(order_col).limit(limit)
        return [
            {
                "code": k.code, "name": s.name,
                "industry": s.industry or "",
                "close": round(k.close, 2) if k.close else None,
                "pct_change": round(k.pct_change, 2) if k.pct_change else None,
                "amount": round(k.amount, 2) if k.amount else None,
            }
            for k, s in q.all()
        ]

    return {
        "today": datetime.now().strftime("%Y-%m-%d"),
        "top_gainers": _fetch(DailyKline.pct_change.desc()),
        "top_losers": _fetch(DailyKline.pct_change.asc()),
        "top_volume": _fetch(DailyKline.amount.desc(), DailyKline.amount.isnot(None)),
    }


# ---------- Index quotes ----------

INDEX_CODES = ["sh000001", "sz399001", "sz399006", "sh000300", "sh000905"]

@router.get("/index_quotes")
def index_quotes():
    try:
        import akshare as ak
        df = ak.stock_zh_index_spot_sina()
        df = df[df["代码"].isin(INDEX_CODES)]
        result = []
        for _, row in df.iterrows():
            result.append({
                "code": row["代码"],
                "name": row["名称"],
                "close": round(float(row["最新价"]), 2) if row["最新价"] else None,
                "change": round(float(row["涨跌额"]), 2) if row["涨跌额"] else None,
                "pct_change": round(float(row["涨跌幅"]), 2) if row["涨跌幅"] else None,
                "volume": int(row["成交量"]) if row["成交量"] else None,
                "amount": round(float(row["成交额"]), 0) if row["成交额"] else None,
            })
        return {"indices": result}
    except Exception as e:
        return {"indices": [], "error": str(e)}


# ---------- Realtime quotes ----------

@router.get("/realtime_quotes")
def realtime_quotes(codes: str = Query(""), db: Session = Depends(get_db)):
    """获取指定股票的实时行情（优先从缓存读取，无缓存时回退到数据库）"""
    from scheduler import get_realtime_cache
    cache = get_realtime_cache()
    if not codes:
        return {"quotes": []}
    code_list = [c.strip().zfill(6) for c in codes.split(",") if c.strip()]
    result = []
    for code in code_list:
        if code in cache:
            result.append(cache[code])
        else:
            # Fallback: join stocks for the name — daily_kline has no name,
            # and a hard-coded "" here made the watchlist name column blank
            # whenever the realtime cache was empty (e.g. scheduler not
            # running, Beijing stocks, newly listed names).
            row = (
                db.query(DailyKline, Stock.name)
                .join(Stock, Stock.code == DailyKline.code)
                .filter(DailyKline.code == code)
                .order_by(DailyKline.date.desc())
                .first()
            )
            if row:
                kline, name = row
                result.append({
                    "code": code,
                    "name": name or "",
                    "close": round(kline.close, 2) if kline.close else None,
                    "pct_change": round(kline.pct_change, 2) if kline.pct_change else None,
                    "change": None,
                    "volume": kline.volume,
                    "amount": kline.amount,
                    "turnover_rate": kline.turnover_rate,
                })
    return {"quotes": result}


@router.get("/realtime_rankings")
def realtime_rankings(type: str = Query("gainers"), limit: int = Query(20)):
    """从缓存的实时行情中取排行榜"""
    from scheduler import get_realtime_cache
    cache = get_realtime_cache()
    if not cache:
        return {"list": [], "source": "empty"}
    stocks = [v for v in cache.values() if v.get("pct_change") is not None]
    if type == "gainers":
        stocks.sort(key=lambda x: x["pct_change"], reverse=True)
    elif type == "losers":
        stocks.sort(key=lambda x: x["pct_change"])
    elif type == "volume":
        stocks = [s for s in stocks if s.get("amount") is not None]
        stocks.sort(key=lambda x: x["amount"], reverse=True)
    return {"list": stocks[:limit], "source": "realtime"}


@router.get("/market_status")
def market_status():
    """返回当前市场状态"""
    from scheduler import is_trading_time
    return {"trading": is_trading_time()}


# ---------- DB overview ----------

@router.get("/db_overview")
def db_overview(db: Session = Depends(get_db)):
    stock_count = db.query(Stock).count()
    kline_count = db.query(DailyKline).count()
    fin_with_pe = db.query(Financial).filter(Financial.pe_ttm.isnot(None)).count()
    flow_count = db.query(CapitalFlow).count()
    fin_count = db.query(Financial).count()
    bt_count = db.query(BacktestResult).count()
    latest_date = db.query(DailyKline.date).order_by(DailyKline.date.desc()).first()

    return {
        "stock_count": stock_count,
        "kline_records": kline_count,
        "financials_with_pe": fin_with_pe,
        "flow_records": flow_count,
        "financial_records": fin_count,
        "backtest_records": bt_count,
        "latest_kline_date": latest_date[0] if latest_date else None,
    }


# ---------- Backtest history ----------

@router.get("/backtest_history")
def backtest_history(limit: int = 100, offset: int = 0, db: Session = Depends(get_db)):
    rows = (
        db.query(BacktestResult)
        .order_by(BacktestResult.run_date.desc(), BacktestResult.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return {
        "total": db.query(BacktestResult).count(),
        "items": [{
            "id": r.id,
            "strategy": r.strategy,
            "params": r.params,
            "run_date": r.run_date,
            "total_return": r.total_return,
            "annual_return": r.annual_return,
            "max_drawdown": r.max_drawdown,
            "sharpe": r.sharpe,
            "win_rate": r.win_rate,
            "trade_count": r.trade_count,
        } for r in rows],
    }


@router.get("/backtest_history/{bt_id}")
def backtest_history_detail(bt_id: int, db: Session = Depends(get_db)):
    r = db.query(BacktestResult).filter(BacktestResult.id == bt_id).first()
    if not r:
        return {"error": "not found"}
    return {
        "id": r.id,
        "strategy": r.strategy,
        "params": r.params,
        "run_date": r.run_date,
        "total_return": r.total_return,
        "annual_return": r.annual_return,
        "max_drawdown": r.max_drawdown,
        "sharpe": r.sharpe,
        "win_rate": r.win_rate,
        "trade_count": r.trade_count,
        "equity_curve": json.loads(r.equity_curve) if r.equity_curve else [],
    }
