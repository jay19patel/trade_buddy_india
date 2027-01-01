"""After Sunday's backtest: one change worth testing for each strategy. It sees only the part of the past
the odds are not read from, so that part stays a fair test of what it proposes."""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from typing import Any

from pydantic import BaseModel, Field
from sqlmodel import col, select

from app import settings
from app.agents.base import Log
from app.backtest import costs, engine
from app.core.db import session
from app.core.models import AgentDecision, BacktestTrade, IndexDay
from app.market import calendar
from app.research.compute import BENCHMARK
from app.strategies.registry import classes

LEAST = 30  # trades in a group worth showing
TASK = """Propose the one change to each strategy's rule most worth testing next. Look for groups of past trades that differ in result for a
reason that makes sense in the market, not for the best number: with many groups, some look good by chance. Prefer fewer trades
with a larger move over more trades, since costs are paid on each. How a trade ended is not known when it is bought: it cannot be
the rule. Do not repeat an earlier proposal. `reason` says what in the
numbers supports it; `test` says what result in the held-out period, which you have not seen, would show it wrong. If nothing in
the numbers supports a change, propose giving the strategy up. `confidence` is the chance in percent that the change makes it
profitable after costs."""


class Proposal(BaseModel):
    strategy: str
    change: str = Field(min_length=1, max_length=400)
    reason: str = Field(min_length=1, max_length=600)
    test: str = Field(min_length=1, max_length=300)
    confidence: int = Field(ge=0, le=100)


class Proposals(BaseModel):
    proposals: list[Proposal]


def _groups(trades: list[BacktestTrade], intraday: bool, stake: float, above: dict[Any, bool]) -> dict[str, Any]:
    by: dict[str, list[float]] = defaultdict(list)
    for t in trades:
        net = 100 * (t.exit - t.entry - costs.round_trip(t.entry, t.exit, stake / t.entry, intraday) * t.entry / stake) / t.entry
        risk = 100 * (t.entry - t.stop) / t.entry
        for group in ("all", f"ended by {t.reason}", f"year {t.day.year}", f"stop {'under 4' if risk < 4 else '4 to 8' if risk < 8 else 'over 8'}% away",
                      *([f"Nifty 50 {'above' if above[t.day] else 'below'} its 200-day average"] if t.day in above else [])):
            by[group].append(net)
    return {k: {"trades": len(v), "won_pct": round(100 * sum(x > 0 for x in v) / len(v)), "average_after_costs_pct": round(statistics.mean(v), 2)} for k, v in sorted(by.items()) if len(v) >= LEAST}


def due() -> bool:
    with session() as s:
        return s.exec(select(BacktestTrade).limit(1)).first() is not None


def run(log: Log) -> str:
    s_ = settings.load()
    records, known = engine.stats(), classes()
    with session() as s:
        closes = s.exec(select(IndexDay.day, IndexDay.close).where(IndexDay.name == BENCHMARK).order_by(col(IndexDay.day))).all()
        trades = {n: list(s.exec(select(BacktestTrade).where(BacktestTrade.strategy == n, BacktestTrade.version == c.version, col(BacktestTrade.held_out).is_(False))).all()) for n, c in known.items()}
        earlier = s.exec(select(AgentDecision).where(AgentDecision.agent == "scientist").order_by(col(AgentDecision.id).desc()).limit(20)).all()
    above = {d: c > statistics.mean(x for _, x in closes[i - 199:i + 1]) for i, (d, c) in enumerate(closes) if i >= 199}
    names = [n for n, t in trades.items() if len(t) >= LEAST]
    if not names:
        return "Too few past trades to learn from"
    log.step(f"Read {sum(len(trades[n]) for n in names)} past trades of {len(names)} strategies")
    facts = {"strategies": [{
        "strategy": n, "rule": records[n]["summary"], "horizon": records[n]["horizon"], "sessions_held_at_most": known[n].hold,
        "numbers_that_can_change": {k: {"now": f.default, "what": f.description} for k, f in known[n].Params.model_fields.items()},
        "past_trades": _groups(trades[n], records[n]["horizon"] == "intraday", s_.capital / s_.max_positions, above),
    } for n in names], "earlier_proposals": [{"strategy": d.strategy, "change": d.reason} for d in earlier]}

    def check(out: Proposals) -> None:
        if sorted(p.strategy for p in out.proposals) != sorted(names):
            raise ValueError(f"one proposal for each of: {', '.join(names)}")

    out = log.ask(TASK, json.dumps(facts, default=str), Proposals, check)
    log.decide([AgentDecision(day=calendar.today(), symbol="", strategy=p.strategy, action="propose", confidence=p.confidence, reason=f"{p.change} Why: {p.reason}", risk=f"Wrong if: {p.test}") for p in out.proposals])
    return f"{len(out.proposals)} changes to test. Nothing was changed."
