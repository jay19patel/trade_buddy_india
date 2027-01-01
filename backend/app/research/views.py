"""What the dashboard's research pages read. Read-only."""

from __future__ import annotations

import statistics
from collections.abc import Collection, Iterable, Sequence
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
    EquityDay,
    EtfNav,
    Fetch,
    FnoDay,
    IndexDay,
    IndexMember,
    Metric,
    ParticipantDay,
    PreOpen,
    ShortSale,
)
from app.errors import NotFound
from app.nse import datasets
from app.nse.sync import last_trading_day, read_raw, today
from app.research import insights, prices
from app.research.compute import BENCHMARK, HISTORY_DAYS, beta
from app.research.screens import SCREENS, percentiles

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


def _insight(key: str, title: str, lean: str, reading: str, record: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"key": key, "title": title, "lean": lean, "reading": reading, "record": record}


def _insights(breadth: dict[str, Any], sectors: list[dict[str, Any]], flows: Sequence[CashFlow], held: Sequence[ParticipantDay], nifty: list[IndexDay]) -> list[dict[str, Any]]:
    out = []
    if moved := breadth["advances"] + breadth["declines"]:
        up = 100 * breadth["advances"] / moved
        out.append(_insight("breadth", "Stocks today", insights.lean(up, 40, 60), f"{up:.0f}% of the stocks that moved went up."))
    if (above := breadth["above_200d_pct"]) is not None:
        out.append(_insight("trend", "Long trend", insights.lean(above, 40, 60), f"{above:.0f}% of stocks are above their 200-day average."))
    if months := [x["ret_1m"] for x in sectors if x["ret_1m"] is not None]:
        rose = sum(v > 0 for v in months)
        out.append(_insight("sectors", "Sectors", insights.lean(100 * rose / len(months), 33, 67), f"{rose} of {len(months)} sectors are up over a month."))
    latest = {f.who: f.net_cr for f in flows if f.day == flows[0].day}
    if len(latest) == 2:
        fii, dii = latest["FII"], latest["DII"]
        lean = insights.BULL if min(fii, dii) > 0 else insights.BEAR if max(fii, dii) < 0 else insights.MIXED
        says = " and ".join(f"{who} {'bought' if net > 0 else 'sold'} ₹{abs(net):,.1f} cr net" for who, net in (("FIIs", fii), ("DIIs", dii)))
        out.append(_insight("cash", "FII and DII cash", lean, f"{says} on {flows[0].day:%d %b}."))

    closes = {r.day: r.close for r in nifty}
    fiis = [p for p in held if p.who == "FII" and p.day in closes and p.fut_index_long + p.fut_index_short]
    after = [closes[p.day] for p in fiis]
    if len(fiis) > insights.MIN_HISTORY:
        shares = [100 * p.fut_index_long / (p.fut_index_long + p.fut_index_short) for p in fiis]
        ranks = [insights.rank(shares[: i + 1]) for i in range(len(shares))]
        leans = [None if r is None else insights.lean(r, 20, 80) for r in ranks]
        out.append(_insight(
            "futures", "FII index futures", leans[-1] or insights.MIXED,
            f"FIIs are {shares[-1]:.0f}% long, higher than on {ranks[-1]:.0f}% of the past year's days. Read against their own habit, not against 50%.",
            insights.record(leans, after),
        ))
    if fiis:
        # Calls net long and puts net short gain in a rise; the reverse gains in a fall.
        leans = [
            insights.BULL if c > 0 > p else insights.BEAR if c < 0 < p else insights.MIXED
            for c, p in ((x.call_index_long - x.call_index_short, x.put_index_long - x.put_index_short) for x in fiis)
        ]
        x = fiis[-1]
        calls, puts = ("bought more than sold" if a > b else "sold more than bought" for a, b in ((x.call_index_long, x.call_index_short), (x.put_index_long, x.put_index_short)))
        out.append(_insight("options", "FII index options", leans[-1], f"FIIs have calls {calls} and puts {puts}. This can also be a hedge on shares they own.", insights.record(leans, after)))
    return out


def _expected_range(nifty: list[IndexDay], vix: list[IndexDay]) -> list[dict[str, Any]]:
    fear = {r.day: r.close for r in vix}
    both = [(r.close, fear[r.day]) for r in nifty if r.day in fear]
    return insights.expected_range([c for c, _ in both], [v for _, v in both]) if both else []


def _pre_open() -> dict[str, Any] | None:
    """The last auction: how many stocks were matched higher and lower, and the largest gaps where at least
    ₹10 lakh changed hands: below that a gap is one order."""
    with session() as s:
        day = s.exec(select(func.max(PreOpen.day))).one()
        if day is None:
            return None
        rows = s.exec(select(PreOpen, Metric).join(Metric, col(Metric.symbol) == col(PreOpen.symbol)).where(PreOpen.day == day, Metric.kind == "stock")).all()
    traded = sorted(((p, m) for p, m in rows if p.turnover_cr >= 0.1), key=lambda x: x[0].change_pct)

    def gaps(found: Sequence[tuple[PreOpen, Metric]]) -> list[dict[str, Any]]:
        return [{"symbol": p.symbol, "name": m.name, "close": p.price, "change_1d": p.change_pct, "turnover_cr": p.turnover_cr} for p, m in found]
    return {
        "day": day, "up": sum(p.change_pct > 0 for p, _ in rows), "down": sum(p.change_pct < 0 for p, _ in rows),
        "gainers": gaps([x for x in traded[::-1] if x[0].change_pct > 0][:8]), "losers": gaps([x for x in traded if x[0].change_pct < 0][:8]),
    }


def market() -> dict[str, Any]:
    day = last_trading_day()
    if day is None:
        return {"day": None}
    history = _index_history([*HEADLINE, *SECTORS], day - timedelta(days=HISTORY_DAYS))
    stock = Metric.kind == "stock"
    with session() as s:
        def count(*where: Any) -> int:
            return s.exec(select(func.count()).select_from(Metric).where(stock, *where)).one()

        def movers(order: Any, *where: Any) -> list[dict[str, Any]]:
            q = select(Metric).where(stock, col(Metric.turnover_cr) >= 10, col(Metric.change_1d).is_not(None), *where).order_by(order).limit(8)
            return [{k: getattr(m, k) for k in ("symbol", "name", "close", "change_1d", "volume_ratio")} for m in s.exec(q)]

        with_200 = count(col(Metric.sma200).is_not(None))
        flows = s.exec(select(CashFlow).order_by(col(CashFlow.day).desc()).limit(20)).all()
        held = s.exec(select(ParticipantDay).order_by(col(ParticipantDay.day).desc()).limit(4)).all()
        held_history = s.exec(select(ParticipantDay).where(ParticipantDay.day >= day - timedelta(days=HISTORY_DAYS)).order_by(col(ParticipantDay.day))).all()
        deal_day = s.exec(select(func.max(Deal.day))).one()
        deals = s.exec(select(Deal).where(Deal.day == deal_day).order_by((col(Deal.qty) * col(Deal.price)).desc()).limit(12)).all() if deal_day else []
        breadth = {
            "advances": count(col(Metric.change_1d) > 0), "declines": count(col(Metric.change_1d) < 0),
            "above_200d_pct": round(100 * count(col(Metric.close) > col(Metric.sma200)) / with_200, 1) if with_200 else None,
            "at_high": count(col(Metric.from_high) >= -1), "stocks": count(),
        }
        sectors = sorted((_index(n, history[n]) | {"history": []} for n in SECTORS if n in history), key=lambda x: -(x["ret_1m"] or 0))
        nifty = history.get("Nifty 50", [])
        return {
            "day": day,
            "insights": _insights(breadth, sectors, flows, held_history, nifty), "expected_range": _expected_range(nifty, history.get("India VIX", [])),
            "indices": [_index(n, history[n]) for n in HEADLINE if n in history],
            "sectors": sectors, "breadth": breadth,
            "gainers": movers(col(Metric.change_1d).desc()), "losers": movers(col(Metric.change_1d)),
            "active_up": movers(col(Metric.volume_ratio).desc(), col(Metric.volume_ratio) >= BUSY, col(Metric.change_1d) > 0),
            "active_down": movers(col(Metric.volume_ratio).desc(), col(Metric.volume_ratio) >= BUSY, col(Metric.change_1d) < 0),
            "pre_open": _pre_open(),
            "cash_flows": [f.model_dump() for f in flows], "participants": [p.model_dump() for p in held],
            "participant_history": _long_shares(held_history),
            "deals": [d.model_dump() for d in deals],
        }


BUSY = 1.5  # times the 20-day average volume
PHASES = {
    "leading": "Ahead of the Nifty over three months, and still gaining on it.",
    "weakening": "Ahead of the Nifty over three months, but it lost ground this month.",
    "improving": "Behind the Nifty over three months, but it gained ground this month.",
    "lagging": "Behind the Nifty over three months, and still losing ground.",
}


def _median(values: Iterable[float | None]) -> float | None:
    known = [v for v in values if v is not None]
    return statistics.median(known) if known else None


def sectors(names: Collection[str] = tuple(datasets.SECTOR_FILES)) -> dict[str, Any]:
    """Each of these indices, the sectors unless others are named, against the Nifty, and what its stocks are doing."""
    day = last_trading_day()
    if day is None:
        return {"day": None, "rows": []}
    history = _index_history([BENCHMARK, *names], day - timedelta(days=HISTORY_DAYS))
    nifty = {r.day: r.close for r in history.get(BENCHMARK, [])}
    members: dict[str, list[Metric]] = {}
    with session() as s:
        for name, m in s.exec(select(IndexMember.index_name, Metric).join(Metric, col(Metric.symbol) == col(IndexMember.symbol))):
            members.setdefault(name, []).append(m)
    out: list[dict[str, Any]] = []
    raw: list[list[float | None]] = []
    for name in names:
        if name not in history:
            continue
        ratio = [r.close / nifty[r.day] for r in history[name] if r.day in nifty]
        phases = [insights.phase(ratio[: i + 1]) for i in range(len(ratio))]
        now, stocks = phases[-1] if phases else None, members.get(name, [])
        measured = [m for m in stocks if m.sma50 is not None]
        above = sum(m.close > m.sma50 for m in measured)  # type: ignore[operator]
        moves = [_back(history[name], n) for n in (5, 21, 63)]
        base = [_back(history.get(BENCHMARK, []), n) for n in (5, 21, 63)]
        factors = [None if a is None or b is None else a - b for a, b in zip(moves, base, strict=True)] + [
            above / len(measured) if measured else None, _median(m.volume_ratio for m in stocks), _median(m.deliv_ratio for m in stocks),
        ]
        lean = insights.MIXED
        if now and measured:
            inside = insights.lean(100 * above / len(measured), 40, 60)
            lean = inside if inside == (insights.BULL if now in ("leading", "improving") else insights.BEAR) else insights.MIXED
        out.append(_index(name, history[name]) | {
            "phase": now, "lean": lean, "reading": PHASES.get(now or "", "Too little history to say."),
            "record": insights.record(phases, ratio) if phases else None,
            "stocks": len(stocks), "measured": len(measured), "above_50d": above,
            "up": sum((m.change_1d or 0) > 0 for m in stocks), "down": sum((m.change_1d or 0) < 0 for m in stocks),
            "busy": sum((m.volume_ratio or 0) >= BUSY for m in stocks), "score": None,
        })
        raw.append(factors)
    # 0 to 100: its rank among these on each factor, averaged. One that lacks a factor has no score.
    whole = [i for i, f in enumerate(raw) if None not in f]
    if len(whole) > 1:
        columns = [percentiles([raw[i][k] for i in whole]) for k in range(6)]  # type: ignore[misc]
        for at, i in enumerate(whole):
            out[i]["score"] = round(sum(c[at] for c in columns) / 6)
    return {"day": day, "rows": sorted(out, key=lambda x: -(x["ret_1m"] or 0))}


def sector(name: str) -> dict[str, Any]:
    """One sector or strategy index: where it stands, how far it usually moves, and each stock against it."""
    files = datasets.SECTOR_FILES | datasets.STRATEGY_FILES
    if name not in files:
        raise NotFound(f"no index {name!r}")
    found = sectors(tuple(datasets.SECTOR_FILES if name in datasets.SECTOR_FILES else datasets.STRATEGY_FILES))
    row = next((r for r in found["rows"] if r["name"] == name), None)
    if row is None:
        raise NotFound(f"no prices for {name!r} yet")
    since = found["day"] - timedelta(days=HISTORY_DAYS)
    index = {r.day: r.close for r in _index_history([name], since)[name]}
    with session() as s:
        stocks = s.exec(select(Metric).join(IndexMember, col(IndexMember.symbol) == col(Metric.symbol)).where(IndexMember.index_name == name)).all()
    bars = prices.load(since, [m.symbol for m in stocks])
    return row | {
        "day": found["day"], "listed": bool(files[name]), "expected_range": insights.usual_range(list(index.values())),
        "members": [m.model_dump() | {
            "trend": insights.trend(m.close, m.sma50, m.sma200), "sector_beta": beta(bars[m.symbol], index),
            "vs_sector": round(m.ret_1m - row["ret_1m"], 2) if m.ret_1m is not None and row["ret_1m"] is not None else None,
        } for m in stocks],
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


TRENDS = {
    "uptrend": (insights.BULL, "Above its 50-day average, and that above the 200-day."),
    "pullback": (insights.MIXED, "Below its 50-day average, inside a longer rise."),
    "recovering": (insights.MIXED, "Back above its 50-day average, inside a longer fall."),
    "downtrend": (insights.BEAR, "Below its 50-day average, and that below the 200-day."),
}
BUILDUPS = {
    "long buildup": (insights.BULL, "Price and open interest both rose: new buyers."),
    "short covering": (insights.MIXED, "Price rose as positions closed: sellers leaving, not new buyers."),
    "short buildup": (insights.BEAR, "Price fell as open interest rose: new sellers."),
    "long unwinding": (insights.MIXED, "Price and open interest both fell: buyers leaving, not new sellers."),
}


def heatmap() -> list[dict[str, Any]]:
    """Every stock NSE names a sector for (the 750 largest), the largest first."""
    keys = ("symbol", "name", "industry", "close", "change_1d", "ret_1w", "ret_1m", "ret_3m", "ret_1y", "mcap_cr")
    with session() as s:
        rows = s.exec(select(Metric).where(Metric.kind == "stock", Metric.industry != "").order_by(col(Metric.mcap_cr).desc())).all()
    return [{k: getattr(m, k) for k in keys} for m in rows]


def _stock_insights(m: Metric, f: FnoDay | None) -> list[dict[str, Any]]:
    out = []
    if state := insights.trend(m.close, m.sma50, m.sma200):
        out.append(_insight("trend", f"Trend: {state}", *TRENDS[state]))
    if m.rs is not None:
        out.append(_insight("strength", "Against other stocks", insights.lean(m.rs, 30, 70), f"Did better than {m.rs:.0f}% of stocks over three and six months."))
    if m.volume_ratio is not None and m.change_1d is not None:
        lean = insights.MIXED if m.volume_ratio < BUSY or not m.change_1d else insights.BULL if m.change_1d > 0 else insights.BEAR
        kept = f", {m.deliv_pct:.0f}% of it delivered" if m.deliv_pct is not None else ""
        out.append(_insight("volume", "Volume", lean, f"{m.volume_ratio:.1f} times its 20-day average{kept}, with the price {m.change_1d:+.1f}%."))
    if f and f.day == m.day and (built := buildup(f.fut_change_pct, f.fut_oi_change_pct)):
        out.append(_insight("futures", f"Futures: {built}", *BUILDUPS[built]))
    return out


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
        shorted = s.exec(select(ShortSale).where(ShortSale.symbol == symbol).order_by(col(ShortSale.day).desc()).limit(1)).first()
        auction = s.exec(select(PreOpen).where(PreOpen.symbol == symbol).order_by(col(PreOpen.day).desc()).limit(1)).first()
        mine = set(s.exec(select(IndexMember.index_name).where(IndexMember.symbol == symbol)).all())
    return {
        "insights": _stock_insights(metric, derivative) if metric else [], "expected_range": insights.usual_range([b.close for b in bars]),
        "sectors": [{k: x[k] for k in ("name", "phase", "lean", "reading", "ret_1m")} for x in sectors()["rows"] if x["name"] in mine] if mine else [],
        "strategies": [n for n in datasets.STRATEGY_FILES if n in mine],
        "short_sale": shorted.model_dump() if shorted else None, "pre_open": auction.model_dump() if auction else None,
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
        # The NAV comes a day late: it is held against that day's price, never today's.
        nav_day = s.exec(select(func.max(EtfNav.day))).one()
        worth = select(EtfNav, EquityDay.close).join(EquityDay, (col(EquityDay.symbol) == col(EtfNav.symbol)) & (col(EquityDay.day) == col(EtfNav.day)))
        premium = {n.symbol: round(100 * (close / n.nav - 1), 2) for n, close in s.exec(worth.where(EtfNav.day == nav_day))}
    seen: set[tuple[str, str]] = set()
    out = []
    for m in rows:
        key = (m.asset_class, m.underlying.casefold())
        out.append(m.model_dump() | {"most_traded": key not in seen, "premium": premium.get(m.symbol), "nav_day": nav_day})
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
