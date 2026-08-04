"""Database initialization and session factory."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from config import DB_URL


engine = create_engine(DB_URL, echo=False, connect_args={"check_same_thread": False})
# expire_on_commit=False: without it, every commit expires all loaded ORM
# objects, and worker threads touching stock.code after upsert_batch commits
# triggered cross-thread lazy reloads -> sqlalchemy InvalidRequestError.
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False,
                            expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency that yields a DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Create all tables."""
    from models import Stock, DailyKline, CapitalFlow, Financial, BacktestResult  # noqa: F401
    Base.metadata.create_all(bind=engine)
