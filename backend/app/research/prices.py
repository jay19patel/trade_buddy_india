"""Daily prices adjusted for splits and bonuses, as every return and indicator must read them.

What is stored is what traded. On an ex-date NSE itself publishes the previous close restated to the
new share, so the adjustment is NSE's own number, used only on dates its corporate-action list names.
SME stocks have no restated close: theirs comes from the action's own words. A consolidation done while a
stock was suspended is in no list: the price file's own previous close says it. Dividends are not adjusted
for, so returns are price returns.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from sqlmodel import col, select

from app.core.db import session
from app.core.models import CorporateAction, EquityDay

ADJUSTING = re.compile(r"split|sub-division|bonus|rights|consolidation|demerger", re.I)
SPLIT = re.compile(r"from\s+r[se]\.?\s*([\d.]+).*?to\s+r[se]\.?\s*([\d.]+)", re.I)
BONUS = re.compile(r"bonus\D*(\d+)\s*:\s*(\d+)", re.I)


@dataclass(frozen=True, slots=True)
class Bar:
    day: date
    open: float
    high: float
    low: float
    close: float
    volume: float
    turnover_cr: float
    deliv_pct: float | None


def stated_factor(subject: str) -> float:
    """What an old price is multiplied by, from the action's words; 1 when they do not say."""
    if m := SPLIT.search(subject):
        return float(m[2]) / float(m[1])
    if m := BONUS.search(subject):
        new, held = float(m[1]), float(m[2])
        return held / (held + new)
    return 1.0


def actions_since(symbol: str, after: date, until: date) -> list[str]:
    """What changed the share itself on the days after `after`, up to `until`, in NSE's words."""
    with session() as s:
        found = s.exec(select(CorporateAction.subject).where(
            CorporateAction.symbol == symbol, CorporateAction.ex_date > after, CorporateAction.ex_date <= until).order_by(col(CorporateAction.ex_date))).all()
    return [x for x in found if ADJUSTING.search(x)]


def adjust(rows: list[EquityDay], actions: dict[date, list[str]]) -> list[Bar]:
    """One security's rows, oldest first, with every price before an ex-date restated to today's share."""
    factors = [1.0] * len(rows)  # applies to every row BEFORE this one
    for ex_date, subjects in actions.items():
        i = next((i for i, r in enumerate(rows) if r.day >= ex_date), None)
        if not i:  # before the first row, or not reached yet
            continue
        r = rows[i]
        if r.day == ex_date and r.adj_prev_close and r.prev_close:
            factors[i] = r.adj_prev_close / r.prev_close
        else:
            for subject in subjects:
                factors[i] *= stated_factor(subject)
    for i, (before, r) in enumerate(pairwise(rows), 1):
        restated = r.prev_close / before.close if r.prev_close and before.close else 1.0
        if factors[i] == 1.0 and not 0.5 < restated < 2:
            factors[i] = restated
    out, f = [], 1.0
    for r, own in zip(reversed(rows), reversed(factors), strict=True):
        out.append(Bar(r.day, r.open * f, r.high * f, r.low * f, r.close * f, r.volume / f, r.turnover_cr, r.deliv_pct))
        f *= own
    return out[::-1]


def load(since: date, symbols: Collection[str] | None = None) -> dict[str, list[Bar]]:
    """Adjusted daily bars from `since`, per symbol; every symbol when none are named."""
    q = select(EquityDay).where(EquityDay.day >= since).order_by(col(EquityDay.symbol), col(EquityDay.day))
    a = select(CorporateAction).where(CorporateAction.ex_date >= since)
    if symbols is not None:
        q, a = q.where(col(EquityDay.symbol).in_(symbols)), a.where(col(CorporateAction.symbol).in_(symbols))
    rows: dict[str, list[EquityDay]] = defaultdict(list)
    actions: dict[str, dict[date, list[str]]] = defaultdict(lambda: defaultdict(list))
    with session() as s:
        for r in s.exec(q):
            rows[r.symbol].append(r)
        for x in s.exec(a):
            if ADJUSTING.search(x.subject):
                actions[x.symbol][x.ex_date].append(x.subject)
    return {symbol: adjust(r, actions.get(symbol, {})) for symbol, r in rows.items()}
