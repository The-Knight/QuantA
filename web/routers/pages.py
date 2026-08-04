"""Page routes — render Jinja2 HTML templates."""

from pathlib import Path
from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

router = APIRouter()


@router.get("/")
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", context={})


@router.get("/stock/{code}")
async def stock_detail(request: Request, code: str):
    return templates.TemplateResponse(request, "stock.html", context={"code": code})


@router.get("/screener")
async def screener(request: Request):
    return templates.TemplateResponse(request, "screener.html", context={})


@router.get("/backtest")
async def backtest_page(request: Request):
    return templates.TemplateResponse(request, "backtest.html", context={})


@router.get("/db-overview")
async def db_overview_page(request: Request):
    return templates.TemplateResponse(request, "db_overview.html", context={})


@router.get("/rankings")
async def rankings_page(request: Request):
    return templates.TemplateResponse(request, "rankings.html", context={})


@router.get("/backtest-history")
@router.get("/backtest_history")   # alias (underscore) for convenience
async def backtest_history_page(request: Request):
    return templates.TemplateResponse(request, "backtest_history.html", context={})
