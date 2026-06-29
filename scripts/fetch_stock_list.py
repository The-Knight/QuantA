"""Fetch full A-share stock list using AKShare, save to data_cache/stocks.json."""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import akshare as ak

CACHE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data_cache", "stocks.json")


def main():
    print("Fetching stock list from AKShare...")
    df = ak.stock_zh_a_spot()

    # Column 0: market+code (e.g. "sh600519", "sz000001", "bj920000")
    # Column 1: name
    results = []
    for _, row in df.iterrows():
        raw_code = str(row.iloc[0])
        name = str(row.iloc[1])
        if len(raw_code) < 6:
            continue
        market = raw_code[:2].lower()
        code = raw_code[-6:].zfill(6)
        # Filter valid A-share markets
        if market in ("sh", "sz", "bj"):
            results.append({"code": code, "name": name, "market": market})

    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"Saved {len(results)} stocks to {CACHE}")
    print(f"Sample: {results[0]} ... {results[-1]}")


if __name__ == "__main__":
    main()
