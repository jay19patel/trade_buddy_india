"""Invented positions, orders and trades, to see the pages before FYERS is connected.

    python -m app.brokers.demo

Prices are the real ones of those days; the dealing is made up. It is never mixed with a real account: it is
not added to one, every page says it is there, and the first login removes it.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from datetime import time as clock
from typing import Any

from sqlmodel import col, delete, select

from app.brokers.fyers import IST
from app.config import get_config
from app.core.db import init_db, kv_get, kv_set, session
from app.core.models import BrokerCharge, BrokerOrder, BrokerTrade, EquityDay
from app.errors import Refused

FLAG = "broker:demo"
INTRADAY = ("SBIN", "TATASTEEL", "INFY", "RELIANCE", "ICICIBANK")
HELD = (("NIFTYBEES", 120), ("HDFCBANK", 25), ("ITC", 80))  # bought on the first day, still there
SWINGS = (("TCS", 8, 5, 24), ("BHARTIARTL", 12, 18, 41), ("GOLDBEES", 200, 3, 50))  # share, quantity, bought and sold on session
SESSIONS = 65


def on() -> bool:
    return bool(kv_get(FLAG))


def clear() -> None:
    if not on():
        return
    with session() as s:
        for table in (BrokerOrder, BrokerTrade, BrokerCharge):
            s.exec(delete(table))
        s.commit()
    kv_set("broker:now", None)
    kv_set(FLAG, None)


def fill() -> str:
    with session() as s:
        if kv_get("broker:token") or (not on() and s.exec(select(BrokerTrade.id).limit(1)).first()):
            raise Refused("there is a real FYERS account here: demo data is not mixed with it")
        names = {*INTRADAY, *(h[0] for h in HELD), *(x[0] for x in SWINGS)}
        rows = s.exec(select(EquityDay).where(col(EquityDay.symbol).in_(names)).order_by(col(EquityDay.day).desc()).limit(SESSIONS * len(names))).all()
    bars = {(r.symbol, r.day): r for r in rows}
    days = sorted({r.day for r in rows})[-SESSIONS:]
    if len(days) < SESSIONS or any((n, d) not in bars for n in names for d in days):
        raise Refused(f"demo data needs {SESSIONS} days of NSE prices: download them on the System page first")
    clear()
    rng, last = random.Random(4), days[-1]  # noqa: S311 - the same demo every time
    orders: list[BrokerOrder] = []
    trades: list[BrokerTrade] = []

    def order(symbol: str, side: str, qty: int, price: float, day: date, at: clock, product: str, status: str = "filled", **kw: Any) -> None:
        id, when, done = f"demo-{len(orders) + 1}", datetime.combine(day, at, IST).timestamp(), status == "filled"
        price = round(price, 2)
        orders.append(BrokerOrder(**{"id": id, "at": when, "symbol": symbol, "side": side, "qty": qty, "filled": qty if done else 0, "status": status,
                                     "type": "Limit", "product": product, "limit_price": price, "price": price if done else None} | kw))
        if done:
            trades.append(BrokerTrade(id=id, at=when, order_id=id, symbol=symbol, side=side, qty=qty, price=price, value=qty * price,
                                      segment=11 if symbol.endswith(("CE", "PE")) else 10, product=product))

    def share(name: str) -> str:
        return f"NSE:{name}-EQ"

    def option(day: date) -> str:
        return f"NSE:NIFTY{day:%y}{day:%b}26000{rng.choice(('CE', 'PE'))}".upper()

    for name, qty in HELD:
        order(share(name), "buy", qty, bars[name, days[0]].close, days[0], clock(11, 5), "CNC")
    for name, qty, i, j in SWINGS:
        order(share(name), "buy", qty, bars[name, days[i]].close, days[i], clock(14, 40), "CNC")
        order(share(name), "sell", qty, bars[name, days[j]].close, days[j], clock(10, 25), "CNC")
    for day in days[:-1]:
        for name in rng.sample(INTRADAY, rng.randint(0, 2)):
            b, qty = bars[name, day], rng.randint(10, 60)
            side = "buy" if rng.random() < (0.72 if b.close > b.open else 0.4) else "sell"
            order(share(name), side, qty, b.open, day, clock(rng.randint(9, 11), rng.randint(20, 59)), "INTRADAY")
            order(share(name), "sell" if side == "buy" else "buy", qty, b.close, day, clock(rng.randint(12, 15), rng.randint(0, 14)), "INTRADAY")
        if rng.random() < 0.35:
            symbol, premium, side = option(day), rng.uniform(60, 160), rng.choice(("buy", "buy", "sell"))
            order(symbol, side, 65, premium, day, clock(rng.randint(9, 12), 30), "MARGIN")
            order(symbol, "sell" if side == "buy" else "buy", 65, premium * rng.uniform(0.7, 1.35), day, clock(rng.randint(13, 15), 10), "MARGIN")

    # The last day: two positions left open, one closed, and orders that did not fill.
    sbin, infy = bars["SBIN", last], bars["INFY", last]
    contract = f"NSE:NIFTY{last + timedelta(days=28):%y}{last + timedelta(days=28):%b}26000CE".upper()
    order(share("INFY"), "buy", 30, infy.open, last, clock(9, 32), "INTRADAY")
    order(share("INFY"), "sell", 30, infy.close, last, clock(13, 5), "INTRADAY")
    order(share("SBIN"), "buy", 40, sbin.open, last, clock(10, 12), "INTRADAY")
    order(contract, "sell", 65, 142, last, clock(11, 20), "MARGIN")
    order(share("SBIN"), "sell", 40, sbin.open * 0.99, last, clock(10, 13), "INTRADAY", "pending", type="SL-L", stop_price=round(sbin.open * 0.991, 2))
    order(share("RELIANCE"), "buy", 500, bars["RELIANCE", last].close, last, clock(12, 1), "INTRADAY", "rejected", message="Margin shortfall")
    order(share("TATASTEEL"), "buy", 100, bars["TATASTEEL", last].low * 0.98, last, clock(9, 45), "INTRADAY", "cancelled")

    def position(symbol: str, name: str, stock: str | None, product: str, side: str, qty: int, entry: float, price: float, booked: float = 0.0) -> dict[str, Any]:
        still = 0.0 if side == "closed" else (price - entry) * qty * (1 if side == "long" else -1)
        return {
            "symbol": symbol, "name": name, "stock": stock, "kind": "share" if stock else "call", "exchange": "NSE", "product": product, "side": side, "qty": qty,
            "bought": entry, "sold": price if side == "closed" else 0, "entry": None if side == "closed" else entry, "last": price,
            "realised": booked, "unrealised": still, "pnl": booked + still,
        }

    held = []
    for name, qty in HELD:
        cost, price = bars[name, days[0]].close, bars[name, last].close
        held.append({"symbol": share(name), "name": name, "exchange": "NSE", "qty": qty, "cost": cost, "last": price, "invested": cost * qty, "value": price * qty, "pnl": (price - cost) * qty})
    paid: dict[date, float] = {}
    for t in trades:
        day = datetime.fromtimestamp(t.at, IST).date()
        paid[day] = paid.get(day, 0) + 18 + t.value * 0.0003
    with session() as s:
        s.add_all([*orders, *trades, *(BrokerCharge(day=d, total=round(v, 2)) for d, v in paid.items())])
        s.commit()
    kv_set("broker:now", {
        "at": datetime.combine(last, clock(15, 30), IST).timestamp(), "holdings": held, "funds": {"total": 250_000, "used": 92_400, "available": 157_600},
        "positions": [
            position(share("SBIN"), "SBIN", "SBIN", "INTRADAY", "long", 40, sbin.open, sbin.close),
            position(contract, f"NIFTY {last + timedelta(days=28):%b %y} 26000 call", None, "MARGIN", "short", 65, 142, 128.5),
            position(share("INFY"), "INFY", "INFY", "INTRADAY", "closed", 0, infy.open, infy.close, (infy.close - infy.open) * 30),
        ],
    })
    kv_set(FLAG, True)
    return f"{len(orders)} orders, {len(trades)} fills over {len(days)} sessions"


if __name__ == "__main__":
    init_db(get_config().db_path)
    print(fill())
