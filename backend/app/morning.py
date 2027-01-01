"""08:45: is everything ready for the plans of today, and what did their companies announce overnight?"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta

from sqlmodel import select

from app import plans, risk, settings
from app.brokers import account
from app.core.db import kv_get, session
from app.core.events import publish
from app.core.models import TradePlan
from app.errors import BrokerError
from app.market.calendar import IST, today
from app.notify import notifier
from app.nse.client import SITE, NseClient


def _announced(since: datetime) -> dict[str, list[str]]:
    """What companies told NSE since then, by symbol."""
    client = NseClient()
    try:
        raw = client.get(f"{SITE}/api/corporate-announcements?index=equities&from_date={since:%d-%m-%Y}&to_date={today():%d-%m-%Y}")
    finally:
        client.close()
    out: dict[str, list[str]] = {}
    for r in json.loads(raw):
        if datetime.fromisoformat(r["sort_date"]).replace(tzinfo=IST) >= since:
            out.setdefault(r["symbol"], []).append(r["desc"])
    return out


def check() -> str:
    day = today()
    with session() as s:
        rows = s.exec(select(TradePlan).where(TradePlan.day == day)).all()
        held = s.exec(select(TradePlan).where(TradePlan.status == "OPEN")).all()
    approved, drafts = [p for p in rows if p.status == "APPROVED"], [p for p in rows if p.status == "DRAFT"]
    lines, bad = [f"{len(approved)} approved, {len(drafts)} waiting for your approval, {len(held)} open."], []
    try:
        with account.client() as api:
            if not api.quotes(["NSE:NIFTY50-INDEX"]):
                bad.append("FYERS sends no prices")
    except BrokerError as exc:
        account.heard(exc)
        bad.append(f"no live prices: {exc}")
    if time.time() - (kv_get("trader:beat") or {}).get("at", 0) > 90:
        bad.append("the trader is not running: start it, or nothing will be entered or sold")
    mode = settings.load().mode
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
