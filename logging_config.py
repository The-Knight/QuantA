"""Unified logging configuration for QuantA.

Writes to the console and to logs/quant.log (rotating) with one consistent
format. Call setup_logging() once at process startup — web/app.py and
scripts/run_scheduler.py both do. Safe to call multiple times: handlers are
only attached once per process.
"""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parent / "logs"
LOG_FILE = LOG_DIR / "quant.log"
LOG_FORMAT = "%(asctime)s [%(name)s] %(levelname)s: %(message)s"
LOG_LEVEL = logging.INFO

_configured = False


def setup_logging(level: int = LOG_LEVEL, log_file: Path | None = None) -> None:
    """Attach console + rotating-file handlers to the root logger (once)."""
    global _configured
    if _configured:
        return

    root = logging.getLogger()
    root.setLevel(level)
    fmt = logging.Formatter(LOG_FORMAT)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    root.addHandler(console)

    path = log_file or LOG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = RotatingFileHandler(
        path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    fh.setFormatter(fmt)
    root.addHandler(fh)

    _configured = True
