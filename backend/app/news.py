"""What companies tell NSE, in short: read every hour, weighed by its subject, kept 30 days. The words are
NSE's own summary of each filing; nothing is added to them."""

from __future__ import annotations

import json
import threading
from datetime import date, datetime, timedelta
from typing import Any

from sqlmodel import col, func, select

from app.core.db import session
from app.core.models import Holding, IndexMember, News, TradePlan, Watch
from app.market import calendar
from app.market.calendar import IST
from app.nse.client import SITE, NseClient
from app.nse.validate import UNIVERSE

# Parts of NSE's subjects, in lower case. What can move a price, and what hardly ever does; the rest is between.
BIG = (
    "outcome of board", "financial result", "integrated filing- financial", "orders/contracts", "order(s)/contract(s)", "acquisition", "amalgamation", "merger", "scheme of arrangement",
    "credit rating", "resignation", "change in management", "change in auditors", "insolvency", "litigation", "action(s)", "dividend", "bonus", "split", "buyback", "open offer",
    "capacity addition", "commencement of commercial", "sale or disposal", "licenses", "rumour", "disruption", "material issue", "fraud", "default", "business update",
)
ROUTINE = (
    "trading window", "newspaper", "shareholders meeting", "investor meet", "esop", "certificate", "digital database", "investor presentation", "company secretary", "amendment to aoa",
    "general updates",
)
LIVE = ("DRAFT", "APPROVED", "ARMED", "TRIGGERED", "ORDER_PLACED", "OPEN")

_turn = threading.Lock()  # the hourly job and the morning check store the same rows


def weigh(subject: str) -> int:
    s = subject.lower()
    return 2 if any(x in s for x in BIG) else 0 if any(x in s for x in ROUTINE) else 1


def update(since: date | None = None) -> str:
    """Read the announcements from that day on; two days back unless it is told otherwise."""
    until = calendar.today()
    since = since or until - timedelta(days=2)
    client = NseClient()
    try:
        raw = client.get(f"{SITE}/api/corporate-announcements?index=equities&from_date={since:%d-%m-%Y}&to_date={until:%d-%m-%Y}")
    finally:
        client.close()
    rows = [
        News(
            id=r["seq_id"], symbol=r["symbol"], name=r["sm_name"] or "", at=datetime.fromisoformat(r["sort_date"]).replace(tzinfo=IST).timestamp(), subject=r["desc"],
            text=(r.get("voiceSummary") or r["attchmntText"] or "")[:1500], url=u if (u := r["attchmntFile"] or "").startswith("https://") else "", weight=weigh(r["desc"]),
        )
        for r in json.loads(raw)
    ]
    with _turn, session() as s:
        for n in rows:
            s.merge(n)
        s.commit()
    return f"{len(rows)} announcements since {since:%d %b}"


def _matching(since: float, symbols: set[str] | None, least: int, q: str) -> Any:
    query = select(News).where(News.at >= since, News.weight >= least)
    if symbols is not None:
        query = query.where(col(News.symbol).in_(symbols))
    if q:
        query = query.where(col(News.symbol).icontains(q, autoescape=True) | col(News.name).icontains(q, autoescape=True))
    return query.order_by(col(News.at).desc(), col(News.id).desc())  # many share a second: the id keeps the pages apart


def find(since: float, symbols: set[str] | None = None, least: int = 0, q: str = "", limit: int | None = None) -> list[News]:
    """Newest first; `symbols` None is every company."""
    with session() as s:
        return list(s.exec(_matching(since, symbols, least, q).limit(limit)).all())


def mine() -> set[str]:
    """The companies watched, planned or held."""
    with session() as s:
        return {
            *s.exec(select(Watch.symbol)).all(), *s.exec(select(TradePlan.symbol).where(col(TradePlan.status).in_(LIVE))).all(),
            *s.exec(select(Holding.symbol).where(Holding.kind == "share", col(Holding.exit_day).is_(None))).all(),
        }


def page(whose: str, least: int, q: str, days: int, page: int, size: int) -> dict[str, Any]:
    with session() as s:
        symbols = None if whose == "all" else mine() if whose == "mine" else set(s.exec(select(IndexMember.symbol).where(IndexMember.index_name == UNIVERSE)).all())
        newest = s.exec(select(func.max(News.at))).one()
    start = datetime.combine(calendar.today() - timedelta(days=days - 1), datetime.min.time(), IST).timestamp()
    query = _matching(start, symbols, least, q)
    with session() as s:
        total = s.exec(select(func.count()).select_from(query.order_by(None).subquery())).one()
        pages = max(1, -(-total // size))
        page = min(max(page, 1), pages)
        rows = s.exec(query.offset((page - 1) * size).limit(size)).all()
    return {
        "rows": [n.model_dump() for n in rows], "total": total, "page": page, "pages": pages, "size": size,
        "newest": newest, "companies": None if symbols is None else len(symbols),
    }
