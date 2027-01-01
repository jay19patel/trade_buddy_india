"""Ideas, the trade plan, the live monitor and its results. Nothing here deals: it approves, stops and
asks, and the trader process does the rest."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import journal, plans, risk
from app.core.db import session
from app.core.events import publish
from app.core.models import Idea
from app.errors import NotFound
from app.market import calendar
from app.research import ideas, views
from app.settings import HHMM

router = APIRouter(prefix="/trade", tags=["trade"])


@router.get("/ideas")
def get_ideas() -> dict[str, Any]:
    return ideas.latest()


@router.get("/ideas/{id}")
def idea(id: int) -> dict[str, Any]:
    with session() as s:
        found = s.get(Idea, id)
    if found is None:
        raise NotFound("no such idea")
    return found.model_dump() | {"bars": views.security(found.symbol)["bars"]}


@router.post("/ideas/{id}/plan")
def plan_idea(id: int) -> dict[str, Any]:
    plans.add_idea(id)
    return _changed("a plan was added")


def _changed(text: str) -> dict[str, Any]:
    publish("PlanChanged", text)
    return plans.upcoming()


@router.get("/plans")
def upcoming() -> dict[str, Any]:
    return plans.upcoming()


class Edit(BaseModel):
    trigger: Literal["time", "price", "combined"] | None = None
    at: str | None = Field(None, pattern=HHMM)
    since: str | None = Field(None, pattern=HHMM)
    until: str | None = Field(None, pattern=HHMM)
    exit_by: str | None = Field(None, pattern=HHMM)
    level: float | None = Field(None, gt=0)
    volume_x: float | None = Field(None, ge=0, le=20)
    with_index: bool | None = None
    trail: bool | None = None
    low: float | None = Field(None, gt=0)
    high: float | None = Field(None, gt=0)
    stop: float | None = Field(None, gt=0)
    target: float | None = Field(None, gt=0)
    target2: float | None = Field(None, gt=0)
    qty: int | None = Field(None, ge=1)


@router.patch("/plans/{id}")
def edit(id: int, body: Edit) -> dict[str, Any]:
    plans.edit(id, body.model_dump(exclude_none=True))
    return _changed(f"plan {id} was changed")


ACTIONS = {"approve": plans.approve, "reject": plans.reject, "confirm": plans.confirm, "close": plans.ask_close, "let_go": plans.let_go}


@router.post("/plans/{id}/{action}")
def act(id: int, action: Literal["approve", "reject", "confirm", "close", "let_go"]) -> dict[str, Any]:
    ACTIONS[action](id)
    return _changed(f"plan {id}: {action}")


@router.get("/live")
def live() -> dict[str, Any]:
    return plans.live()


class Stop(BaseModel):
    close_all: bool = False


@router.post("/stop")
def stop(body: Stop) -> dict[str, Any]:
    risk.stop(body.close_all)
    publish("TradeAlert", "Everything is stopped" + (" and open positions are being sold" if body.close_all else ""), "warning")
    return plans.live()


@router.post("/resume")
def resume() -> dict[str, Any]:
    risk.resume()
    return plans.live()


class Mode(BaseModel):
    mode: Literal["paper", "semi", "live"]
    typed: str = ""


@router.post("/mode")
def mode(body: Mode) -> dict[str, Any]:
    risk.set_mode(body.mode, body.typed)
    publish("TradeAlert", f"The trading mode is now {body.mode}", "warning")
    return plans.live()


@router.get("/results")
def results() -> dict[str, Any]:
    return plans.results()


@router.get("/journal")
def get_journal(week: date | None = None) -> dict[str, Any]:
    return journal.review(week or calendar.today())


class Note(BaseModel):
    note: str = Field("", max_length=1000)
    mistake: journal.Mistake = ""


@router.patch("/journal/{id}")
def write_note(id: int, body: Note) -> dict[str, Any]:
    journal.write(id, body.note.strip(), body.mistake)
    return {"ok": True}
