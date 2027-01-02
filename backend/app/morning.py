"""08:45: is everything ready for the plans of today, and what did their companies announce overnight? And from
then on, every few minutes: is the trader alive, and can it reach FYERS?"""

from __future__ import annotations

import time
from datetime import datetime, timedelta

from sqlmodel import col, select

from app import news, plans, risk, settings
from app.brokers import account, fyers
from app.core.db import kv_get, kv_set, session
from app.core.events import publish
from app.core.models import CalendarDay, TradePlan
from app.errors import BrokerError
from app.market import calendar
from app.market.calendar import IST, today
from app.notify import notifier


def _announced(since: datetime) -> dict[str, list[str]]:
    """What companies told NSE since then, by symbol."""
    news.update(since.date())
    out: dict[str, list[str]] = {}
    for n in news.find(since.timestamp()):
        out.setdefault(n.symbol, []).append(n.subject)
    return out


GUARD_BEFORE = timedelta(minutes=30)  # the opening: time enough to log in
TELL_AGAIN = 900  # seconds


def guard(now: datetime) -> str:
    """Tell, again and again, when what is open or planned for today is watched by no one. Returns what is wrong, or ""."""
    hours = calendar.hours(now.date())
    if hours is None:
        return ""
    opens = datetime.combine(now.date(), hours.opens, IST)
    if not opens - GUARD_BEFORE <= now < datetime.combine(now.date(), hours.fno_closes, IST):
        return ""
    with session() as s:
        held = s.exec(select(TradePlan).where(col(TradePlan.status).in_(("ORDER_PLACED", "OPEN")))).all()
        planned = s.exec(select(TradePlan.id).where(TradePlan.day == now.date(), col(TradePlan.status).in_(("APPROVED", "ARMED", "TRIGGERED")))).all()
    if not held and not planned:
        return ""
    bad = []
    if not plans.trader()["up"]:
        bad.append("the trader is not running: start it, or nothing is entered or sold")
    if now < opens and not account.connected():  # from the opening on the trader itself tells of this
        bad.append("log in to FYERS before the market opens: there are no prices without it")
    if bad and (real := sum(p.mode != "paper" for p in held)):
        bad.append(f"{real} real position{'s have' if real > 1 else ' has'} no stop order at FYERS today until this is done")
    if not bad or now.timestamp() - (kv_get("guard:told") or 0) < TELL_AGAIN:
        return ""
    kv_set("guard:told", now.timestamp())
    text = f"{'; '.join(bad)}. {len(held)} open, {len(planned)} planned."
    publish("TradeAlert", f"ACT NOW: {text}", "error")
    notifier.send(settings.load(), "ACT NOW: trading is not watched", text)
    return text


def check() -> str:
    day = today()
    with session() as s:
        rows = s.exec(select(TradePlan).where(TradePlan.day == day)).all()
        held = s.exec(select(TradePlan).where(TradePlan.status == "OPEN")).all()
        unknown = s.exec(select(CalendarDay).where(CalendarDay.kind == "special", col(CalendarDay.opens).is_(None), col(CalendarDay.day).between(day, day + timedelta(days=7)))).all()
    approved, drafts = [p for p in rows if p.status == "APPROVED"], [p for p in rows if p.status == "DRAFT"]
    lines, bad = [f"{len(approved)} approved, {len(drafts)} waiting for your approval, {len(held)} open."], []
    bad += [f"{d.name} on {d.day:%d %b} is a special session: enter its times under Settings, Calendar, or nothing is watched in it" for d in unknown]
    mode = settings.load().mode
    try:
        with account.client() as api:
            if not api.quotes(["NSE:NIFTY50-INDEX"]):
                bad.append("FYERS sends no prices")
            if mode != "paper" and not fyers.need(fyers.need(api.read("/profile"), "data"), "ddpi_enabled"):
                bad.append("DDPI is not active in your FYERS account: shares held overnight cannot be sold by this app until it is")
    except BrokerError as exc:
        account.heard(exc)
        bad.append(f"FYERS: {exc}")
    if time.time() - (kv_get("trader:beat") or {}).get("at", 0) > 90:
        bad.append("the trader is not running: start it, or nothing will be entered or sold")
    if why := risk.not_allowed(mode):
        bad.append(why)
    if kv_get("risk:stop"):
        bad.append("everything is stopped: no new trade until you allow it on the Live Monitor")
    watched = [*approved, *drafts, *held]
    if watched:
        try:
            news = _announced(datetime.now(IST) - timedelta(days=4))
        except Exception as exc:  # NSE's list is a help, not a condition
            bad.append(f"the companies' announcements could not be read ({type(exc).__name__})")
            news = {}
        for p in watched:
            since = datetime.fromtimestamp(p.created, IST)
            if found := news.get(p.symbol):
                text = "; ".join(dict.fromkeys(found))[:300]
                plans.put(p.id or 0, news=text)
                lines.append(f"News, {p.symbol} (plan of {since:%d %b}): {text}")
    text = "\n".join([f"Mode: {mode}.", *lines, *(f"PROBLEM: {b}" for b in bad)])
    if watched or bad:
        publish("TradeAlert", text, "warning" if bad else "info")
        notifier.send(settings.load(), "Before the market opens", text)
    return f"{lines[0]} {len(bad)} problems" + (f": {'; '.join(bad)}" if bad else "")
