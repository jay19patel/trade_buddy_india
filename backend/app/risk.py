"""What may not be traded, and why: the stop-everything switch, the day's loss limit, how many positions,
and which mode is allowed. Asked before every entry, in every mode. Selling is never refused here."""

from __future__ import annotations

import time
from datetime import datetime
from datetime import time as clock
from typing import Any

from sqlmodel import col, func, select

from app import settings
from app.backtest import costs
from app.config import get_config
from app.core import security
from app.core.db import kv_get, kv_set, session
from app.core.models import PlanEvent, TradePlan
from app.errors import Refused
from app.market.calendar import IST, today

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


def not_allowed(mode: str) -> str:
    """Why real orders cannot be sent in this mode, or ""."""
    if mode == "paper":
        return ""
    if not get_config().live_trading:
        return "real orders are off: set LIVE_TRADING=true in .env and restart"
    if security.using_default_pin():
        return "change the dashboard PIN first: it is the published default"
    if mode == "live" and (days := paper_days()) < PAPER_DAYS:
        return f"automatic trading needs {PAPER_DAYS} trading days of paper results: there are {days}"
    return ""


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
            for p in s.exec(select(TradePlan).where(TradePlan.status == "OPEN")).all():
                p.close_asked = True
                s.add(p)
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


def state(mode: str) -> dict[str, Any]:
    s_, start = settings.load(), datetime.combine(today(), clock(), IST).timestamp()
    with session() as s:
        active = s.exec(select(TradePlan).where(TradePlan.mode == mode, col(TradePlan.status).in_(("TRIGGERED", "ORDER_PLACED", "OPEN")))).all()
        closed = s.exec(select(TradePlan).where(TradePlan.mode == mode, TradePlan.status == "CLOSED", col(TradePlan.closed_at) >= start)).all()
    return {
        "mode": mode, "stopped": bool(kv_get("risk:stop")), "pnl": sum(map(pnl_of, active)) + sum(map(pnl_of, closed)),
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
