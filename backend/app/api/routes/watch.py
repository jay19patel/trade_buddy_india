"""The watchlist and its price alerts."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import watch

router = APIRouter(prefix="/watch", tags=["watchlist"])


class New(BaseModel):
    symbol: str = Field(min_length=1, max_length=40)


class Levels(BaseModel):
    note: str = Field("", max_length=300)
    above: float | None = Field(None, gt=0)  # None: no alert
    below: float | None = Field(None, gt=0)


@router.get("")
def rows() -> list[dict[str, Any]]:
    return watch.rows()


@router.post("")
def add(body: New) -> list[dict[str, Any]]:
    watch.add(body.symbol)
    return watch.rows()


@router.patch("/{symbol}")
def save(symbol: str, body: Levels) -> list[dict[str, Any]]:
    watch.save(symbol, body.note.strip(), body.above, body.below)
    return watch.rows()


@router.delete("/{symbol}")
def remove(symbol: str) -> list[dict[str, Any]]:
    watch.remove(symbol)
    return watch.rows()
