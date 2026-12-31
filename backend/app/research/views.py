"""What the dashboard's research pages read. Read-only."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

from sqlalchemy import case
from sqlmodel import col, func, or_, select

from app.core.db import session
from app.core.models import (
    BoardMeeting,
    CashFlow,
    CorporateAction,
    Deal,
    Fetch,
    FnoDay,
    IndexDay,
    Metric,
    ParticipantDay,
)
from app.errors import NotFound
from app.nse import datasets
from app.nse.sync import last_trading_day, read_raw, today
from app.research import prices
from app.research.compute import HISTORY_DAYS
from app.research.screens import SCREENS

HEADLINE = ["Nifty 50", "Nifty Bank", "Nifty Midcap 150", "Nifty Smallcap 250", "Nifty 500", "India VIX"]
SECTORS = [
    "Nifty Auto", "Nifty Bank", "Nifty Financial Services", "Nifty FMCG", "Nifty IT", "Nifty Media", "Nifty Metal", "Nifty Pharma",
    "Nifty PSU Bank", "Nifty Private Bank", "Nifty Realty", "Nifty Healthcare Index", "Nifty Consumer Durables", "Nifty Oil & Gas", "Nifty Energy",
]
SORTABLE = {
    "symbol", "close", "change_1d", "ret_1w", "ret_1m", "ret_3m", "ret_6m", "ret_1y", "rsi", "atr_pct", "vol_1y", "max_dd", "beta", "from_high", "rs",
    "volume_ratio", "deliv_pct", "turnover_cr", "pe", "mcap_cr", *(s.name for s in SCREENS),
}


def _index_history(names: list[str], since: date) -> dict[str, list[IndexDay]]:
    out: dict[str, list[IndexDay]] = {n: [] for n in names}
    with session() as s:
        for r in s.exec(select(IndexDay).where(col(IndexDay.name).in_(names), IndexDay.day >= since).order_by(col(IndexDay.day))):
            out[r.name].append(r)
    return {k: v for k, v in out.items() if v}


def _back(rows: list[IndexDay], n: int) -> float | None:
    return round(100 * (rows[-1].close / rows[-n - 1].close - 1), 2) if len(rows) > n else None


def _index(name: str, rows: list[IndexDay]) -> dict[str, Any]:
    last = rows[-1]
    return {
        "name": name, "close": last.close, "change_pct": last.change_pct, "pe": last.pe, "pb": last.pb,
        "ret_1w": _back(rows, 5), "ret_1m": _back(rows, 21), "ret_3m": _back(rows, 63), "ret_1y": _back(rows, 247),
        "history": [{"day": r.day, "close": r.close} for r in rows[-126:]],
    }


def _long_shares(rows: Sequence[ParticipantDay]) -> list[dict[str, Any]]:
    """Each group's longs as a percentage of its open index futures, one entry per day."""
    out: dict[date, dict[str, Any]] = {}
    for r in rows:
        held = r.fut_index_long + r.fut_index_short
        out.setdefault(r.day, {"day": r.day})[r.who] = round(100 * r.fut_index_long / held, 1) if held else None
    return list(out.values())


def market() -> dict[str, Any]:
    day = last_trading_day()
    if day is None:
        return {"day": None}
    history = _index_history([*HEADLINE, *SECTORS], day - timedelta(days=HISTORY_DAYS))
    stock = Metric.kind == "stock"
    with session() as s:
        def count(*where: Any) -> int:
            return s.exec(select(func.count()).select_from(Metric).where(stock, *where)).one()

        def movers(order: Any) -> list[dict[str, Any]]:
            q = select(Metric).where(stock, col(Metric.turnover_cr) >= 10, col(Metric.change_1d).is_not(None)).order_by(order).limit(8)
            return [{k: getattr(m, k) for k in ("symbol", "name", "close", "change_1d", "volume_ratio")} for m in s.exec(q)]

        with_200 = count(col(Metric.sma200).is_not(None))
        flows = s.exec(select(CashFlow).order_by(col(CashFlow.day).desc()).limit(20)).all()
        held = s.exec(select(ParticipantDay).order_by(col(ParticipantDay.day).desc()).limit(4)).all()
        held_history = s.exec(select(ParticipantDay).where(ParticipantDay.day >= day - timedelta(days=HISTORY_DAYS)).order_by(col(ParticipantDay.day))).all()
        deal_day = s.exec(select(func.max(Deal.day))).one()
        deals = s.exec(select(Deal).where(Deal.day == deal_day).order_by((col(Deal.qty) * col(Deal.price)).desc()).limit(12)).all() if deal_day else []
        return {
            "day": day,
            "indices": [_index(n, history[n]) for n in HEADLINE if n in history],
            "sectors": sorted((_index(n, history[n]) | {"history": []} for n in SECTORS if n in history), key=lambda x: -(x["ret_1m"] or 0)),
            "breadth": {
                "advances": count(col(Metric.change_1d) > 0), "declines": count(col(Metric.change_1d) < 0),
                "above_200d_pct": round(100 * count(col(Metric.close) > col(Metric.sma200)) / with_200, 1) if with_200 else None,
                "at_high": count(col(Metric.from_high) >= -1), "stocks": count(),
            },
            "gainers": movers(col(Metric.change_1d).desc()), "losers": movers(col(Metric.change_1d)),
            "cash_flows": [f.model_dump() for f in flows], "participants": [p.model_dump() for p in held],
            "participant_history": _long_shares(held_history),
            "deals": [d.model_dump() for d in deals],
        }


def tape() -> list[dict[str, Any]]:
    day = last_trading_day()
    if day is None:
        return []
    names = [*HEADLINE, "Nifty IT", "Nifty Auto", "Nifty Pharma", "Nifty FMCG", "Nifty Metal"]
    with session() as s:
        rows = {r.name: r for r in s.exec(select(IndexDay).where(IndexDay.day == day, col(IndexDay.name).in_(names)))}
    return [{"name": n, "close": rows[n].close, "change_pct": rows[n].change_pct} for n in names if n in rows]


def screens() -> list[dict[str, Any]]:
    return [{"name": s.name, "label": s.label, "holding": s.holding, "gates": [g for g, _ in s.gates], "factors": [f for f, _ in s.factors]} for s in SCREENS]


def stocks(screen: str = "", q: str = "", industry: str = "", sort: str = "", desc: bool = True, page: int = 1, size: int = 50) -> dict[str, Any]:
    where: list[Any] = [col(Metric.kind).in_(("stock", "sme"))]
    if screen in {s.name for s in SCREENS}:
        where.append(col(getattr(Metric, screen)).is_not(None))
    if q := q.strip():
        where.append(or_(col(Metric.symbol).contains(q.upper(), autoescape=True), col(Metric.name).contains(q, autoescape=True)))
    if industry:
        where.append(Metric.industry == industry)
    sort = sort if sort in SORTABLE else screen if screen in SORTABLE else "mcap_cr"
    order = col(getattr(Metric, sort))
    with session() as s:
        total = s.exec(select(func.count()).select_from(Metric).where(*where)).one()
        pages = max(1, -(-total // size))
        page = min(max(page, 1), pages)
        # A symbol typed in full comes first, then the column; a stock without the number always comes last.
        ranked = select(Metric).where(*where).order_by(
            case((Metric.symbol == q.upper(), 0), else_=1), order.is_(None), order.desc() if desc else order.asc(), col(Metric.symbol),
        )
        rows = s.exec(ranked.offset((page - 1) * size).limit(size)).all()
        industries = s.exec(select(Metric.industry).where(Metric.industry != "").distinct().order_by(Metric.industry)).all()
    return {"rows": [m.model_dump() for m in rows], "total": total, "page": page, "pages": pages, "size": size, "industries": industries}


def security(symbol: str) -> dict[str, Any]:
    symbol = symbol.upper()
    day = last_trading_day()
    bars = prices.load(day - timedelta(days=HISTORY_DAYS), [symbol]).get(symbol) if day else None
    if not bars:
        raise NotFound(f"no prices for {symbol!r}")
    with session() as s:
        metric = s.get(Metric, symbol)
        actions = s.exec(select(CorporateAction).where(CorporateAction.symbol == symbol).order_by(col(CorporateAction.ex_date).desc()).limit(20)).all()
        meetings = s.exec(select(BoardMeeting).where(BoardMeeting.symbol == symbol, BoardMeeting.day >= today()).order_by(col(BoardMeeting.day))).all()
        deals = s.exec(select(Deal).where(Deal.symbol == symbol).order_by(col(Deal.day).desc()).limit(20)).all()
        derivative = s.exec(select(FnoDay).where(FnoDay.symbol == symbol).order_by(col(FnoDay.day).desc()).limit(1)).first()
    return {
        "symbol": symbol, "metric": metric.model_dump() if metric else None,
        "bars": [{"day": b.day, "open": round(b.open, 2), "high": round(b.high, 2), "low": round(b.low, 2), "close": round(b.close, 2), "volume": round(b.volume)} for b in bars],
        "actions": [a.model_dump() for a in actions], "meetings": [m.model_dump() for m in meetings],
        "deals": [d.model_dump() for d in deals], "fno": derivative.model_dump() if derivative else None,
    }


def etfs() -> list[dict[str, Any]]:
    """Every ETF, those following one thing together and the most traded of each marked: a second ETF on
    the same index adds cost, not variety."""
    with session() as s:
        rows = s.exec(select(Metric).where(Metric.kind == "etf").order_by(col(Metric.turnover_cr).desc())).all()
    seen: set[tuple[str, str]] = set()
    out = []
    for m in rows:
        key = (m.asset_class, m.underlying.casefold())
        out.append(m.model_dump() | {"most_traded": key not in seen})
        seen.add(key)
    return out


def buildup(price: float | None, oi: float | None) -> str:
    """What price and open interest moving together say the day's new positions were."""
    if not price or not oi:
        return ""
    return {(True, True): "long buildup", (False, True): "short buildup", (True, False): "short covering", (False, False): "long unwinding"}[price > 0, oi > 0]


def fno() -> dict[str, Any]:
    with session() as s:
        day = s.exec(select(func.max(FnoDay.day))).one()
        if day is None:
            return {"day": None, "rows": []}
        rows = s.exec(select(FnoDay).where(FnoDay.day == day)).all()
        past: dict[str, list[float]] = {}
        for symbol, iv in s.exec(select(FnoDay.symbol, FnoDay.atm_iv).where(FnoDay.day >= day - timedelta(days=365), col(FnoDay.atm_iv).is_not(None))):
            past.setdefault(symbol, []).append(iv)  # type: ignore[arg-type]
    out = []
    for r in rows:
        ivs = past.get(r.symbol, [])
        rank = round(100 * sum(v < r.atm_iv for v in ivs) / len(ivs)) if r.atm_iv is not None and len(ivs) >= 60 else None
        out.append(r.model_dump() | {"iv_percentile": rank, "buildup": buildup(r.fut_change_pct, r.fut_oi_change_pct)})
    return {"day": day, "rows": sorted(out, key=lambda r: -r["fut_oi"] * r["spot"])}


@lru_cache(maxsize=2)  # a day's file is 38,000 contracts: read once, not per click
def _contracts(day: date) -> dict[str, tuple[float, int, list[datasets.Contract]]]:
    return datasets.contracts(read_raw("fno", day, "zip"), day)


def contract(symbol: str, kind: str, expiry: date | None, strike: float | None) -> float | None:
    """One contract's last close; None once it has expired or was never listed."""
    with session() as s:
        day = s.exec(select(func.max(FnoDay.day))).one()
    book = _contracts(day).get(symbol) if day else None
    return next((c.close for c in book[2] if c.kind == kind and c.expiry == expiry and (kind == "future" or c.strike == strike)), None) if book else None


def option_chain(symbol: str, expiry: date | None) -> dict[str, Any]:
    with session() as s:
        day = s.exec(select(func.max(FnoDay.day))).one()
    book = _contracts(day).get(symbol.upper()) if day else None
    if book is None:
        raise NotFound(f"{symbol!r} is not in futures and options")
    spot, lot, rows = book
    options = [c for c in rows if c.kind != "future"]
    expiries = sorted({c.expiry for c in options if c.expiry > day})
    if not expiries:
        raise NotFound(f"{symbol!r} has no listed options")
    chosen = expiry if expiry in expiries else expiries[0]
    mine = [c for c in options if c.expiry == chosen]
    strikes: dict[float, dict[str, Any]] = {}
    for c in mine:
        strikes.setdefault(c.strike, {"strike": c.strike})[c.kind] = {"close": c.close, "oi": c.oi, "oi_change": c.oi_change, "volume": c.volume}
    calls, puts = (sum(c.oi for c in mine if c.kind == k) for k in ("call", "put"))
    return {
        "symbol": symbol.upper(), "day": day, "spot": spot, "lot": lot, "expiry": chosen, "expiries": expiries,
        "pcr": round(puts / calls, 2) if calls else None, "max_pain": datasets.max_pain(mine), "atm_iv": datasets.atm_iv(mine, spot, day),
        "futures": [{"expiry": c.expiry, "close": c.close, "oi": c.oi, "oi_change": c.oi_change} for c in sorted(rows, key=lambda c: c.expiry) if c.kind == "future"],
        "strikes": [strikes[k] for k in sorted(strikes)],
    }


def coverage() -> list[dict[str, Any]]:
    """Each dataset: how many days are stored, from when to when, and what the last attempt said."""
    ok = Fetch.status == "ok"
    with session() as s:
        have = {
            name: (n, rows, first, last)
            for name, n, rows, first, last in s.exec(
                select(Fetch.dataset, func.count(), func.sum(Fetch.rows), func.min(Fetch.day), func.max(Fetch.day)).where(ok).group_by(Fetch.dataset)
            )
        }
        out = []
        for ds in datasets.ALL:
            n, rows, first, last = have.get(ds.name, (0, 0, None, None))
            tried = s.exec(select(Fetch).where(Fetch.dataset == ds.name).order_by(col(Fetch.at).desc()).limit(1)).first()
            out.append({
                "name": ds.name, "label": ds.label, "history": ds in datasets.DAILY, "days": n, "rows": rows, "first": first, "last": last,
                "status": tried.status if tried else "", "at": tried.at if tried else None, "error": tried.error if tried else "",
            })
    return out
