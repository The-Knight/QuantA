"""FastAPI main application."""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from web.routers import pages, api

from logging_config import setup_logging

setup_logging()

BASE_DIR = Path(__file__).resolve().parent

# The background scheduler now runs as a dedicated process
# (scripts/run_scheduler.py). The Web app does NOT start it by default to
# avoid duplicate jobs when both run at the same time.
# Set QUANT_SCHEDULER=1 to let this process start the scheduler anyway
# (e.g. single-process dev setups).
SCHEDULER_ENABLED = os.environ.get("QUANT_SCHEDULER", "").strip() == "1"


@asynccontextmanager
async def lifespan(app: FastAPI):
    started = False
    if SCHEDULER_ENABLED:
        from scheduler import start_scheduler
        start_scheduler()
        started = True
    yield
    if started:
        from scheduler import stop_scheduler
        stop_scheduler()


app = FastAPI(title="A股量化分析工具", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# Register routers
app.include_router(pages.router)
app.include_router(api.router, prefix="/api")
