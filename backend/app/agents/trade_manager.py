"""Open trades, when there is big news on one, and each hour while an intraday one is open. The stop and
the target are the trader's and go on without it."""

from __future__ import annotations

import json
import time
from typing import Literal

from pydantic import BaseModel
from sqlmodel import col, func, select

from app import plans
from app.agents.base import AGENT, Log, Verdict, every, last_run, news
from app.core.db import kv_get, session
from app.core.models import AgentDecision, News, TradePlan
from app.errors import Refused

HOUR = 55 * 60
TASK = """These trades are open. Decide on each: "hold", "close" (sell now), or "raise_stop" with `new_stop` between the present stop and
the last price. Holding is the usual answer: the stop and the target are watched by code. Close only on news that breaks the reason
for the trade. Raise the stop only to keep a gain that is already well past the risk taken; a stop too near is hit by ordinary noise."""


class Order(Verdict):
    action: Literal["hold", "close", "raise_stop"]
    new_stop: float | None = None


class Orders(BaseModel):
    verdicts: list[Order]


def _open() -> list[TradePlan]:
    with session() as s:
        return list(s.exec(select(TradePlan).where(TradePlan.status == "OPEN", col(TradePlan.paper_id).is_(None))).all())


def due() -> bool:
    rows, since = _open(), last_run("trade_manager")
    if not rows:
        return False
    if any(p.exit_by for p in rows) and time.time() - since > HOUR:
        return True
    with session() as s:
        return any(s.exec(select(func.count()).select_from(News).where(News.symbol == p.symbol, News.weight == 2, News.at > max(since, p.opened_at or 0))).one() for p in rows)


def run(log: Log) -> str:
    rows = {p.symbol: p for p in _open()}
    if not rows:
        return "No open trade"
    told = news(set(rows), time.time() - 3 * 86_400)
    log.step(f"Read {len(rows)} open trades and news on {len(told)} of them")
    facts = {"market_mood": (kv_get("ideas") or {}).get("mood"), "open": [{
        "symbol": p.symbol, "sector": p.sector, "strategy": p.strategy, "bought_at": p.entry_price, "last": p.last, "stop": p.stop_now or p.stop, "first_stop": p.stop, "target": p.target,
        "entered_on": p.day, "sessions_held_at_most": p.hold, "sold_today_at": p.exit_by, "news": told.get(p.symbol, []),
    } for p in rows.values()]}
    whole = every(list(rows))

    def check(out: Orders) -> None:
        whole(out)
        for v in out.verdicts:
            p = rows[v.symbol]
            if v.action == "raise_stop" and not (p.stop_now or p.stop) < (v.new_stop or 0) < (p.last or p.entry_price or 0):
                raise ValueError(f"{v.symbol}: new_stop must be above {p.stop_now or p.stop} and below {p.last or p.entry_price}")

    out = log.ask(TASK, json.dumps(facts, default=str), Orders, check)
    log.decide([AgentDecision(
        day=rows[v.symbol].day, symbol=v.symbol, strategy=rows[v.symbol].strategy, plan_id=rows[v.symbol].id, action=v.action, confidence=v.confidence,
        reason=v.reason + (f" New stop: {v.new_stop:,.2f}." if v.action == "raise_stop" else ""), risk=v.risk,
    ) for v in out.verdicts])
    asked = [v for v in out.verdicts if v.action != "hold"]
    if log.settings.ai_auto:
        for v in asked:
            p = rows[v.symbol]
            if p.approved_by != AGENT:  # the owner's own, which may have real shares beside it
                log.step(f"{p.symbol}: advice only, you approved this trade")
                continue
            try:
                if v.action == "close":
                    plans.ask_close(p.id or 0)
                else:
                    plans.raise_stop(p.id or 0, v.new_stop or 0)
                log.step(f"{p.symbol}: {v.action} done")
            except Refused as exc:
                log.step(f"{p.symbol}: {exc}")
    return "; ".join(f"{v.symbol}: {v.action.replace('_', ' ')}" for v in asked) or f"Hold all {len(rows)}"
