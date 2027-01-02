"""The owner's FYERS account as the dashboard shows it: the login, a copy of what FYERS says, and the
finished trades worked out from its fills. Read only: nothing in this module can deal.

FYERS ends every login at 06:30, so there is one login a day. What it knows about today is asked for
while a page is open; the past comes from its reports, which the worker reads each evening.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from datetime import time as clock
from functools import partial
from typing import Any
from urllib.parse import parse_qs, urlsplit

from sqlalchemy.dialects.sqlite import insert
from sqlmodel import col, delete, func, or_, select

from app import holdings, settings
from app.brokers import demo, fyers
from app.brokers.fyers import IST, Fyers, NotConnected, Paused, RateLimited, contract, day_of
from app.brokers.trips import Fill, Trip, match
from app.core.db import kv_get, kv_set, session
from app.core.models import BrokerCharge, BrokerOrder, BrokerTrade, EquityDay, FnoDay, Security
from app.errors import BrokerError, Refused
from app.market import calendar
from app.nse.sync import today
from app.research import prices

LOGIN_SECONDS = 600
ENDS = clock(6, 30)
OPENS, CLOSES = clock(9, 0), clock(15, 40)
FRESH_OPEN, FRESH_CLOSED = 10, 300  # seconds before FYERS is asked again, with the market open and closed
PAUSE_AFTER_LIMIT = 300
URGENT_PAUSE = 60  # the trader's: FYERS counts by the minute, and a position must not go unwatched for five
YEARS_BACK = 2  # financial years before this one, read once
OVERLAP_DAYS = 7  # read again each time: a report can come late or be corrected
SWING_DAYS, SHORT_TERM_DAYS = 30, 365

STRATEGIES = {k: b.label for k, b in holdings.BUCKETS.items()} | {"futures": "Futures"}
_refreshing = threading.Lock()


# -- the login ------------------------------------------------------------------------------------------


def _ends(at: float) -> float:
    """When a login made at `at` stops working."""
    made = datetime.fromtimestamp(at, IST)
    end = datetime.combine(made.date(), ENDS, IST)
    return (end if made < end else end + timedelta(days=1)).timestamp()


def _login() -> dict[str, Any] | None:
    token = kv_get("broker:token")
    return token if token and time.time() < _ends(token["at"]) else None


def connected() -> bool:
    return _login() is not None


def client[T: Fyers](kind: type[T] = Fyers, pause: float = fyers.PAUSE_SECONDS, urgent: bool = False) -> T:  # type: ignore[assignment]
    login = _login()
    if login is None:
        raise NotConnected("log in to FYERS first: a login lasts until 6:30 in the morning")
    if time.time() < (kv_get("broker:pause") or 0) - (PAUSE_AFTER_LIMIT - URGENT_PAUSE if urgent else 0):
        raise Paused("FYERS asked for fewer requests: waiting a few minutes")
    return kind(login["app_id"], login["token"], pause=pause)


def heard(exc: BrokerError) -> None:
    """What a refusal means for the next request."""
    if isinstance(exc, NotConnected):
        kv_set("broker:token", None)
    elif isinstance(exc, RateLimited) and not isinstance(exc, Paused):  # a pause that lengthened itself would never end
        kv_set("broker:pause", max(kv_get("broker:pause") or 0, time.time() + PAUSE_AFTER_LIMIT))


def login_url() -> str:
    s = settings.load()
    if not s.fyers_app_id or not s.fyers_secret:
        raise Refused("save the App ID and the App Secret first")
    state = secrets.token_urlsafe(24)
    kv_set("broker:login", {"state": state, "at": time.time()})
    return fyers.login_url(s.fyers_app_id, s.fyers_redirect, state)


def connect(address: str) -> None:
    """Finish a login with the address FYERS sent the browser to. Its `state` must be the one this
    dashboard made for it, once: nobody can slip another account's login in."""
    query = parse_qs(urlsplit(address.strip()).query)
    code, state = (query.get(k, [""])[0] for k in ("auth_code", "state"))
    if not code or not state:
        raise Refused("this is not the address FYERS ended the login on: copy all of it, from https to the end")
    started = kv_get("broker:login") or {}
    if not secrets.compare_digest(state.encode(), str(started.get("state", "")).encode()) or time.time() - started["at"] > LOGIN_SECONDS:
        raise Refused("this login was not started here, or took over ten minutes: start again")
    kv_set("broker:login", None)
    s = settings.load()
    with Fyers(s.fyers_app_id) as client:
        token = client.token(s.fyers_secret, code)
    demo.clear()
    kv_set("broker:token", {"app_id": s.fyers_app_id, "token": token, "at": time.time()})
    kv_set("broker:pause", None)


def disconnect() -> None:
    kv_set("broker:token", None)


# -- what FYERS says ------------------------------------------------------------------------------------


def _add(model: Any, rows: list[dict[str, Any]]) -> None:
    """Rows not stored yet. Two processes may bring the same one: the second is ignored."""
    if rows:
        with session() as s:
            for i in range(0, len(rows), 500):
                s.exec(insert(model).values(rows[i:i + 500]).on_conflict_do_nothing())
            s.commit()


def _save_orders(rows: list[dict[str, Any]], past: bool) -> None:
    """Today's order book is the fuller account of an order; the history only settles how it ended."""
    with session() as s:
        for r in rows:
            same = [BrokerOrder.id == r["id"]] + ([BrokerOrder.exchange_id == r["exchange_id"]] if r["exchange_id"] else [])
            have = s.exec(select(BrokerOrder).where(or_(*same))).first()
            if have is None:
                s.add(BrokerOrder(**r))
                continue
            for name in ("status", "filled", "price", "message") if past else r.keys() - {"id"}:
                setattr(have, name, r[name])
            s.add(have)
        s.commit()


def _position(r: dict[str, Any]) -> dict[str, Any]:
    need = partial(fyers.need, r)
    c, net = contract(need("symbol")), need("netQty")
    booked, total = need("realized_profit"), need("pl")
    return {
        "symbol": r["symbol"], "name": c.label, "stock": c.name if c.kind == "share" else None, "kind": c.kind, "exchange": c.exchange, "product": need("productType"),
        "side": "long" if net > 0 else "short" if net < 0 else "closed", "qty": abs(net), "bought": need("buyAvg"), "sold": need("sellAvg"),
        "entry": need("netAvg") if net else None, "last": need("ltp"), "realised": booked, "unrealised": total - booked, "pnl": total,
    }


def _held(r: dict[str, Any]) -> dict[str, Any]:
    need = partial(fyers.need, r)
    c = contract(need("symbol"))
    value, pnl = need("marketVal"), need("pl")
    return {
        "symbol": r["symbol"], "name": c.name, "exchange": c.exchange, "qty": need("remainingQuantity") or r.get("qty_t1", 0), "cost": need("costPrice"),
        "last": need("ltp"), "invested": value - pnl, "value": value, "pnl": pnl,
    }


def _open_now() -> bool:
    now = datetime.now(IST)
    return calendar.has_session(now.date()) and OPENS <= now.time() <= CLOSES


def refresh() -> str:
    """Ask FYERS for today, unless that was just done. Returns what went wrong, or ""."""
    age = time.time() - (kv_get("broker:now") or {}).get("at", 0)
    login = _login()
    if login is None:
        return ""
    asked_since_login = age < time.time() - login["at"]
    if asked_since_login and age < (FRESH_OPEN if _open_now() else FRESH_CLOSED):
        return ""
    if not _refreshing.acquire(blocking=False):
        return ""  # another page is asking
    try:
        with client() as api:
            funds = {r["title"]: r["equityAmount"] for r in fyers.need(api.read("/funds"), "fund_limit")}
            positions = [_position(r) for r in fyers.need(api.read("/positions"), "netPositions") or []]
            held = [_held(r) for r in fyers.need(api.read("/holdings"), "holdings") or []]
            _save_orders([fyers.order(r) for r in fyers.need(api.read("/orders"), "orderBook") or []], past=False)
            _add(BrokerTrade, [fyers.trade(r) for r in fyers.need(api.read("/tradebook"), "tradeBook") or []])
        kv_set("broker:now", {
            "at": time.time(), "positions": positions, "holdings": [h for h in held if h["qty"]],
            "funds": {k: fyers.need(funds, title) for k, title in (("total", "Total Balance"), ("used", "Utilized Amount"), ("available", "Available Balance"))},
        })
        return ""
    except BrokerError as exc:
        heard(exc)
        return str(exc)
    finally:
        _refreshing.release()


def _years(since: date, until: date) -> list[tuple[date, date]]:
    """The span cut where financial years end: FYERS' reports are of one."""
    out = []
    while since <= until:
        end = min(until, date(since.year + (since.month > 3), 3, 31))
        out.append((since, end))
        since = end + timedelta(days=1)
    return out


def _save_charges(rows: list[dict[str, Any]], since: date, until: date) -> None:
    days: dict[date, float] = {}
    for r in rows:
        day = day_of(fyers.moment(fyers.need(r, "trade_date")))
        days[day] = days.get(day, 0) + fyers.need(r, "total")
    with session() as s:
        s.exec(delete(BrokerCharge).where(col(BrokerCharge.day).between(since, until)))
        for day, total in days.items():
            s.merge(BrokerCharge(day=day, total=total))
        s.commit()


def sync_history(progress: Callable[[str], None] = lambda _: None) -> str:
    """Orders, trades and charges since the last time. Each report is on its own: one that fails is
    asked for again next time, and does not hold up the others."""
    if _login() is None:
        return "not connected: log in to FYERS on the Settings page"
    refresh()  # today, in case no page was open
    until, failed, counts = today(), [], []
    first = date(until.year - (until.month < 4) - YEARS_BACK, 4, 1)
    with client() as api:
        for name, path in (("orders", "/order-history"), ("trades", "/trade-history"), ("charges", "/charges-history")):
            done = (kv_get("broker:history") or {}).get(name)
            since, n = max(first, date.fromisoformat(done) - timedelta(days=OVERLAP_DAYS)) if done else first, 0
            try:
                for start, end in _years(since, until):
                    progress(f"{name} of {start:%b %Y} to {end:%b %Y}")
                    rows = list(api.report(path, start, end))
                    if name == "orders":
                        _save_orders([fyers.past_order(r) for r in rows], past=True)
                    elif name == "trades":
                        _add(BrokerTrade, [fyers.trade(r) for r in rows])
                    else:
                        _save_charges(rows, start, end)
                    kv_set("broker:history", (kv_get("broker:history") or {}) | {name: end.isoformat()})
                    n += len(rows)
            except BrokerError as exc:
                heard(exc)
                if isinstance(exc, NotConnected | RateLimited):
                    raise
                failed.append(f"{name}: {exc}")
            counts.append(f"{n:,} {name}")
    if failed:
        raise BrokerError("; ".join(failed))
    return ", ".join(counts)


# -- what the pages read --------------------------------------------------------------------------------


def status() -> dict[str, Any]:
    """Never the secret or the token: only whether there is one, and until when."""
    s, login, now = settings.load(), _login(), kv_get("broker:now") or {}
    return {
        "demo": demo.on(), "configured": bool(s.fyers_app_id and s.fyers_secret), "connected": login is not None, "until": _ends(login["at"]) if login else None,
        "at": now.get("at"), "funds": now.get("funds"), "positions": now.get("positions", []), "holdings": now.get("holdings", []),
        "history": min((kv_get("broker:history") or {}).values(), default=None),
    }


def orders(status: str, page: int, size: int) -> dict[str, Any]:
    with session() as s:
        q, n = select(BrokerOrder), select(func.count()).select_from(BrokerOrder)
        if status:
            q, n = q.where(BrokerOrder.status == status), n.where(BrokerOrder.status == status)
        total = s.exec(n).one()
        pages = max(1, -(-total // size))
        page = min(max(page, 1), pages)
        rows = s.exec(q.order_by(col(BrokerOrder.at).desc()).offset((page - 1) * size).limit(size)).all()
    out = []
    for r in rows:
        c = contract(r.symbol)
        out.append(r.model_dump() | {"name": c.label, "exchange": c.exchange})
    return {"rows": out, "total": total, "page": page, "pages": pages, "size": size}


def _split_factors(shares: dict[str, date]) -> dict[tuple[str, date], float]:
    """What each day's price is multiplied by to be in today's shares, where that is not 1."""
    if not shares:
        return {}
    since = min(shares.values())
    bars = prices.load(since, set(shares))
    with session() as s:
        dealt = {(x, d): c for x, d, c in s.exec(select(EquityDay.symbol, EquityDay.day, EquityDay.close).where(
            col(EquityDay.symbol).in_(shares), EquityDay.day >= since)).all()}
    return {
        (symbol, b.day): f for symbol, rows in bars.items() for b in rows
        if (close := dealt.get((symbol, b.day))) and abs((f := b.close / close) - 1) > 0.005
    }


def _fills() -> tuple[list[Fill], dict[str, int], date | None]:
    with session() as s:
        rows = s.exec(select(BrokerTrade)).all()
        paid = {c.day: c.total for c in s.exec(select(BrokerCharge)).all()}
    turnover: dict[date, float] = {}
    first: dict[str, date] = {}
    for r in rows:
        day = day_of(r.at)
        turnover[day] = turnover.get(day, 0) + r.value
        if r.segment == 10:
            name = contract(r.symbol).name
            first[name] = min(day, first.get(name, day))
    factors = _split_factors(first)
    grouped: dict[tuple[str, str, bool, bool], Fill] = {}
    segments: dict[str, int] = {}
    for r in rows:
        c, day, intraday = contract(r.symbol), day_of(r.at), "INTRA" in r.product.upper()
        share = r.segment == 10
        qty = r.qty
        if share and (f := factors.get((c.name, day))):
            whole = round(qty / f)
            qty = whole if whole and abs(qty / f / whole - 1) < 0.005 else qty / f
        # A share is the same share on NSE and BSE; a contract is its own exchange's.
        key = c.name if share else r.symbol
        segments[key] = r.segment
        # One order's fills are one: its trade is counted once, however many pieces it came in.
        fill = grouped.setdefault((r.order_id, r.symbol, r.side == "buy", intraday), Fill(
            key, r.symbol, r.at, day, r.side == "buy", 0, 0, intraday, intraday or not share, 0, r.tag))
        fill.qty += qty
        fill.value += r.value
        fill.at = min(fill.at, r.at)
        # FYERS charges by the day: each fill carries its share of that day's by what it traded.
        fill.charges += paid.get(day, 0) * r.value / turnover[day] if turnover[day] else 0
    return list(grouped.values()), segments, max(paid, default=None)


def _settle(lots: list[Fill]) -> tuple[list[Trip], int]:
    """Contracts held to their expiry have no closing trade: they ended at what they were worth at that
    day's close of what they are on. Returns them, and how many cannot be priced."""
    out, unknown = [], 0
    for lot in lots:
        c = contract(lot.symbol)
        if c.month is None:
            continue
        month_end = (c.month + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        with session() as s:
            expiry = c.expiry or (s.exec(select(func.max(FnoDay.expiry)).where(
                FnoDay.symbol == c.name, col(FnoDay.expiry).between(c.month, month_end))).one() if today() > month_end else None)
            row = s.get(FnoDay, (c.name, expiry)) if expiry and c.exchange == "NSE" else None
        if (expiry or month_end) >= today():
            continue
        if row is None or expiry is None:
            unknown += 1
            continue
        worth = row.spot if c.strike is None else max(0.0, row.spot - c.strike if c.kind == "call" else c.strike - row.spot)
        closed = datetime.combine(expiry, clock(15, 30), IST).timestamp()
        out.append(Trip(lot.key, lot.symbol, lot.buy, lot.qty, lot.value, worth * lot.qty, lot.at, closed, lot.charges, False, lot.tag, expired=True))
    return out, unknown


def _strategy(t: Trip, kind: str, etf: bool) -> str:
    """The owner's own tag, else the bucket the trade belongs to by what it was and how long it was held."""
    if t.tag:
        return t.tag
    if kind in ("call", "put"):
        return "options"
    days = (day_of(t.closed) - day_of(t.opened)).days
    if t.intraday or days == 0:
        return "intraday"
    if kind == "future":
        return "futures"
    if etf:
        return "etf"
    return "swing" if days <= SWING_DAYS else "short_term" if days <= SHORT_TERM_DAYS else "long_term"


def trades() -> dict[str, Any]:
    """Every finished trade: FYERS' and those entered by hand, each marked with where it came from."""
    fills, segments, charged_to = _fills()
    trips, open_lots, unmatched = match(fills)
    settled, unknown = _settle(open_lots)
    with session() as s:
        etfs = set(s.exec(select(Security.symbol).where(Security.kind == "etf")).all())
    out = []
    for i, t in enumerate(trips + settled):
        c = contract(t.symbol)
        strategy, closed = _strategy(t, c.kind, c.name in etfs), datetime.fromtimestamp(t.closed, IST)
        # A sold option or a future ties up a margin FYERS does not report with the trade: no return on it.
        on = t.entry_value if c.kind == "share" or (c.strike is not None and t.long) else 0
        out.append({
            "id": f"f{i}", "source": "fyers", "strategy": strategy, "strategy_label": STRATEGIES.get(strategy, strategy), "symbol": c.name, "name": c.label,
            "market": f"{c.exchange} {fyers.SEGMENTS.get(segments[t.key], 'other')}", "side": "long" if t.long else "short",
            "qty": round(t.qty, 2), "entry": t.entry_value / t.qty, "exit": t.exit_value / t.qty, "opened": day_of(t.opened).isoformat(),
            "day": closed.date().isoformat(), "at": t.closed, "hour": None if t.expired else closed.hour, "held": t.closed - t.opened,
            "pnl": t.pnl, "ret": 100 * t.pnl / on if on else None, "charges": t.charges, "expired": t.expired,
        })
    for h in holdings.closed():
        out.append({
            "id": f"h{h['id']}", "source": "hand", "strategy": h["bucket"], "strategy_label": STRATEGIES[h["bucket"]], "symbol": h["symbol"], "name": holdings.contract_name(h),
            "market": "NSE shares" if h["kind"] == "share" else "NSE F&O", "side": "long" if h["side"] == "buy" else "short",
            "qty": h["qty"], "entry": h["price"], "exit": h["exit_price"], "opened": h["day"].isoformat(), "day": h["exit_day"].isoformat(),
            "at": datetime.combine(h["exit_day"], clock(), IST).timestamp(), "hour": None, "held": None,
            "pnl": h["pnl"], "ret": h["pnl_pct"], "charges": h["charges"], "expired": False,
        })
    return {
        "trades": sorted(out, key=lambda t: t["at"], reverse=True), "unmatched": unmatched, "unsettled": unknown,
        "charged_to": charged_to, "today": today(),
    }
