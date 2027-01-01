"""After the evening's data: an opinion on each of tonight's best ideas."""

from __future__ import annotations

import json
import time
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel
from sqlmodel import col, select

from app.agents.base import Log, Verdict, every, news, record_of, setup
from app.backtest import engine
from app.core.db import kv_get, session
from app.core.models import AgentDecision, BoardMeeting, Idea, Metric, TradePlan
from app.market import calendar
from app.research import views

MOST = 15  # ideas in one question
MEASURED = ("change_1d", "ret_1m", "ret_3m", "ret_6m", "ret_1y", "rs", "rsi", "atr_pct", "from_high", "volume_ratio", "deliv_ratio", "turnover_cr", "pe", "pe_rel", "beta", "max_dd")
TASK = """Give each idea a verdict for the next trading day: "good" (worth a trade), "neutral", or "bad" (avoid).
Returns are in percent; `rs` is the percentile of its 3 and 6-month return among stocks; `volume_ratio` and `deliv_ratio` are
today over the usual; `pe_rel` is its P/E over its industry's. Ask of each: does the trend agree with the sector and the market's
mood, is there real buying behind it (volume, delivery), is there news or a result date that could turn it, and is the target
far enough to pay for the costs."""


class Opinion(Verdict):
    action: Literal["good", "neutral", "bad"]


class Opinions(BaseModel):
    market: str
    verdicts: list[Opinion]


def _ideas() -> tuple[dict[str, Any], list[Idea]]:
    """Tonight's: what is in the plan first, then by score; one a stock."""
    about = kv_get("ideas")
    if not about or date.fromisoformat(about["for_day"]) < calendar.today():
        return {}, []
    day = date.fromisoformat(about["for_day"])
    with session() as s:
        rows = s.exec(select(Idea).where(Idea.for_day == day).order_by(col(Idea.score).desc())).all()
        planned = {(p.symbol, p.strategy) for p in s.exec(select(TradePlan).where(TradePlan.day == day, TradePlan.status != "CANCELLED")).all()}
    best: dict[str, Idea] = {}
    for i in sorted(rows, key=lambda i: (i.symbol, i.strategy) not in planned):
        best.setdefault(i.symbol, i)
    return about, list(best.values())[:MOST]


def due() -> bool:
    return bool(_ideas()[1])


def run(log: Log) -> str:
    about, ideas = _ideas()
    if not ideas:
        return "No ideas for a coming day to judge"
    symbols, records = {i.symbol for i in ideas}, engine.stats()
    told = news(symbols, time.time() - 7 * 86_400)
    with session() as s:
        metrics = {m.symbol: m for m in s.exec(select(Metric).where(col(Metric.symbol).in_(symbols))).all()}
        results = {b.symbol: b.day.isoformat() for b in s.exec(select(BoardMeeting).where(
            BoardMeeting.day >= calendar.today(), col(BoardMeeting.symbol).in_(symbols), col(BoardMeeting.purpose).icontains("result")).order_by(col(BoardMeeting.day).desc())).all()}
    log.step(f"Read {len(ideas)} ideas, their numbers, and news on {len(told)} of them")
    facts = {
        "for_day": about["for_day"], "market_mood": about["mood"],
        "sectors": [{k: r[k] for k in ("name", "phase", "ret_1m", "score")} for r in views.sectors()["rows"]],
        "strategies": {n: {"what": r["summary"], "record": record_of(r)} for n, r in records.items()},
        "ideas": [{
            "symbol": i.symbol, "name": i.name, "sector": i.sector, "strategy": i.strategy, "horizon": i.horizon, "sessions_held_at_most": i.hold, "close": i.close,
            "entry": i.entry, "stop": i.stop, "target": i.target, "why_the_code_chose_it": i.reasons, "known_risk": i.risk,
            "numbers": {k: getattr(m, k) for k in MEASURED if getattr(m, k) is not None} if (m := metrics.get(i.symbol)) else {},
            "results_due": results.get(i.symbol), "news_last_7_days": told.get(i.symbol, []),
        } for i in ideas],
    }
    out = log.ask(TASK, json.dumps(facts, default=str), Opinions, every([i.symbol for i in ideas]))
    by = {i.symbol: i for i in ideas}
    log.decide([AgentDecision(
        day=by[v.symbol].for_day, symbol=v.symbol, strategy=by[v.symbol].strategy, action=v.action, confidence=v.confidence, reason=v.reason, risk=v.risk,
        setup=setup(by[v.symbol], by[v.symbol].day, by[v.symbol].close, by[v.symbol].entry),
    ) for v in out.verdicts])
    good = [v.symbol for v in out.verdicts if v.action == "good"]
    return f"{len(good)} of {len(ideas)} ideas look good{': ' + ', '.join(good) if good else ''}. {out.market}"
