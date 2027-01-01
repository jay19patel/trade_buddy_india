"""Every 15 minutes the code looks which of tonight's intraday ideas are at their level; only then is the
model asked. It may act only once the strategy has a record that makes money."""

from __future__ import annotations

import json
import time
from datetime import datetime
from datetime import time as clock
from typing import Any, Literal

from pydantic import BaseModel
from sqlmodel import col, select

from app import plans
from app.agents.base import AGENT, Log, Verdict, approve, every, latest, news, record_of, setup
from app.backtest import engine
from app.brokers import account
from app.core.db import kv_get, kv_set, session
from app.core.models import AgentDecision, Idea, TradePlan
from app.errors import BrokerError, Refused
from app.market import calendar
from app.market.calendar import IST
from app.trader import Feed
from app.triggers import Quote

SINCE, UNTIL = clock(9, 30), clock(14, 30)
NEAR = 0.995  # of the level: close enough to be asked about
MOST_A_DAY, MOST_LOST = 3, 2  # trades it may start, and losses after which it stops
TASK = """It is during market hours. Each candidate is at or near the level it must cross to be bought, and is sold the same day. Decide:
"take", "skip" (not today), or "wait" (ask again in 15 minutes). Most breakouts fail: take one only when the price holds above the
day's average price (`vwap`), the sector and the mood agree, and no news explains the move as a passing one."""


class Call(Verdict):
    action: Literal["take", "skip", "wait"]


class Calls(BaseModel):
    verdicts: list[Call]


def _now() -> datetime:
    return datetime.now(IST)


def blocked() -> str:
    """Why it only advises, or ""."""
    bad = [r["label"] for r in engine.stats().values() if r["horizon"] == "intraday" and (r["paused"] or not r["enough"])]
    return f"advice only: no winning record yet for {', '.join(bad)}" if bad else ""


def candidates(feed: Any = None) -> list[tuple[Idea, Quote]]:
    now = _now()
    hours = calendar.hours(now.date())
    if hours is None or not SINCE <= now.time() <= UNTIL:
        return []
    judged = {k for k, d in latest("intraday", now.date()).items() if d.action != "wait"}
    with session() as s:
        busy = {p.symbol for p in s.exec(select(TradePlan).where(TradePlan.day == now.date(), col(TradePlan.status).not_in(("DRAFT", "CANCELLED")))).all()}
        ideas = [i for i in s.exec(select(Idea).where(Idea.for_day == now.date(), Idea.horizon == "intraday").order_by(col(Idea.score).desc())).all() if i.symbol not in judged | busy]
    if not ideas:
        return []
    names = {plans.ticker(i.symbol): i for i in ideas}
    try:
        quotes = (feed or Feed()).quotes(list(names), now)
    except BrokerError as exc:
        account.heard(exc)
        kv_set("agents:scan", {"at": time.time(), "text": f"no live prices: {exc}"})
        return []
    found = [(i, quotes[t][0]) for t, i in names.items() if t in quotes and i.stop < quotes[t][0].open <= i.high and i.entry * NEAR <= quotes[t][0].price <= i.high]
    kv_set("agents:scan", {"at": time.time(), "text": f"{len(found)} of {len(ideas)} intraday ideas are at their level"})
    return found


def due() -> bool:
    return bool(candidates())


def _may_act() -> str:
    """Why it may not start a trade now, or ""."""
    if why := blocked():
        return why
    with session() as s:
        mine = s.exec(select(TradePlan).where(TradePlan.day == calendar.today(), TradePlan.approved_by == AGENT, TradePlan.horizon == "intraday")).all()
    if len(mine) >= MOST_A_DAY:
        return f"{MOST_A_DAY} trades today already"
    if sum((p.pnl or 0) < 0 for p in mine) >= MOST_LOST:
        return f"{MOST_LOST} losses today: no more"
    return ""


def run(log: Log) -> str:
    found = candidates()
    if not found:
        return "Nothing is at its level, or the market is closed"
    records, mood = engine.stats(), (kv_get("ideas") or {}).get("mood") or {}
    told = news({i.symbol for i, _ in found}, time.time() - 2 * 86_400)
    log.step(f"{len(found)} at their level: {', '.join(i.symbol for i, _ in found)}")
    facts = {
        "now": f"{_now():%H:%M}", "market_mood": mood, "strategies": {n: record_of(r) for n, r in records.items() if n in {i.strategy for i, _ in found}},
        "candidates": [{
            "symbol": i.symbol, "sector": i.sector, "strategy": i.strategy, "level": i.entry, "bought_at_most_at": i.high, "stop": i.stop, "target": i.target,
            "price": q.price, "open": q.open, "vwap": q.average, "last_close": i.close, "why_the_code_chose_it": i.reasons, "news": told.get(i.symbol, []),
        } for i, q in found],
    }
    out = log.ask(TASK, json.dumps(facts, default=str), Calls, every([i.symbol for i, _ in found]))
    by = {i.symbol: i for i, _ in found}
    log.decide([AgentDecision(
        day=by[v.symbol].for_day, symbol=v.symbol, strategy=by[v.symbol].strategy, action=v.action, confidence=v.confidence, reason=v.reason, risk=v.risk,
        setup=setup(by[v.symbol], by[v.symbol].day, by[v.symbol].close, by[v.symbol].entry),
    ) for v in out.verdicts])
    taken = [v.symbol for v in out.verdicts if v.action == "take"]
    if log.settings.ai_auto:
        for symbol in taken:
            if why := _may_act():
                log.step(f"Not acted on: {why}")
                break
            i = by[symbol]
            with session() as s:
                p = s.exec(select(TradePlan).where(TradePlan.day == i.for_day, TradePlan.symbol == symbol, TradePlan.status == "DRAFT")).first()
            try:
                approve(log, p or plans.add_idea(i.id or 0))
            except Refused as exc:
                log.step(f"{symbol}: {exc}")
    return f"Take {len(taken)} of {len(found)}{': ' + ', '.join(taken) if taken else ''}"
