"""The owner's money: how much there is, how it is split between buckets, and what needs doing.

Entered by hand (there is no broker) and priced at NSE's last close. The split, the risk limits and the
bucket rules are rules of thumb, not something measured on past data.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlmodel import col, select

from app.core.db import kv_get, kv_set, session
from app.core.models import EquityDay, FnoDay, Holding, Metric, Security
from app.errors import NotFound, Refused
from app.nse.sync import last_trading_day, today
from app.research import prices, views


@dataclass(frozen=True)
class Bucket:
    label: str
    share: float  # % of all the money, until the owner changes it
    review: str
    derivatives: bool = False
    risk: float | None = None  # % of all the money one trade may lose; None: held through falls, no stop


BUCKETS = {
    "etf": Bucket("ETFs", 45, "monthly"),
    "long_term": Bucket("Long term", 20, "every quarter"),
    "short_term": Bucket("Short term", 10, "weekly", risk=1.0),
    "swing": Bucket("Swing", 10, "stops daily, new trades weekly", risk=0.5),
    "intraday": Bucket("Intraday", 5, "closed the same day", derivatives=True, risk=0.5),
    "options": Bucket("Options", 5, "daily", derivatives=True, risk=0.5),
}  # what is left, 5% here, stays in cash
DAY_LOSS = 1.0  # % of all the money lost on intraday and options in a day, after which to stop
DRIFT = 5.0  # points a bucket may be from its share
ONE_STOCK, ONE_INDUSTRY = 6.0, 15.0  # % of all the money
EXPIRY_NEAR = 2  # days


def plan() -> dict[str, Any]:
    stored = kv_get("portfolio") or {}
    return {"capital": stored.get("capital", 0.0), "shares": {k: stored.get("shares", {}).get(k, b.share) for k, b in BUCKETS.items()}}


def save_plan(capital: float, shares: dict[str, float]) -> None:
    if set(shares) != set(BUCKETS) or any(v < 0 for v in shares.values()):
        raise Refused("every bucket needs a share of 0% or more")
    if sum(shares.values()) > 100:
        raise Refused(f"the shares add up to {sum(shares.values()):g}%: 100% is all there is")
    kv_set("portfolio", {"capital": capital, "shares": shares})


# -- entering and closing -------------------------------------------------------------------------------


def _check(h: Holding) -> None:
    bucket = BUCKETS[h.bucket]
    if h.day > today() or (h.exit_day and not h.day <= h.exit_day <= today()):
        raise Refused("a trade cannot be in the future, or closed before it was opened")
    if h.kind == "share":
        with session() as s:
            known = s.get(Security, h.symbol)
        if known is None:
            raise NotFound(f"{h.symbol!r} is not a stock or ETF on NSE")
        if h.bucket == "options" or (h.bucket == "etf" and known.kind != "etf"):
            raise Refused(f"{h.symbol} does not belong in {bucket.label}")
        if h.side == "sell" and h.bucket != "intraday":
            raise Refused("shares can be sold short only intraday")
    else:
        if not bucket.derivatives:
            raise Refused(f"futures and options belong in Intraday or Options, not {bucket.label}")
        if h.expiry is None or (h.kind != "future" and h.strike is None):
            raise Refused("a contract needs its expiry, and an option its strike")
        if h.expiry < h.day:
            raise Refused("this contract had expired by then")
        with session() as s:
            if s.exec(select(FnoDay.symbol).where(FnoDay.symbol == h.symbol).limit(1)).first() is None:
                raise NotFound(f"{h.symbol!r} is not in futures and options")
        if h.margin is None and (h.kind == "future" or h.side == "sell"):
            raise Refused("enter the margin the broker holds: a future or a sold option takes more than its price")


def _check_levels(h: Holding, stop: float | None, target: float | None) -> None:
    """A stop may trail past the entry, never sit beyond the target."""
    if stop is not None and target is not None and (stop >= target if h.side == "buy" else stop <= target):
        raise Refused("the stop and the target are the wrong way round")


def add(h: Holding) -> None:
    _check(h)
    _check_levels(h, h.stop, h.target)
    if h.stop is not None and (h.stop >= h.price if h.side == "buy" else h.stop <= h.price):
        raise Refused("the stop must be on the losing side of the price")
    with session() as s:
        s.add(h)
        s.commit()


def _open(id: int) -> Holding:
    with session() as s:
        h = s.get(Holding, id)
    if h is None or h.exit_price is not None:
        raise NotFound("no such open position")
    return h


def move_levels(id: int, stop: float | None, target: float | None) -> None:
    h = _open(id)
    _check_levels(h, stop, target)
    f = _marks([h])[id].factor  # typed against today's share, kept against the one bought
    h.stop, h.target = stop and stop / f, target and target / f
    with session() as s:
        s.add(h)
        s.commit()


def close(id: int, price: float, day: date, charges: float, qty: float | None) -> None:
    """All of a position, or `qty` of it: the part sold becomes a closed position of its own."""
    h = _open(id)
    if not h.day <= day <= today():
        raise Refused("it cannot be closed before it was opened, or in the future")
    f = _marks([h])[id].factor
    held = h.qty / f
    sold = held if qty is None else qty
    if sold > held * 1.0001:
        raise Refused(f"only {held:g} are held")
    part = sold / held
    done = Holding(**h.model_dump(exclude={"id"}))
    done.qty, done.price, done.stop, done.target = sold, h.price * f, h.stop and h.stop * f, h.target and h.target * f
    done.margin = h.margin and h.margin * part
    done.exit_price, done.exit_day, done.charges = price, day, charges
    with session() as s:
        s.add(done)
        if part > 0.9999:
            s.delete(h)
        else:
            h.qty, h.margin = h.qty * (1 - part), h.margin and h.margin * (1 - part)
            s.add(h)
        s.commit()


def remove(id: int) -> None:
    with session() as s:
        h = s.get(Holding, id)
        if h is None:
            raise NotFound("no such position")
        s.delete(h)
        s.commit()


# -- what it is worth -----------------------------------------------------------------------------------


@dataclass
class Mark:
    last: float | None = None  # None: not priced since it was bought
    low: float | None = None
    high: float | None = None
    factor: float = 1.0  # splits and bonuses since: the price per share times this, the count divided by it


def _marks(held: list[Holding]) -> dict[int, Mark]:
    out = {h.id: Mark() for h in held if h.id is not None}
    data_day = last_trading_day()
    if data_day is None:
        return out
    shares = [h for h in held if h.kind == "share"]
    if shares:
        bars = prices.load(min(h.day for h in shares), {h.symbol for h in shares})
        with session() as s:
            for h in shares:
                since = [b for b in bars.get(h.symbol, []) if b.day >= h.day]
                if not since or h.id is None:
                    continue
                as_dealt = s.get(EquityDay, (h.symbol, since[0].day))
                last = since[-1]
                factor = since[0].close / as_dealt.close if as_dealt and as_dealt.close else 1.0
                whole = round(h.qty / factor)
                if whole and abs(h.qty / factor / whole - 1) < 0.005:  # NSE rounds its restated close; shares are whole
                    factor = h.qty / whole
                out[h.id] = Mark(last.close, last.low, last.high, factor)
    for h in held:
        if h.kind == "share" or h.id is None or h.day > data_day:
            continue
        c = views.contract(h.symbol, h.kind, h.expiry, h.strike)
        if c is not None:
            out[h.id] = Mark(c, c, c)
    return out


def _view(h: Holding, m: Mark) -> dict[str, Any]:
    qty, price = h.qty / m.factor, h.price * m.factor
    stop, target = h.stop and h.stop * m.factor, h.target and h.target * m.factor
    sign = 1 if h.side == "buy" else -1
    used = h.margin if h.margin is not None else qty * price
    last = h.exit_price if h.exit_price is not None else m.last
    pnl = sign * (last - price) * qty - h.charges if last is not None else None
    # What it still loses from here if the stop holds; without one a bought option can lose all of its price.
    worst = stop if stop is not None else 0.0 if h.kind in ("call", "put") and h.side == "buy" else None
    risk = max(0.0, sign * (price - worst) * qty) if worst is not None else None
    return h.model_dump() | {
        "qty": round(qty, 2), "price": round(price, 2), "stop": stop and round(stop, 2), "target": target and round(target, 2),
        "used": used, "last": last, "pnl": pnl, "pnl_pct": 100 * pnl / used if pnl is not None and used else None,
        "value": used + (pnl or 0), "risk": risk,
    }


# -- the page -------------------------------------------------------------------------------------------


def _name(p: dict[str, Any]) -> str:
    if p["kind"] == "share":
        return p["symbol"]
    strike = "" if p["kind"] == "future" else f" {p['strike']:g}"
    return f"{p['symbol']} {p['expiry']:%d %b}{strike} {p['kind']}"


def _todo(rows: list[dict[str, Any]], marks: dict[int, Mark], buckets: list[dict[str, Any]], total: float, day_loss: float) -> list[dict[str, str]]:
    out: list[tuple[int, dict[str, str]]] = []

    def say(when: str, tone: str, text: str) -> None:
        out.append(({"loss": 0, "warn": 1, "info": 2}[tone], {"when": when, "tone": tone, "text": text}))

    now = today()
    if day_loss <= -total * DAY_LOSS / 100:
        say("today", "loss", f"Intraday and options lost ₹{-day_loss:,.0f} today, past the {DAY_LOSS:g}% limit. No more trades today.")
    for p in rows:
        name, bucket, m, buy = _name(p), BUCKETS[p["bucket"]], marks[p["id"]], p["side"] == "buy"
        if p["expiry"] and p["expiry"] < now:
            say("today", "loss", f"{name} has expired. Close it here at what it settled for.")
            continue
        if p["bucket"] == "intraday" and p["day"] < now:
            say("today", "loss", f"{name} was an intraday trade and is still open. Close it, or enter what it was closed at.")
        elif p["expiry"] and (p["expiry"] - now).days <= EXPIRY_NEAR:
            say("today", "warn", f"{name} expires on {p['expiry']:%d %b}. Close it or roll it over.")
        if p["stop"] and m.low is not None and m.high is not None and (m.low <= p["stop"] if buy else m.high >= p["stop"]):
            say("today", "loss", f"{name} reached its stop of {p['stop']:,.2f}. Sell it, or enter the sale if your broker did." if buy
                else f"{name} reached its stop of {p['stop']:,.2f}. Buy it back, or enter it if your broker did.")
        elif p["target"] and m.low is not None and m.high is not None and (m.high >= p["target"] if buy else m.low <= p["target"]):
            say("today", "info", f"{name} reached its target of {p['target']:,.2f}. Book it, or move the stop up behind it.")
        if bucket.risk is not None:
            limit = total * bucket.risk / 100
            if p["risk"] is None:
                say("today", "warn", f"{name} has no stop. Decide now what it may lose.")
            elif p["risk"] > limit * 1.05:
                say("today", "warn", f"{name} can lose ₹{p['risk']:,.0f}; one {bucket.label.lower()} trade should risk at most ₹{limit:,.0f}. Make it smaller.")
    for b in buckets:
        off = b["actual"] - b["target"]
        if off > DRIFT:
            say("month", "warn", f"{b['label']}: {b['actual']:.0f}% of your money against {b['target']:g}%. Add nothing here until it is back.")
        elif off < -DRIFT and b["name"] in ("etf", "long_term"):
            say("month", "info", f"{b['label']}: {b['actual']:.0f}% of your money against {b['target']:g}%. ₹{b['room']:,.0f} to go: buy in parts over a few months, not at once.")
    stocks: dict[str, float] = defaultdict(float)
    industries: dict[str, float] = defaultdict(float)
    for p in rows:
        if p["kind"] == "share" and p["security_kind"] != "etf":
            stocks[p["symbol"]] += p["value"]
            if p["industry"]:
                industries[p["industry"]] += p["value"]
    for held, limit in ((stocks, ONE_STOCK), (industries, ONE_INDUSTRY)):
        for name, value in held.items():
            if 100 * value / total > limit:
                say("week", "warn", f"{name} alone is {100 * value / total:.0f}% of your money. Keep it under {limit:g}%.")
    return [x for _, x in sorted(out, key=lambda x: x[0])]


def overview() -> dict[str, Any]:
    p = plan()
    with session() as s:
        every = list(s.exec(select(Holding).order_by(col(Holding.day).desc(), col(Holding.id).desc())).all())
        about = {x.symbol: x for x in s.exec(select(Security).where(col(Security.symbol).in_({h.symbol for h in every}))).all()}
        moves = dict(s.exec(select(Metric.symbol, Metric.change_1d).where(col(Metric.symbol).in_({h.symbol for h in every}))).all())
    held = [h for h in every if h.exit_price is None]
    marks = _marks(held)
    rows = [
        _view(h, marks[h.id]) | {  # type: ignore[index]
            "security_kind": about[h.symbol].kind if h.kind == "share" and h.symbol in about else "",
            "industry": about[h.symbol].industry if h.symbol in about else "",
            "change_1d": moves.get(h.symbol) if h.kind == "share" else None,
        } for h in held
    ]
    closed = [_view(h, Mark()) for h in every if h.exit_price is not None]
    realised = sum(c["pnl"] for c in closed)
    unrealised = sum(r["pnl"] or 0 for r in rows)
    invested = sum(r["used"] for r in rows)
    total = p["capital"] + realised + unrealised
    cash = p["capital"] + realised - invested
    buckets = []
    for name, b in BUCKETS.items():
        mine = [r for r in rows if r["bucket"] == name]
        value, want = sum(r["value"] for r in mine), p["shares"][name]
        buckets.append({
            "name": name, "label": b.label, "review": b.review, "derivatives": b.derivatives, "target": want, "budget": total * want / 100, "value": value,
            "actual": 100 * value / total if total > 0 else 0.0,
            # Never more than the cash there is, whatever the plan allows.
            "room": max(0.0, min(total * want / 100 - value, cash)),
            "pnl": sum(r["pnl"] or 0 for r in mine) + sum(c["pnl"] for c in closed if c["bucket"] == name),
            "positions": len(mine), "trade_risk": total * b.risk / 100 if b.risk is not None and total > 0 else None,
        })
    day = last_trading_day()
    day_loss = sum(c["pnl"] for c in closed if c["exit_day"] == today() and BUCKETS[c["bucket"]].derivatives)
    return {
        "day": day, "capital": p["capital"], "total": total, "cash": cash, "cash_target": 100 - sum(p["shares"].values()), "invested": invested,
        "realised": realised, "unrealised": unrealised, "unpriced": sum(r["last"] is None for r in rows),
        "buckets": buckets, "positions": rows, "closed": closed[:50],
        "todo": _todo(rows, marks, buckets, total, day_loss) if total > 0 else [],
    }
