"""The trading calendar: NSE's holidays, and the owner's changes to them."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.events import publish
from app.market import calendar
from app.settings import HHMM

router = APIRouter(prefix="/calendar", tags=["calendar"])


class Day(BaseModel):
    day: date
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["closed", "special", "full"]
    opens: str | None = Field(None, pattern=HHMM)
    closes: str | None = Field(None, pattern=HHMM)


@router.get("")
def overview() -> dict[str, Any]:
    return calendar.overview()


@router.post("")
def save(body: Day) -> dict[str, Any]:
    calendar.save(body.day, body.name.strip(), body.kind, body.opens, body.closes)
    publish("CalendarChanged", f"{body.day:%d %b %Y} is now: {body.kind}")
    return calendar.overview()


@router.delete("/{day}")
def remove(day: date) -> dict[str, Any]:
    calendar.remove(day)
    publish("CalendarChanged", f"{day:%d %b %Y} was removed from the calendar")
    return calendar.overview()
