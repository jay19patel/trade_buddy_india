"""How each judged trade went, taken or not, by the same rules a backtest uses. So the agents' yes can be
held against their no."""

from __future__ import annotations

from datetime import date, timedelta
from datetime import time as clock
from typing import Any

from sqlmodel import col, select

from app import plans, settings
from app.backtest import costs, engine, intraday
from app.brokers import account
from app.core.db import session
from app.core.models import AgentDecision
from app.errors import BrokerError
from app.nse.sync import last_trading_day
from app.research import prices
from app.strategies.base import Decision

YES, NO = ("good", "take"), ("neutral", "bad", "skip")
GIVE_UP_DAYS = 90  # intraday candles are not asked for later than this


def _decision(x: dict[str, Any], f: float) -> Decision:
    return Decision("buy", "", **{k: x[k] * f for k in ("entry", "low", "high", "stop", "target")})


def _daily(x: dict[str, Any], bars: list[prices.Bar]) -> tuple[float, float] | str | None:
    """(entry, exit), why there is none, or None: not over yet."""
    i = next((i for i, b in enumerate(bars) if b.day.isoformat() == x["day"]), None)
    if i is None:
        return "no prices"
    if i + 1 >= len(bars):
        return None
    # A split since then restated the prices: the levels move with them.
    ended = engine.follow(bars, i, _decision(x, bars[i].close / x["close"]), x["hold"])
    if ended is None:
        return "not entered"
    return None if ended[3] == "ended" else (ended[1], ended[2])


def _within_the_day(symbol: str, day: date, x: dict[str, Any]) -> tuple[float, float] | str:
    with account.client() as api:
        candles = api.candles(plans.ticker(symbol), 5, day - timedelta(days=7), day)
    got = intraday.follow(candles, day, _decision(x, 1), clock.fromisoformat(settings.load().intraday_exit))
    return (got[0], got[1]) if got else "not entered"


def update() -> str:
    end, s_ = last_trading_day(), settings.load()
    with session() as s:
        rows = [d for d in s.exec(select(AgentDecision).where(AgentDecision.outcome == "", col(AgentDecision.action).in_((*YES, *NO)))).all() if d.setup]
    rows = [d for d in rows if end and d.day <= end]
    if not rows or end is None:
        return "no decision to score"
    bars = prices.load(min(date.fromisoformat(d.setup["day"]) for d in rows), {d.symbol for d in rows})
    stake, done, login = s_.capital / s_.max_positions, 0, True
    for d in rows:
        got: tuple[float, float] | str | None = None
        if not d.setup["intraday"]:
            got = _daily(d.setup, bars.get(d.symbol, []))
        elif d.day < end - timedelta(days=GIVE_UP_DAYS):
            got = "no prices"
        elif login:
            try:
                got = _within_the_day(d.symbol, d.day, d.setup)
            except BrokerError as exc:  # not logged in: the next evening tries again
                account.heard(exc)
                login = False
        if got is None:
            continue
        with session() as s:
            row = s.get(AgentDecision, d.id)
            if row is None:
                continue
            if isinstance(got, str):
                row.outcome = got
            else:
                entry, exit = got
                net = 100 * ((exit - entry) / entry - costs.round_trip(entry, exit, stake / entry, d.setup["intraday"]) / stake)
                row.outcome, row.result_pct = "won" if net > 0 else "lost", round(net, 2)
            s.add(row)
            s.commit()
        done += 1
    return f"{done} decisions scored"


def _sum(v: list[float]) -> dict[str, Any]:
    """No average is claimed from fewer than 30."""
    enough = len(v) >= engine.ENOUGH
    return {"trades": len(v), "won_pct": round(100 * sum(x > 0 for x in v) / len(v)) if enough else None, "average_pct": round(sum(v) / len(v), 2) if enough else None}


def record() -> list[dict[str, Any]]:
    """Each agent's yes beside everything it was asked about, which is what the code alone would have traded."""
    out = []
    with session() as s:
        for agent in ("researcher", "fund_manager", "intraday"):
            rows = s.exec(select(AgentDecision).where(AgentDecision.agent == agent, col(AgentDecision.result_pct).is_not(None)).order_by(col(AgentDecision.id))).all()
            last = {(d.day, d.symbol): d for d in rows}.values()  # its last word counts
            out.append({"agent": agent, "needed": engine.ENOUGH, "all": _sum([d.result_pct or 0 for d in last]), "yes": _sum([d.result_pct or 0 for d in last if d.action in YES])})
    return out

