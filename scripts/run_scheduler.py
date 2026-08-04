"""
Standalone scheduler runner — keeps data pipeline alive without the Web app.

The background scheduler (APScheduler) used to start inside FastAPI's
lifespan, so data updates only ran while the Web server was up. This script
runs the same scheduler as a dedicated process so K-line updates, financial
updates and the intraday realtime-quote cache keep running independently.

Usage:
    python scripts/run_scheduler.py          # foreground (Ctrl+C to stop)
    start /b python scripts/run_scheduler.py # background on Windows

Register as a Windows startup task (optional):
    schtasks /create /tn "QuantA-Scheduler" /tr "python <ABS_PATH>\\scripts\\run_scheduler.py" /sc onlogon /rl highest
"""

import sys
import os
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scheduler import start_scheduler, stop_scheduler  # noqa: E402
from logging_config import setup_logging  # noqa: E402

setup_logging()


def main():
    print("[QuantA] Starting standalone scheduler...")
    start_scheduler()
    print("[QuantA] Scheduler running with jobs:")
    from scheduler import scheduler as sched
    for job in sched.get_jobs():
        print(f"  - {job.name} (next run: {job.next_run_time})")
    print("[QuantA] Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(60)
    except KeyboardInterrupt:
        print("\n[QuantA] Stopping scheduler...")
        stop_scheduler()
        print("[QuantA] Stopped.")


if __name__ == "__main__":
    main()
