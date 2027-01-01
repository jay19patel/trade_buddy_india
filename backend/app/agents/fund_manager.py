"""After the Researcher, and again after the 08:45 check: which of the planned trades to take."""

from __future__ import annotations

import json
import time

from pydantic import BaseModel
from sqlmodel import col, select

from app import plans
from app.agents.base import AGENT, Action, Log, Verdict, approve, every, idea_for, latest, news, record_of, setup
from app.backtest import engine
from app.core.db import kv_get, session
from app.core.models import AgentDecision, TradePlan
from app.market import calendar

TASK = """Decide on each planned trade: "take" or "skip". You run the whole book, not single trades: take at most `most_new_trades`, and
it is right to take none. Weigh the Researcher's verdict, the strategy's record, what is open already and how alike the trades are
(the same sector falls together). Your own past decisions are given where their results are known: learn from them."""


class Choice(Verdict):
    action: Action


class Choices(BaseModel):
    verdicts: list[Choice]


def _planned() -> list[TradePlan]:
    up = plans.upcoming()
    with session() as s:
        return list(s.exec(select(TradePlan).where(TradePlan.day == up["day"], col(TradePlan.status).in_(("DRAFT", "APPROVED")), col(TradePlan.paper_id).is_(None))).all())


def due() -> bool:
    return bool(_planned())


def run(log: Log) -> str:
    rows = {p.symbol: p for p in _planned()}
    if not rows:
        return "No planned trade to decide on"
    day = next(iter(rows.values())).day
    opinions, records, mood = latest("researcher", day), engine.stats(), (kv_get("ideas") or {}).get("mood") or {}
    told = news(set(rows), time.time() - 3 * 86_400)
    with session() as s:
        held = s.exec(select(TradePlan).where(TradePlan.status == "OPEN", col(TradePlan.paper_id).is_(None))).all()
        past = s.exec(select(AgentDecision).where(AgentDecision.agent == "fund_manager", col(AgentDecision.result_pct).is_not(None)).order_by(col(AgentDecision.id).desc()).limit(20)).all()
    most = mood.get("max_trades", 0)
    log.step(f"Read {len(rows)} planned trades, {len(opinions)} opinions and {len(held)} open positions")
    facts = {
        "for_day": day, "now": f"{calendar.today()}", "market_mood": mood, "most_new_trades": most,
        "open_positions": [{"symbol": p.symbol, "sector": p.sector, "strategy": p.strategy, "since": p.day} for p in held],
        "strategies": {n: record_of(r) for n, r in records.items() if n in {p.strategy for p in rows.values()}},
        "your_past_decisions": [{"action": d.action, "confidence": d.confidence, "strategy": d.strategy, "result_after_costs_pct": d.result_pct} for d in past],
        "planned": [{
            "symbol": p.symbol, "sector": p.sector, "strategy": p.strategy, "horizon": p.horizon, "entry_zone": [p.low, p.high], "stop": p.stop, "target": p.target,
            "reward_over_risk": round((p.target - p.high) / (p.high - p.stop), 2), "news": told.get(p.symbol, []),
            "researcher": {"verdict": d.action, "confidence": d.confidence, "reason": d.reason, "risk": d.risk} if (d := opinions.get(p.symbol)) else "no opinion",
        } for p in rows.values()],
    }
    whole = every(list(rows))

    def check(out: Choices) -> None:
        whole(out)
        if sum(v.action == "take" for v in out.verdicts) > most:
            raise ValueError(f"at most {most} may be taken")

    out = log.ask(TASK, json.dumps(facts, default=str), Choices, check)
    found = {k: idea_for(p) for k, p in rows.items()}
    log.decide([AgentDecision(
        day=day, symbol=v.symbol, strategy=rows[v.symbol].strategy, plan_id=rows[v.symbol].id, action=v.action, confidence=v.confidence, reason=v.reason, risk=v.risk,
        setup=setup(rows[v.symbol], i.day, i.close, i.entry) if (i := found[v.symbol]) else None,
    ) for v in out.verdicts])
    if log.settings.ai_auto:
        for v in out.verdicts:
            p = rows[v.symbol]
            if v.action == "take" and p.status == "DRAFT":
                approve(log, p)
            elif v.action == "skip" and p.status == "APPROVED" and p.approved_by == AGENT and plans.move(p.id or 0, "CANCELLED", f"cancelled by the Fund Manager: {v.reason[:200]}"):
                log.step(f"{p.symbol}: cancelled")
    taken = [v.symbol for v in out.verdicts if v.action == "take"]
    return f"Take {len(taken)} of {len(rows)}{': ' + ', '.join(taken) if taken else ''}"
