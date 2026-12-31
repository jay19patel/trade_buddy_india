"""The research pages: the market, sectors, stocks, ETFs, futures and options, and how holdings move together."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.nse import datasets
from app.research import portfolio, views

router = APIRouter(prefix="/research", tags=["research"])


@router.get("/market")
def market() -> dict[str, Any]:
    return views.market()


@router.get("/sectors")
def sectors() -> dict[str, Any]:
    return views.sectors()


@router.get("/strategies")
def strategies() -> dict[str, Any]:
    return views.sectors(datasets.STRATEGY_FILES)


@router.get("/sectors/{name}")
def sector(name: str) -> dict[str, Any]:
    return views.sector(name)


@router.get("/tape")
def tape() -> list[dict[str, Any]]:
    return views.tape()


@router.get("/screens")
def screens() -> list[dict[str, Any]]:
    return views.screens()


@router.get("/stocks")
def stocks(
    screen: str = "", q: str = Query("", max_length=60), industry: str = "", sort: str = "", desc: bool = True,
    page: int = 1, size: int = Query(50, ge=1, le=200),
) -> dict[str, Any]:
    return views.stocks(screen, q, industry, sort, desc, page, size)


@router.get("/heatmap")
def heatmap() -> list[dict[str, Any]]:
    return views.heatmap()


@router.get("/securities/{symbol}")
def security(symbol: str) -> dict[str, Any]:
    return views.security(symbol)


@router.get("/etfs")
def etfs() -> list[dict[str, Any]]:
    return views.etfs()


@router.get("/fno")
def fno() -> dict[str, Any]:
    return views.fno()


@router.get("/fno/{symbol}")
def option_chain(symbol: str, expiry: date | None = None) -> dict[str, Any]:
    return views.option_chain(symbol, expiry)


class Holdings(BaseModel):
    symbols: list[str] = Field(min_length=2, max_length=25)


@router.post("/portfolio")
def diversification(body: Holdings) -> dict[str, Any]:
    return portfolio.analyse([s.strip().upper() for s in body.symbols])
