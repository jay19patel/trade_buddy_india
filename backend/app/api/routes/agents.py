"""The AI agents: what each is doing, what it said, and running one by hand."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter

from app import settings, worker
from app.agents import desk, llm
from app.api.routes import system
from app.errors import Refused

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("")
def overview() -> dict[str, Any]:
    return desk.overview(worker.queue(), worker.status())


@router.get("/runs/{id}")
def run(id: int) -> dict[str, Any]:
    return desk.one(id)


@router.get("/local")
def local_models() -> dict[str, Any]:
    return {"models": llm.local()}


@router.post("/test")
def test_models() -> dict[str, Any]:
    return {"results": llm.test(settings.load())}


@router.post("/{name}/run")
def start(name: Literal["researcher", "fund_manager", "intraday", "trade_manager", "scientist"]) -> dict[str, Any]:
    if not desk.on():
        raise Refused("the AI agents are off: set a model and switch them on under Settings, AI")
    return system.run_job(f"agent.{name}")
