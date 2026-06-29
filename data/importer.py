"""First-time import of stock codes and basic data."""

from sqlalchemy.orm import Session
from models import Stock
from data.fetcher import fetch_stock_list


def import_stock_list(db: Session, max_count: int = 0) -> int:
    """Import A-share stock list into DB. Returns count imported.

    Args:
        db: database session
        max_count: if > 0, only import first N stocks (for testing)
    """
    df = fetch_stock_list()
    if max_count > 0:
        df = df.head(max_count)
    count = 0
    for _, row in df.iterrows():
        exists = db.query(Stock).filter(Stock.code == row["code"]).first()
        if not exists:
            stock = Stock(code=row["code"], name=row["name"], market=row["market"])
            db.add(stock)
            count += 1
    db.commit()
    return count
