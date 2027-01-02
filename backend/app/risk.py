"""What may not be traded, and why: the stop-everything switch, the day's loss limit, how many positions,
and which mode is allowed. Asked before every entry, in every mode. Selling is never refused here."""

from __future__ import annotations

import math
import time
from datetime import datetime
from datetime import time as clock
from typing import Any

from sqlmodel import col, func, select, update

from app import settings
from app.backtest import costs, engine
from app.config import get_config
from app.core import security
from app.core.db import kv_get, kv_set, session
from app.core.models import EquityDay, PlanEvent, PlanOrder, TradePlan
from app.errors import Refused
from app.market.calendar import IST, today
from app.notify import notifier
from app.research import prices

PAPER_DAYS = 30
TYPED = {"semi": "REAL ORDERS", "live": "LIVE AUTO"}


def note(reason: str, status: str = "RISK") -> None:
    """Into the audit log, about no one plan."""
    with session() as s:
        s.add(PlanEvent(at=time.time(), status=status, reason=reason))
        s.commit()


def paper_days() -> int:
    """Trading days with a finished paper trade."""
    with session() as s:
        return s.exec(select(func.count(func.distinct(TradePlan.day))).where(TradePlan.mode == "paper", TradePlan.status == "CLOSED")).one()


def paper_profit() -> float:
    with session() as s:
        return s.exec(select(func.sum(TradePlan.pnl)).where(TradePlan.mode == "paper", TradePlan.status == "CLOSED")).one() or 0.0


def not_allowed(mode: str) -> str:
    """Why real orders cannot be sent in this mode, or ""."""
    if mode == "paper":
        return ""
    if not get_config().live_trading:
        return "real orders are off: set LIVE_TRADING=true in .env and restart"
    if security.using_default_pin():
        return "change the dashboard PIN first: it is the published default"
    if not notifier.tested(settings.load()):
        return "no alert would reach you: set up email under Settings, Notifications, and send a test that arrives"
    if mode == "live" and (days := paper_days()) < PAPER_DAYS:
        return f"automatic trading needs {PAPER_DAYS} trading days of paper results: there are {days}"
    if mode == "live" and (made := paper_profit()) <= 0:
        return f"automatic trading needs paper results that made money: they stand at ₹{made:,.0f}"
    return ""


def unproven(p: TradePlan, mode: str) -> str:
    """Why this plan's strategy may not have real money, or "". One share, confirmed by hand, may always go: it tests the way to FYERS."""
    if mode == "paper" or (mode == "semi" and p.qty == 1):
        return ""
    r = engine.stats().get(p.strategy)
    if r and r["enough"] and not r["paused"]:
        return ""
    return f"{r['label'] if r else p.strategy} has not earned money on past prices after costs: it stays on paper"


def set_mode(mode: str, typed: str) -> None:
    if why := not_allowed(mode):
        raise Refused(why)
    if mode != "paper" and typed != TYPED[mode]:
        raise Refused(f"type {TYPED[mode]} to confirm")
    settings.save(settings.load().model_copy(update={"mode": mode}))
    note(f"mode is now {mode}", "MODE")


def stop(close_all: bool) -> None:
    """No new trade in any mode until `resume`; with `close_all`, what is open is sold too."""
    kv_set("risk:stop", True)
    if close_all:
        with session() as s:
            # What is being bought this very moment too: it is sold as soon as it is held.
            s.exec(update(TradePlan).where(col(TradePlan.status).in_(("TRIGGERED", "ORDER_PLACED", "OPEN"))).values(close_asked=True))
            s.commit()
    note("everything stopped" + (", open positions are being sold" if close_all else ""), "STOP")


def resume() -> None:
    kv_set("risk:stop", False)
    note("new trades are allowed again", "STOP")


def pnl_of(p: TradePlan) -> float:
    """After charges: what it made, or would if sold at the last price."""
    if p.pnl is not None:
        return p.pnl
    if not p.entry_price or not p.held:
        return 0.0
    last = p.last or p.entry_price
    return (last - p.entry_price) * p.held - costs.charges(p.entry_price * p.held, last * p.held, p.exit_by is not None)


def _worth(p: TradePlan, sales: list[PlanOrder], price: float) -> float:
    """After charges: these sales, and what they left sold at `price`."""
    value = sum(r.filled * (r.price or 0) for r in sales) + (p.bought - sum(r.filled for r in sales)) * price
    bought = p.bought * (p.entry_price or 0)
    return value - bought - costs.charges(bought, value, p.exit_by is not None)


def pnl_today(p: TradePlan, start: float) -> float:
    """What it made since `start`, today's midnight: of a position from before, only what moved since the last close."""
    if not p.opened_at or p.opened_at >= start or not p.entry_price:
        return pnl_of(p)
    opened = datetime.fromtimestamp(p.opened_at, IST).date()
    with session() as s:
        sales = list(s.exec(select(PlanOrder).where(PlanOrder.plan_id == p.id, PlanOrder.side == "sell", PlanOrder.filled > 0)).all())
        last = s.exec(select(EquityDay.day, EquityDay.close).where(
            EquityDay.symbol == p.symbol, EquityDay.day >= opened, EquityDay.day < today()).order_by(col(EquityDay.day).desc()).limit(1)).first()
    # No close stored since it was bought: counted from the entry, as more is then held against the limit, not less.
    base = last[1] * math.prod(map(prices.stated_factor, prices.actions_since(p.symbol, last[0], today()))) if last else p.entry_price
    now = p.last if p.last and (p.last_at or 0) >= start else base
    whole = p.pnl if p.pnl is not None else _worth(p, sales, now)
    return whole - _worth(p, [r for r in sales if r.at < start], base)


def state(mode: str) -> dict[str, Any]:
    s_, start = settings.load(), datetime.combine(today(), clock(), IST).timestamp()
    with session() as s:
        active = s.exec(select(TradePlan).where(TradePlan.mode == mode, col(TradePlan.status).in_(("TRIGGERED", "ORDER_PLACED", "OPEN")))).all()
        closed = s.exec(select(TradePlan).where(TradePlan.mode == mode, TradePlan.status == "CLOSED", col(TradePlan.closed_at) >= start)).all()
    return {
        "mode": mode, "stopped": bool(kv_get("risk:stop")), "pnl": sum(pnl_today(p, start) for p in [*active, *closed]),
        "limit": s_.capital * s_.day_loss_pct / 100, "active": active, "most": s_.max_positions,
    }


def limit_hit(now: dict[str, Any]) -> bool:
    """Once hit, hit for the day: a bounce does not open it again."""
    key, mark = f"risk:limit:{now['mode']}", today().isoformat()
    if kv_get(key) == mark:
        return True
    if now["pnl"] > -now["limit"]:
        return False
    kv_set(key, mark)
    note(f"{now['mode']}: the day's loss limit of ₹{now['limit']:,.0f} is reached at ₹{now['pnl']:,.0f}", "LIMIT")
    return True


def refuse(p: TradePlan, mode: str) -> str:
    """Why this plan may not be entered now, or ""."""
    if why := not_allowed(mode):
        return why
    if why := unproven(p, mode):
        return why
    now, s_ = state(mode), settings.load()
    if now["stopped"]:
        return "everything is stopped"
    if limit_hit(now):
        return f"the day's loss limit of ₹{now['limit']:,.0f} is reached"
    others = [x for x in now["active"] if x.id != p.id]
    if len(others) >= s_.max_positions:
        return f"{s_.max_positions} positions are open already"
    if p.sector and sum(x.sector == p.sector for x in others) >= s_.max_per_sector:
        return f"{s_.max_per_sector} positions in {p.sector} already"
    if any(x.symbol == p.symbol for x in others):
        return f"{p.symbol} is held already"
    if sum((x.entry_price or x.high) * (x.held or x.qty) for x in others) + p.high * p.qty > s_.capital:
        return "the capital is used up"
    return ""
