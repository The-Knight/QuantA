"""
Data health check for the QuantA database.

Scans the SQLite database for silent data gaps — the kind that caused the
2026-07-09 ~ 2026-07-20 kline hole — and reports a health summary.
The database is opened READ-ONLY; this script never writes anything.

Checks:
  1. Kline daily coverage: every date in the last 120 natural days with
     records must have >= --min-daily rows (default 5000). A date with a
     small-but-nonzero count means a partial day (a real gap).
  2. Kline freshness: MAX(date) older than --stale-days natural days
     (default 5) means updates have stalled.
  3. Capital flow coverage: each of the last 5 trading days must have
     >= --min-flow rows (default 5000).
  4. Industry coverage: stocks.industry NOT NULL ratio must be >= 95%.

Exit code: 0 = healthy, 1 = at least one check failed
(usable from the scheduler / Windows Task Scheduler).

Usage:
    python scripts/check_data_health.py
    python scripts/check_data_health.py --min-daily 4000   # custom threshold
    python scripts/check_data_health.py --json             # machine-readable
"""

import sys
import os
import argparse
import json
import sqlite3
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from config import DB_PATH  # noqa: E402

MIN_DAILY_DEFAULT = 5000   # below this row count a trading day is a gap
STALE_DAYS_DEFAULT = 5     # MAX(date) older than this (natural days) -> stale
WINDOW_DAYS = 120          # natural-day window for the kline coverage scan
FLOW_DAYS = 5              # number of recent capital-flow days to verify
MIN_FLOW_DEFAULT = 5000    # below this row count a flow day is a gap
MIN_INDUSTRY_RATIO = 0.95  # industry NOT NULL ratio threshold


def connect() -> sqlite3.Connection:
    """Open the database read-only (URI mode) — the script must never write."""
    uri = f"file:{DB_PATH}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def check_kline_coverage(conn, min_daily: int) -> dict:
    """1. Kline daily coverage over the recent window.

    Only dates that actually appear in daily_kline are inspected: a zero-count
    date may be a holiday/weekend, so complete absence is covered by the
    freshness check instead. A date with 0 < count < min_daily is a partial
    day, i.e. a real gap (exactly what happened on 2026-07-09 ~ 07-20).
    """
    cutoff = (date.today() - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%d")
    rows = conn.execute(
        "SELECT date, COUNT(*) FROM daily_kline WHERE date >= ? "
        "GROUP BY date ORDER BY date",
        (cutoff,),
    ).fetchall()
    gaps = [{"date": d, "count": c} for d, c in rows if c < min_daily]
    total = conn.execute("SELECT COUNT(*) FROM daily_kline").fetchone()[0]
    max_date = conn.execute("SELECT MAX(date) FROM daily_kline").fetchone()[0]
    return {
        "ok": not gaps,
        "gaps": gaps,
        "total_rows": total,
        "max_date": max_date,
        "window_start": cutoff,
    }


def check_freshness(conn, stale_days: int) -> dict:
    """2. Kline freshness: MAX(date) must be recent."""
    max_date = conn.execute("SELECT MAX(date) FROM daily_kline").fetchone()[0]
    if max_date is None:
        return {"ok": False, "max_date": None, "days_behind": None,
                "message": "daily_kline is empty"}
    days_behind = (date.today() - date.fromisoformat(max_date)).days
    ok = days_behind <= stale_days
    return {"ok": ok, "max_date": max_date, "days_behind": days_behind}


def check_capital_flow(conn, min_flow: int) -> dict:
    """3. Capital flow coverage: each of the last FLOW_DAYS trading days."""
    rows = conn.execute(
        "SELECT date, COUNT(*) FROM capital_flow "
        "GROUP BY date ORDER BY date DESC LIMIT ?",
        (FLOW_DAYS,),
    ).fetchall()
    bad = [{"date": d, "count": c} for d, c in rows if c < min_flow]
    total = conn.execute("SELECT COUNT(*) FROM capital_flow").fetchone()[0]
    return {"ok": not bad, "bad_days": bad, "checked_days": len(rows),
            "total_rows": total}


def check_industry(conn) -> dict:
    """4. Industry coverage ratio."""
    total, filled = conn.execute(
        "SELECT COUNT(*), SUM(CASE WHEN industry IS NOT NULL THEN 1 ELSE 0 END) "
        "FROM stocks"
    ).fetchone()
    ratio = (filled or 0) / total if total else 0.0
    ok = ratio >= MIN_INDUSTRY_RATIO
    return {"ok": ok, "total": total, "filled": filled or 0, "ratio": ratio}


def run_checks(min_daily: int, stale_days: int, min_flow: int) -> dict:
    """Run all checks and return a structured report."""
    conn = connect()
    try:
        return {
            "kline_coverage": check_kline_coverage(conn, min_daily),
            "freshness": check_freshness(conn, stale_days),
            "capital_flow": check_capital_flow(conn, min_flow),
            "industry": check_industry(conn),
        }
    finally:
        conn.close()


def render_text(report: dict, min_daily: int, stale_days: int, min_flow: int) -> tuple[str, bool]:
    lines = []
    ok_all = True

    lines.append("═══ 数据完整性巡检 ═══")
    lines.append(f"时间: {date.today().isoformat()}")

    # 1. Kline coverage
    k = report["kline_coverage"]
    if k["ok"]:
        lines.append(f"[1/4] K线每日覆盖 (近{WINDOW_DAYS}日, 阈值{min_daily})  ✓ 无缺口 "
                     f"(总 {k['total_rows']:,} 行, 最新 {k['max_date']})")
    else:
        ok_all = False
        lines.append(f"[1/4] K线每日覆盖 (近{WINDOW_DAYS}日, 阈值{min_daily})  ⚠️ 发现 {len(k['gaps'])} 个缺口:")
        for g in k["gaps"][:10]:
            lines.append(f"        {g['date']}: 仅 {g['count']} 只")
        if len(k["gaps"]) > 10:
            lines.append(f"        … 共 {len(k['gaps'])} 个 (其余省略)")

    # 2. Freshness
    f = report["freshness"]
    if f["ok"]:
        lines.append(f"[2/4] K线新鲜度 (最新 {f['max_date']}, 距今 {f['days_behind']} 天)  ✓")
    else:
        ok_all = False
        lines.append(f"[2/4] K线新鲜度  ⚠️ 数据可能过期: 最新 {f['max_date']}, "
                     f"距今 {f['days_behind']} 天 (阈值 {stale_days} 天)")

    # 3. Capital flow
    c = report["capital_flow"]
    if c["ok"]:
        lines.append(f"[3/4] 资金流覆盖 (近{c['checked_days']}交易日, 阈值{min_flow})  ✓ "
                     f"全部达标 (总 {c['total_rows']:,} 行)")
    else:
        ok_all = False
        lines.append(f"[3/4] 资金流覆盖  ⚠️ {len(c['bad_days'])} 个交易日覆盖不足:")
        for b in c["bad_days"][:5]:
            lines.append(f"        {b['date']}: 仅 {b['count']} 只")

    # 4. Industry
    i = report["industry"]
    if i["ok"]:
        lines.append(f"[4/4] 行业覆盖 ({i['filled']}/{i['total']} = {i['ratio']*100:.2f}%)  ✓")
    else:
        ok_all = False
        lines.append(f"[4/4] 行业覆盖  ⚠️ 占比 {i['ratio']*100:.2f}% < 95% "
                     f"({i['filled']}/{i['total']})")

    lines.append("════════════════════════════")
    lines.append(f"结果: {'✅ 健康' if ok_all else '❌ 存在异常'}")
    return "\n".join(lines), ok_all


def main():
    parser = argparse.ArgumentParser(
        description="QuantA 数据完整性巡检 (只读, 退出码 0=健康 / 1=异常)")
    parser.add_argument("--min-daily", type=int, default=MIN_DAILY_DEFAULT,
                        help=f"K线每日覆盖阈值 (默认 {MIN_DAILY_DEFAULT})")
    parser.add_argument("--stale-days", type=int, default=STALE_DAYS_DEFAULT,
                        help=f"数据过期判定天数 (默认 {STALE_DAYS_DEFAULT})")
    parser.add_argument("--min-flow", type=int, default=MIN_FLOW_DEFAULT,
                        help=f"资金流每日覆盖阈值 (默认 {MIN_FLOW_DEFAULT})")
    parser.add_argument("--json", action="store_true",
                        help="以 JSON 输出 (供调度/脚本解析)")
    args = parser.parse_args()

    # Force UTF-8 output on Windows consoles
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    report = run_checks(args.min_daily, args.stale_days, args.min_flow)

    if args.json:
        print(json.dumps({"ok": all(v["ok"] for v in report.values()),
                          "checks": report}, ensure_ascii=False, indent=2))
        sys.exit(0 if all(v["ok"] for v in report.values()) else 1)

    text, ok = render_text(report, args.min_daily, args.stale_days, args.min_flow)
    print(text)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
