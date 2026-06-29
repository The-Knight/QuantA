"""Initialize database and optionally import stock codes."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from database import init_db


def main():
    print("Creating database tables...")
    init_db()
    print("Database initialized successfully.")

    if "--with-import" in sys.argv:
        print("Importing stock codes (this may take a minute)...")
        from database import SessionLocal
        from data.importer import import_stock_list
        db = SessionLocal()
        try:
            count = import_stock_list(db)
            print(f"Imported {count} stocks.")
        finally:
            db.close()


if __name__ == "__main__":
    main()
