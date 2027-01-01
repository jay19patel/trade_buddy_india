"""The five agents: when each one runs, running one, and what the AI page reads."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from types import ModuleType
from typing import Any

from sqlmodel import col, delete, select, update

from app import settings
from app.agents import fund_manager, intraday, llm, researcher, scientist, score, trade_manager
from app.agents.base import Log, midnight, today_used
from app.core.db import kv_get, session
from app.core.events import publish
from app.core.models import AgentDecision, AgentRun
from app.errors import NotFound, Refused

KEEP_DAYS = 90


@dataclass(frozen=True)
class Agent:
    label: str
    does: str
    schedule: str
    code: ModuleType


AGENTS = {
    "researcher": Agent("Researcher", "Gives every idea of the evening a verdict, with the reason and the risk", "after each new day's data", researcher),
    "fund_manager": Agent("Fund Manager", "Chooses which planned trades to take, and how many", "after the Researcher, and after the 08:45 check", fund_manager),
    "intraday": Agent("Intraday", "Judges the intraday ideas that reach their level", "a scan every 15 minutes from 09:30 to 14:30; the model only when something is there", intraday),
    "trade_manager": Agent("Trade Manager", "Looks after open trades: hold, close, or raise the stop", "on big news, and each hour while an intraday trade is open", trade_manager),
    "scientist": Agent("Strategy Scientist", "Learns from past trades and proposes one rule change to test", "after Sunday's backtest", scientist),
}


def on() -> bool:
    s = settings.load()
    return s.ai_enabled and bool(llm.models(s))


def due(name: str) -> bool:
    """Whether a scheduled run has anything to do. Asked before it is recorded: a quiet scan is not a run."""
    return on() and AGENTS[name].code.due()


def run(name: str, progress: Callable[[str], None] = lambda _: None) -> str:
    if not on():
        raise Refused("the AI agents are off: set a model and switch them on under Settings, AI")
    log = Log(name, progress)
    try:
        result = AGENTS[name].code.run(log)
    except Exception as exc:
        log.end("failed", f"{type(exc).__name__}: {exc}")
        raise
    log.end("done", result)
    publish("AgentRan", f"{AGENTS[name].label}: {result}"[:500], agent=name)
    return result


def forget_interrupted() -> None:
    with session() as s:
        s.exec(update(AgentRun).where(col(AgentRun.status) == "running").values(status="failed", ms=0, error="interrupted: the worker stopped during this run"))
        s.commit()


def prune(now: float) -> None:
    """Old runs with all that was sent. The decisions stay: they are the record."""
    with session() as s:
        s.exec(delete(AgentRun).where(col(AgentRun.started_at) < now - timedelta(days=KEEP_DAYS).total_seconds()))
        s.commit()


def overview(queue: dict[str, Any], jobs: list[dict[str, Any]]) -> dict[str, Any]:
    s_ = settings.load()
    running, waiting, by_job = {r["job"] for r in queue["running"]}, [w["job"] for w in queue["waiting"]], {j["id"]: j for j in jobs}
    agents = []
    with session() as s:
        for name, a in AGENTS.items():
            job = f"agent.{name}"
            last = s.exec(select(AgentRun).where(AgentRun.agent == name).order_by(col(AgentRun.id).desc()).limit(1)).first()
            agents.append({
                "id": name, "label": a.label, "does": a.does, "schedule": a.schedule, "next_run": by_job.get(job, {}).get("next_run"),
                "state": "running" if job in running else "queued" if job in waiting else "off" if not on() else "failed" if last and last.status == "failed" else "idle",
                "place": waiting.index(job) + 1 if job in waiting else None, "note": intraday.blocked() if name == "intraday" else "",
                "last": _brief(last) if last else None,
            })
        runs = s.exec(select(AgentRun).order_by(col(AgentRun.id).desc()).limit(40)).all()
        decisions = s.exec(select(AgentDecision).order_by(col(AgentDecision.id).desc()).limit(60)).all()
    return {
        "on": on(), "enabled": s_.ai_enabled, "auto": s_.ai_auto, "models": [m for m, _ in llm.models(s_)], "queue_error": queue["error"],
        "today": today_used() | {"most_cost": s_.ai_day_usd, "most_calls": s_.ai_day_calls, "since": midnight()}, "scan": kv_get("agents:scan"),
        "agents": agents, "runs": [_brief(r) for r in runs], "decisions": [d.model_dump(exclude={"setup"}) for d in decisions], "record": score.record(),
    }


def _brief(r: AgentRun) -> dict[str, Any]:
    return r.model_dump(exclude={"sent", "answer", "steps"}) | {"label": AGENTS[r.agent].label if r.agent in AGENTS else r.agent, "step": r.steps[-1]["text"] if r.steps else ""}


def one(id: int) -> dict[str, Any]:
    with session() as s:
        r = s.get(AgentRun, id)
    if r is None:
        raise NotFound("no such run")
    return _brief(r) | {"steps": r.steps, "sent": r.sent, "answer": r.answer}
