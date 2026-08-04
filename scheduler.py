"""Background scheduler for automatic data updates and real-time caching."""

import logging
import time as _time
from datetime import datetime, time as dt_time, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger("quant.scheduler")

scheduler = BackgroundScheduler(timezone="Asia/Shanghai")

# 全市场实时行情缓存
_realtime_cache: dict = {}
_realtime_cache_time: float = 0


def is_trading_time() -> bool:
    """判断当前是否在A股交易时间内（9:15-11:30 或 13:00-15:00，排除周末）"""
    now = datetime.now()
    if now.weekday() >= 5:
        return False
    t = now.time()
    # 扩大范围：9:00-15:00 之间都算"活跃时间"
    return dt_time(9, 0) <= t <= dt_time(15, 0)


def get_realtime_cache() -> dict:
    """获取实时行情缓存"""
    return _realtime_cache


def cache_realtime_quotes():
    """从腾讯财经API获取全市场实时行情并缓存到内存"""
    global _realtime_cache, _realtime_cache_time
    try:
        import requests
        import re
        import time
        from database import SessionLocal
        from models import Stock

        # Bypass broken local proxy: direct connection works for Tencent
        session = requests.Session()
        session.trust_env = False
        session.headers["User-Agent"] = "Mozilla/5.0"

        db = SessionLocal()
        stocks = db.query(Stock.code, Stock.market).all()
        db.close()

        cache = {}
        # Fetch in batches via Tencent API
        for batch_start in range(0, len(stocks), 100):
            batch = stocks[batch_start:batch_start + 100]
            codes = []
            for s in batch:
                prefix = "sh" if s.market == "sh" else "sz"
                codes.append(f"{prefix}{s.code}")
            if not codes:
                continue
            try:
                url = f"https://qt.gtimg.cn/q={','.join(codes)}"
                r = session.get(url, timeout=10)
                if r.status_code == 200:
                    for line in r.text.strip().split(";"):
                        if not line or "=" not in line:
                            continue
                        m = re.search(r'"(.+)"', line)
                        if not m:
                            continue
                        fields = m.group(1).split("~")
                        if len(fields) < 35:
                            continue
                        code = fields[2]
                        try:
                            cache[code] = {
                                "code": code,
                                "name": fields[1],
                                "close": float(fields[3]) if fields[3] else None,
                                "pct_change": float(fields[32]) if fields[32] else None,
                                "change": float(fields[31]) if fields[31] else None,
                                "volume": int(float(fields[6])) if fields[6] else None,
                                "amount": float(fields[37]) * 10000 if fields[37] else None,
                                "turnover_rate": float(fields[38]) if fields[38] else None,
                            }
                        except (ValueError, IndexError):
                            continue
                time.sleep(0.1)
            except Exception:
                continue

        if cache:
            _realtime_cache = cache
            _realtime_cache_time = time.time()
            logger.info(f"Realtime cache updated: {len(cache)} stocks")
        else:
            logger.warning("Realtime cache empty after fetch")
    except Exception as e:
        logger.error(f"Failed to cache realtime quotes: {e}")


def job_update_kline():
    """收盘后自动更新K线数据（每个交易日16:30执行）"""
    now = datetime.now()
    # 排除周末
    if now.weekday() >= 5:
        return
    # 必须在15:00之后才执行
    if now.time() < dt_time(15, 0):
        return

    logger.info("Starting auto kline update...")
    try:
        from scripts.update_kline_tencent import main as update_main
        update_main()
        logger.info("Auto kline update completed")
    except Exception as e:
        logger.error(f"Auto kline update failed: {e}")


def job_update_financials():
    """每周五18:00更新财务数据"""
    logger.info("Starting auto financials update...")
    try:
        from scripts.fetch_financials import main as fetch_main
        fetch_main()
        logger.info("Auto financials update completed")
    except Exception as e:
        logger.error(f"Auto financials update failed: {e}")


def job_check_data_health():
    """每周五18:05数据完整性巡检（只读；异常仅记日志，不阻断）"""
    logger.info("Running data health check...")
    try:
        import subprocess
        import sys as _sys
        proc = subprocess.run(
            [_sys.executable, "scripts/check_data_health.py", "--json"],
            capture_output=True, text=True, timeout=120,
        )
        if proc.returncode == 0:
            logger.info("Data health check: OK")
        else:
            logger.warning(f"Data health check: FAILED (exit {proc.returncode})\n{proc.stdout}")
    except Exception as e:
        logger.error(f"Data health check error: {e}")


def start_scheduler():
    """启动调度器"""
    from config import REALTIME_CACHE_INTERVAL, AUTO_UPDATE_HOUR, AUTO_UPDATE_MINUTE

    # 任务1：盘中缓存实时行情（每30秒）
    scheduler.add_job(
        cache_realtime_quotes,
        IntervalTrigger(seconds=REALTIME_CACHE_INTERVAL),
        id="cache_realtime",
        name="Cache realtime quotes",
        replace_existing=True,
    )

    # 任务2：收盘后自动更新K线（每天16:30）
    scheduler.add_job(
        job_update_kline,
        CronTrigger(hour=AUTO_UPDATE_HOUR, minute=AUTO_UPDATE_MINUTE, day_of_week="mon-fri"),
        id="update_kline",
        name="Auto update kline",
        replace_existing=True,
    )

    # 任务3：每周五18:00更新财务数据
    scheduler.add_job(
        job_update_financials,
        CronTrigger(hour=18, minute=0, day_of_week="fri"),
        id="update_financials",
        name="Auto update financials",
        replace_existing=True,
    )

    # 任务4：每周五18:05数据完整性巡检（只读，异常仅日志）
    scheduler.add_job(
        job_check_data_health,
        CronTrigger(hour=18, minute=5, day_of_week="fri"),
        id="check_data_health",
        name="Data health check",
        replace_existing=True,
    )

    scheduler.start()
    logger.info("Scheduler started with 4 jobs")


def stop_scheduler():
    """停止调度器"""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
