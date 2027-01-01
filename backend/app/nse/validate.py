"""Is a file whole, and does the day make sense? A file that is not whole is refused and asked for again;
a doubt about one stock is only told, as it may be real."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

from sqlmodel import col, func, select

from app.core.db import session
from app.core.models import EquityDay, Fetch, IndexMember, Metric

LEAST_SHARE = 0.7  # of the rows the nearest stored day has
JUMP_PCT = 25.0  # past NSE's widest daily band of 20%; on split-adjusted prices
UNIVERSE = "Nifty 500"
NAMED = 10


def refuse(dataset: str, rows: Sequence[dict[str, Any]], day: date) -> None:
    with session() as s:
        usual = s.exec(
            select(Fetch.rows).where(Fetch.dataset == dataset, Fetch.status == "ok", Fetch.day != day)
            .order_by(func.abs(func.julianday(Fetch.day) - func.julianday(day))).limit(1)
        ).first()
    if usual and len(rows) < LEAST_SHARE * usual:
        raise ValueError(f"only {len(rows)} rows, where the nearest day has {usual}: the file is not whole")
    if dataset == "prices" and len({r["symbol"] for r in rows}) < len(rows):
        raise ValueError("a symbol is in the file twice")


def _say(what: str, names: Sequence[str]) -> list[str]:
    more = f" and {len(names) - NAMED} more" if len(names) > NAMED else ""
    return [f"{what}: {', '.join(names[:NAMED])}{more}"] if names else []


def doubts(day: date) -> list[str]:
    """What looks odd among the Nifty 500 once the day is measured."""
    universe = select(IndexMember.symbol).where(IndexMember.index_name == UNIVERSE)
    with session() as s:
        before = s.exec(select(func.max(EquityDay.day)).where(EquityDay.day < day)).one()
        # Only what traded the session before: the index holds REITs too, which are not stored.
        traded, last = (select(EquityDay.symbol).where(EquityDay.day == d) for d in (day, before))
        absent = s.exec(universe.where(col(IndexMember.symbol).in_(last), col(IndexMember.symbol).not_in(traded)).order_by(IndexMember.symbol)).all()
        jumped = s.exec(
            select(Metric.symbol, Metric.change_1d)
            .where(Metric.day == day, func.abs(Metric.change_1d) >= JUMP_PCT, col(Metric.symbol).in_(universe)).order_by(Metric.symbol)
        ).all()
    return _say("No price today", absent) + _say(f"Moved {JUMP_PCT:g}% or more, check for a corporate action", [f"{x} {c:+.0f}%" for x, c in jumped])
