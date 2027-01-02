"""The trade plan: tonight's best ideas as drafts, what the owner makes of them, and the one way a plan
changes status. The worker drafts, the API approves and edits, the trader (`app.trader`) does the rest."""

from __future__ import annotations

import time
from datetime import date, timedelta
from datetime import time as clock
from typing import Any

from sqlmodel import col, delete, func, select, update

from app import settings
from app.backtest import engine
from app.core.db import kv_get, session
from app.core.models import EquityDay, Idea, PlanEvent, PlanOrder, TradePlan
from app.errors import NotFound, Refused
from app.market import calendar
from app.research.ideas import LEAST_REWARD

NEXT = {
    "DRAFT": {"APPROVED", "CANCELLED", "EXPIRED"}, "APPROVED": {"DRAFT", "ARMED", "CANCELLED", "EXPIRED"},
    "ARMED": {"TRIGGERED", "SKIPPED", "EXPIRED", "CANCELLED"}, "TRIGGERED": {"ORDER_PLACED", "SKIPPED", "CANCELLED", "FAILED"},
    "ORDER_PLACED": {"OPEN", "SKIPPED", "FAILED"}, "OPEN": {"CLOSED", "FAILED"},
}
BUY_AT = "09:20"  # near the open, where the backtest buys; not at it, when the first prices still jump
WAITING = ("DRAFT", "APPROVED", "ARMED")
EDITABLE = ("trigger", "at", "since", "until", "level", "volume_x", "with_index", "low", "high", "stop", "target", "target2", "trail", "qty", "exit_by")


def move(id: int, status: str, reason: str, **changes: Any) -> bool:
    """Change a plan's status and write down why. False when another process moved it first: then nothing
    is changed, and the caller must not go on."""
    allowed = [a for a, b in NEXT.items() if status in b]
    with session() as s:
        done = s.exec(update(TradePlan).where(col(TradePlan.id) == id, col(TradePlan.status).in_(allowed)).values(status=status, reason=reason, **changes)).rowcount
        if done:
            s.add(PlanEvent(plan_id=id, at=time.time(), status=status, reason=reason))
        s.commit()
    return bool(done)


def get(id: int) -> TradePlan:
    with session() as s:
        p = s.get(TradePlan, id)
    if p is None:
        raise NotFound("no such plan")
    return p


def put(id: int, **changes: Any) -> None:
    """Change fields, never the status."""
    with session() as s:
        s.exec(update(TradePlan).where(col(TradePlan.id) == id).values(**changes))
        s.commit()


def ticker(symbol: str) -> str:
    with session() as s:
        series = s.exec(select(EquityDay.series).where(EquityDay.symbol == symbol).order_by(col(EquityDay.day).desc()).limit(1)).first()
    return f"NSE:{symbol}-{series or 'EQ'}"


def _from(i: Idea) -> TradePlan:
    s_, breakout, intraday = settings.load(), engine.classes()[i.strategy].breakout, i.horizon == "intraday"
    return TradePlan(
        day=i.for_day, created=time.time(), symbol=i.symbol, ticker=ticker(i.symbol), sector=i.sector, horizon=i.horizon, strategy=i.strategy,
        status="DRAFT", trigger="combined" if breakout else "time", at=BUY_AT, level=i.entry if breakout else None, low=i.low, high=i.high, stop=i.stop,
        target=i.target, target2=i.target2, trail=s_.trail, qty=i.qty, exit_by=s_.intraday_exit if intraday else None, hold=i.hold, expected=i.expected,
        reason="from tonight's ideas",
    )


def _held() -> set[str]:
    with session() as s:
        return set(s.exec(select(TradePlan.symbol).where(col(TradePlan.status).in_(("TRIGGERED", "ORDER_PLACED", "OPEN")))).all())


def draft() -> str:
    """The best of tonight's ideas, as many as the market's mood allows, in place of drafts nobody touched.
    Long-term ideas are left to the owner. One with a losing record is never drafted."""
    about = kv_get("ideas")
    if not about:
        return "no plan"
    for_day, s_ = date.fromisoformat(about["for_day"]), settings.load()
    if for_day < calendar.today():
        return f"no plan: the newest data is of {about['day']}, too old"
    paused = {name for name, r in engine.stats().items() if r["paused"]}
    with session() as s:
        untouched = s.exec(select(TradePlan.id).where(TradePlan.day == for_day, TradePlan.status == "DRAFT", TradePlan.reason == "from tonight's ideas")).all()
        s.exec(delete(PlanEvent).where(col(PlanEvent.plan_id).in_(untouched)))  # their numbers may be given out again
        s.exec(delete(TradePlan).where(col(TradePlan.id).in_(untouched)))
        s.commit()
        taken = {p.symbol: p.sector for p in s.exec(select(TradePlan).where(TradePlan.day == for_day, TradePlan.status != "CANCELLED")).all()}
        ideas = s.exec(select(Idea).where(Idea.for_day == for_day, Idea.horizon != "long_term").order_by(col(Idea.score).desc())).all()
    made, held = 0, _held()
    for i in ideas:
        if len(taken) >= about["mood"]["max_trades"]:
            break
        if i.symbol in taken or i.symbol in held or i.strategy in paused or (i.expected is not None and i.expected <= 0):
            continue
        if i.sector and sum(x == i.sector for x in taken.values()) >= s_.max_per_sector:
            continue
        add(i)
        taken[i.symbol] = i.sector
        made += 1
    return f"{made} drafted for {for_day:%d %b}"


def add(i: Idea) -> TradePlan:
    with session() as s:
        p = _from(i)
        s.add(p)
        s.commit()
        s.add(PlanEvent(plan_id=p.id, at=time.time(), status="DRAFT", reason=p.reason))
        s.commit()
    return p


def add_idea(id: int) -> TradePlan:
    with session() as s:
        i = s.get(Idea, id)
        if i is None:
            raise NotFound("no such idea")
        if i.for_day < calendar.today():
            raise Refused("this idea was for a day that is over")
        if s.exec(select(TradePlan).where(TradePlan.day == i.for_day, TradePlan.symbol == i.symbol, TradePlan.status != "CANCELLED")).first():
            raise Refused(f"{i.symbol} is in the plan already")
    return add(i)


# -- the owner's part --------------------------------------------------------------------------------------


def check(p: TradePlan) -> None:
    s_ = settings.load()
    if not 0 < p.stop < p.low <= p.high < p.target <= p.target2:
        raise Refused("prices must run: stop, entry zone, target 1, target 2")
    if p.trigger != "time" and (p.level is None or not p.low <= p.level <= p.high):
        raise Refused("the price to cross must be inside the entry zone")
    entry = p.level if p.trigger != "time" and p.level else (p.low + p.high) / 2
    if (p.target - entry) / (entry - p.stop) < LEAST_REWARD - 0.01:  # rounding to paise
        raise Refused("the reward is below 1.5 times the risk")
    if p.qty < 1:
        raise Refused("the quantity must be at least 1")
    if (risk := (p.high - p.stop) * p.qty) > (most := s_.capital * s_.trade_risk_pct / 100) * 1.001:
        raise Refused(f"this risks ₹{risk:,.0f}; one trade may risk ₹{most:,.0f}: lower the quantity")
    if p.high * p.qty > (most := s_.capital / s_.max_positions) * 1.001:
        raise Refused(f"this needs ₹{p.high * p.qty:,.0f}; one trade may use ₹{most:,.0f}: lower the quantity")
    hours = calendar.hours(p.day)
    if hours is None:
        raise Refused("the market has no session on this day")
    times = [p.at] if p.trigger == "time" else [p.since, p.until]
    times = [clock.fromisoformat(x) for x in [*times, *([p.exit_by] if p.exit_by else [])]]
    if times != sorted(set(times)) or times[0] < hours.opens or times[-1] >= hours.fno_closes:
        raise Refused(f"times must be in order, and between {hours.opens:%H:%M} and {hours.fno_closes:%H:%M}")


def edit(id: int, changes: dict[str, Any]) -> None:
    p = get(id)
    if p.status not in ("DRAFT", "APPROVED"):
        raise Refused("only a plan that is not armed yet can be changed")
    if p.exit_by and changes.get("exit_by", p.exit_by) is None:
        raise Refused("an intraday plan needs its exit time")
    if not p.exit_by:
        changes.pop("exit_by", None)
    new = TradePlan(**p.model_dump() | changes)
    check(new)
    # An approval was for what was there before.
    if p.status == "APPROVED" and not move(id, "DRAFT", "changed: approve it again"):
        raise Refused("it was armed a moment ago")
    with session() as s:
        done = s.exec(update(TradePlan).where(col(TradePlan.id) == id, col(TradePlan.status) == "DRAFT").values(
            expected=None, reason="changed by you", **{k: v for k, v in changes.items() if k in EDITABLE})).rowcount
        s.commit()
    if not done:
        raise Refused("it was changed elsewhere a moment ago")


def approve(id: int, by: str = "you") -> None:
    p = get(id)
    if p.day < calendar.today():
        raise Refused("this plan's day is over")
    check(p)
    if not move(id, "APPROVED", f"approved by {'an AI agent, on paper only' if by == 'agent' else by}", approved_by=by):
        raise Refused(f"a plan that is {p.status} cannot be approved")


def copy(p: TradePlan, mode: str, at: float) -> TradePlan:
    """The real trade beside a paper trade just entered: the same plan and as many shares, with a life of its own."""
    kept = {k: getattr(p, k) for k in ("day", "symbol", "ticker", "sector", "horizon", "strategy", "expected", *EDITABLE)}
    why = f"copies paper trade {p.id}"
    with session() as s:
        real = TradePlan(**kept | {"qty": p.bought}, hold=p.hold, created=at, status="TRIGGERED", mode=mode, paper_id=p.id, triggered_at=at, reason=why)
        s.add(real)
        s.flush()
        s.add(PlanEvent(plan_id=real.id, at=time.time(), status="TRIGGERED", reason=why))
        s.commit()
    return real


def end_copy(paper_id: int) -> None:
    """Its paper trade is over: the real one is sold too, or not bought any more."""
    with session() as s:
        real = s.exec(select(TradePlan).where(TradePlan.paper_id == paper_id, col(TradePlan.status).in_(("TRIGGERED", "ORDER_PLACED", "OPEN")))).first()
    if real and real.id and not (real.status == "TRIGGERED" and move(real.id, "SKIPPED", "its paper trade is over")):
        put(real.id, close_asked=True)


def reject(id: int) -> None:
    if not move(id, "CANCELLED", "cancelled by you"):
        raise Refused("it can no longer be cancelled: sell it from the Live Monitor instead")


def confirm(id: int) -> None:
    p = get(id)
    if p.status != "TRIGGERED" or p.mode != "semi":
        raise Refused("this plan is not waiting for a confirmation")
    put(id, confirmed=True)


def ask_close(id: int) -> None:
    if get(id).status != "OPEN":
        raise Refused("this plan has no open position")
    put(id, close_asked=True)


def raise_stop(id: int, price: float) -> None:
    """Up only: a stop is never moved away from the price."""
    with session() as s:
        done = s.exec(update(TradePlan).where(
            col(TradePlan.id) == id, col(TradePlan.status) == "OPEN", func.coalesce(TradePlan.stop_now, TradePlan.stop) < price, col(TradePlan.last) > price,
        ).values(stop_now=round(price, 2))).rowcount
        if done:
            s.add(PlanEvent(plan_id=id, at=time.time(), status="TRAIL", reason=f"the stop was raised to ₹{price:,.2f} by an AI agent"))
        s.commit()
    if not done:
        raise Refused("a stop can only be raised, to below the last price, on an open trade")


def let_go(id: int) -> None:
    """The owner deals with the position by hand: this app stops watching it."""
    if not move(id, "FAILED", "you took it over: this app no longer watches it", held=0):
        raise Refused("only a plan with an order or a position can be let go")


def expire(before: date) -> int:
    """Plans of days before this one that were never entered."""
    with session() as s:
        old = s.exec(select(TradePlan.id, TradePlan.status).where(TradePlan.day < before, col(TradePlan.status).in_(WAITING))).all()
    return sum(move(id, "EXPIRED", "its day is over" if status != "DRAFT" else "never approved") for id, status in old if id)


# -- what the pages read --------------------------------------------------------------------------------------


def _view(p: TradePlan, events: list[PlanEvent]) -> dict[str, Any]:
    from app.risk import pnl_of

    return p.model_dump() | {
        "risk_rupees": round((p.high - p.stop) * p.qty), "reward_rupees": round((p.target - p.high) * p.qty), "pnl": pnl_of(p) if p.entry_price else None,
        "events": [e.model_dump() for e in events],
    }


def _views(*where: Any, limit: int = 200) -> list[dict[str, Any]]:
    with session() as s:
        rows = s.exec(select(TradePlan).where(*where).order_by(col(TradePlan.day).desc(), col(TradePlan.id)).limit(limit)).all()
        events: dict[int, list[PlanEvent]] = {}
        for e in s.exec(select(PlanEvent).where(col(PlanEvent.plan_id).in_([p.id for p in rows])).order_by(col(PlanEvent.id))).all():
            events.setdefault(e.plan_id or 0, []).append(e)
    return [_view(p, events.get(p.id or 0, [])) for p in rows]


def upcoming() -> dict[str, Any]:
    now = calendar.today()
    day = now if calendar.trading_day(now) else calendar.next_trading_day(now)
    with session() as s:
        last = s.exec(select(TradePlan.day).where(TradePlan.day >= now).order_by(col(TradePlan.day).desc()).limit(1)).first()
    return {"day": last or day, "plans": _views(TradePlan.day == (last or day), col(TradePlan.paper_id).is_(None))}


def trader() -> dict[str, Any]:
    """Whether the trading process is alive, by its own word."""
    beat = kv_get("trader:beat") or {}
    return {"up": time.time() - beat.get("at", 0) < 90, "at": beat.get("at"), "trouble": beat.get("trouble", "")}


def live() -> dict[str, Any]:
    """Today's plans, and everything still open from before."""
    from app import risk
    from app.brokers import account

    s_ = settings.load()
    now = risk.state(s_.mode)
    with session() as s:
        log = s.exec(select(PlanEvent).where(PlanEvent.at > time.time() - 7 * 86_400).order_by(col(PlanEvent.id).desc()).limit(100)).all()
        orders = s.exec(select(PlanOrder).where(PlanOrder.at > time.time() - 86_400).order_by(col(PlanOrder.at).desc())).all()
    return {
        "mode": s_.mode, "stopped": now["stopped"], "pnl": now["pnl"], "limit": now["limit"], "limit_hit": risk.limit_hit(now), "most": now["most"],
        "open": sum(p.status == "OPEN" for p in now["active"]), "paper_days": risk.paper_days(), "paper_days_needed": risk.PAPER_DAYS,
        "not_allowed": {m: risk.not_allowed(m) for m in ("semi", "live")}, "typed": risk.TYPED,
        "trader": trader(), "connected": account.connected(),
        "plans": _views((TradePlan.day == calendar.today()) & (TradePlan.status != "DRAFT") | (TradePlan.status == "OPEN")
                        | col(TradePlan.paper_id).in_(select(TradePlan.id).where(TradePlan.status == "OPEN"))),
        "orders": [o.model_dump() for o in orders], "log": [e.model_dump() for e in log],
    }


def sum_up(rows: list[TradePlan]) -> dict[str, Any]:
    """Finished trades, in the order they ended."""
    total = peak = worst = 0.0
    curve, by = [], {}
    for p in rows:
        total += p.pnl or 0
        peak = max(peak, total)
        worst = min(worst, total - peak)
        curve.append({"at": p.closed_at, "total": round(total)})
        r = by.setdefault(p.strategy, {"strategy": p.strategy, "trades": 0, "won": 0, "pnl": 0.0, "expected": 0.0})
        r["trades"] += 1
        r["won"] += (p.pnl or 0) > 0
        r["pnl"] += p.pnl or 0
        r["expected"] = None if r["expected"] is None or p.expected is None else r["expected"] + p.expected
    return {
        "trades": len(rows), "win_rate": round(100 * sum((p.pnl or 0) > 0 for p in rows) / len(rows), 1) if rows else None, "pnl": total,
        "max_drawdown": worst, "curve": curve, "strategies": list(by.values()),
    }


def results() -> dict[str, Any]:
    """Finished trades on paper and with real money, never added together."""
    with session() as s:
        closed = s.exec(select(TradePlan).where(TradePlan.status == "CLOSED").order_by(col(TradePlan.closed_at))).all()
    since = calendar.today() - timedelta(days=60)
    return {
        "paper": sum_up([p for p in closed if p.mode == "paper"]), "real": sum_up([p for p in closed if p.mode != "paper"]),
        "plans": _views(col(TradePlan.status).in_(("CLOSED", "SKIPPED", "EXPIRED", "FAILED", "CANCELLED")), TradePlan.day >= since),
    }
