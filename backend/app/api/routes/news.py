"""What companies told NSE."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Query

from app import news

router = APIRouter(prefix="/news", tags=["news"])


@router.get("")
def page(whose: Literal["mine", "nifty500", "all"] = "mine", least: int = Query(1, ge=0, le=2), q: str = Query("", max_length=60), days: int = Query(3, ge=1, le=30)) -> dict[str, Any]:
    return news.page(whose, least, q.strip(), days)
