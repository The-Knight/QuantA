"""SQLAlchemy ORM models for all database tables."""

from sqlalchemy import Column, String, Float, Integer, Text, PrimaryKeyConstraint
from sqlalchemy import Index
from database import Base


class Stock(Base):
    __tablename__ = "stocks"
    code = Column(String(6), primary_key=True)
    name = Column(String(20), nullable=False)
    market = Column(String(4))       # sh / sz / bj
    industry = Column(String(50))


class DailyKline(Base):
    __tablename__ = "daily_kline"
    code = Column(String(6), nullable=False)
    date = Column(String(10), nullable=False)  # YYYY-MM-DD
    open = Column(Float)
    high = Column(Float)
    low = Column(Float)
    close = Column(Float)
    volume = Column(Float)
    amount = Column(Float)
    turnover_rate = Column(Float)
    amplitude = Column(Float)
    pct_change = Column(Float)
    __table_args__ = (
        PrimaryKeyConstraint("code", "date"),
        Index("ix_daily_kline_code", "code"),
        Index("ix_daily_kline_code_date", "code", "date"),
    )


class CapitalFlow(Base):
    __tablename__ = "capital_flow"
    code = Column(String(6), nullable=False)
    date = Column(String(10), nullable=False)
    main_net_inflow = Column(Float)
    super_large_inflow = Column(Float)
    large_inflow = Column(Float)
    medium_inflow = Column(Float)
    small_inflow = Column(Float)
    __table_args__ = (
        PrimaryKeyConstraint("code", "date"),
        Index("ix_capital_flow_code", "code"),
    )


class Financial(Base):
    __tablename__ = "financials"
    code = Column(String(6), nullable=False)
    report_date = Column(String(10), nullable=False)
    pe_ttm = Column(Float)
    pb = Column(Float)
    roe = Column(Float)
    revenue_yoy = Column(Float)
    net_profit_yoy = Column(Float)
    gross_margin = Column(Float)
    eps = Column(Float)   # TTM earnings per share
    bps = Column(Float)   # book value per share (每股净资产)
    __table_args__ = (
        PrimaryKeyConstraint("code", "report_date"),
        Index("ix_financials_code", "code"),
    )


class BacktestResult(Base):
    __tablename__ = "backtest_results"
    id = Column(Integer, primary_key=True, autoincrement=True)
    strategy = Column(String(50))
    params = Column(Text)
    run_date = Column(String(10))
    total_return = Column(Float)
    annual_return = Column(Float)
    max_drawdown = Column(Float)
    sharpe = Column(Float)
    win_rate = Column(Float)
    trade_count = Column(Integer)
    equity_curve = Column(Text)
