"""FastAPI main application."""

from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from web.routers import pages, api

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="A股量化分析工具")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# Register routers
app.include_router(pages.router)
app.include_router(api.router, prefix="/api")
