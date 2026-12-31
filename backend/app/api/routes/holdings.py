"""The portfolio page: the plan, and positions entered by hand."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import holdings
from app.core.models import Holding

router = APIRouter(prefix="/holdings", tags=["holdings"])


class Plan(BaseModel):
    shares: dict[str, float]
    past: bool = False  # split the deposits already made this way too


class Money(BaseModel):
    amount: float = Field(ge=-1e12, le=1e12)  # negative: taken out
    day: date


class New(BaseModel):
    bucket: Literal["etf", "long_term", "short_term", "swing", "intraday", "options"]
    kind: Literal["share", "future", "call", "put"] = "share"
    symbol: str = Field(min_length=1, max_length=40)
    expiry: date | None = None
    strike: float | None = Field(None, gt=0)
    side: Literal["buy", "sell"] = "buy"
    qty: float = Field(gt=0, le=1e9)
    price: float = Field(gt=0, le=1e7)
    day: date
    stop: float | None = Field(None, gt=0)
    target: float | None = Field(None, gt=0)
    margin: float | None = Field(None, gt=0)
    exit_price: float | None = Field(None, ge=0, le=1e7)  # an intraday trade is entered once it is over
    charges: float = Field(0, ge=0)


class Levels(BaseModel):
    stop: float | None = Field(None, gt=0)
    target: float | None = Field(None, gt=0)


class Close(BaseModel):
    price: float = Field(ge=0, le=1e7)  # an option can expire at nothing
    day: date
    charges: float = Field(0, ge=0)
    qty: float | None = Field(None, gt=0)


@router.get("")
def overview() -> dict[str, Any]:
    return holdings.overview()


@router.patch("")
def save_plan(body: Plan) -> dict[str, Any]:
    holdings.save_shares(body.shares, body.past)
    return holdings.overview()


@router.post("/deposits")
def deposit(body: Money) -> dict[str, Any]:
    holdings.deposit(body.amount, body.day)
    return holdings.overview()


@router.delete("/deposits/{id}")
def remove_deposit(id: int) -> dict[str, Any]:
    holdings.remove_deposit(id)
    return holdings.overview()


@router.post("")
def add(body: New) -> dict[str, Any]:
    h = Holding(**body.model_dump())
    h.symbol = h.symbol.strip().upper()
    h.exit_day = h.day if h.exit_price is not None else None
    holdings.add(h)
    return holdings.overview()


@router.patch("/{id}")
def levels(id: int, body: Levels) -> dict[str, Any]:
    holdings.move_levels(id, body.stop, body.target)
    return holdings.overview()


@router.post("/{id}/close")
def close(id: int, body: Close) -> dict[str, Any]:
    holdings.close(id, body.price, body.day, body.charges, body.qty)
    return holdings.overview()


@router.delete("/{id}")
def remove(id: int) -> dict[str, Any]:
    holdings.remove(id)
    return holdings.overview()
