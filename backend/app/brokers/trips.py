"""Fills matched into finished trades, first in first out. Pure.

One trade is one closing order: what it sold (or bought back), against the oldest of what was open. A
position closed in three orders is three trades, each with the profit it booked.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

EPS = 1e-6


@dataclass(slots=True)
class Fill:
    key: str  # what it is a fill of: the same for everything that can close it
    symbol: str
    at: float
    day: date
    buy: bool
    qty: float
    value: float
    intraday: bool
    can_short: bool  # delivery shares cannot be sold before they are bought
    charges: float = 0.0
    tag: str = ""


@dataclass(slots=True)
class Trip:
    key: str
    symbol: str
    long: bool
    qty: float
    entry_value: float
    exit_value: float
    opened: float
    closed: float
    charges: float
    intraday: bool
    tag: str
    expired: bool = False

    @property
    def pnl(self) -> float:
        gross = self.exit_value - self.entry_value
        return (gross if self.long else -gross) - self.charges


def match(fills: list[Fill]) -> tuple[list[Trip], list[Fill], int]:
    """The finished trades, what is still open, and how many sales had nothing to close: shares bought
    before the history begins. Their profit is unknown, so they are counted and left out."""
    books: dict[tuple[str, bool], list[Fill]] = defaultdict(list)
    trips: list[Trip] = []
    unmatched = 0
    for f in sorted(fills, key=lambda x: x.at):
        today = books[(f.key, True)]
        if today and today[0].day < f.day:  # an intraday position still open the next day was carried over
            books[(f.key, False)] += today
            today.clear()
        book = books[(f.key, f.intraday)]
        left, trip = f.qty, None
        while left > EPS and book and book[0].buy != f.buy:
            lot = book[0]
            took = min(left, lot.qty)
            part, mine = took / lot.qty, took / f.qty
            if trip is None:
                trip = Trip(f.key, f.symbol, lot.buy, 0, 0, 0, lot.at, f.at, 0, f.intraday, lot.tag or f.tag)
                trips.append(trip)
            trip.qty += took
            trip.entry_value += lot.value * part
            trip.exit_value += f.value * mine
            trip.charges += lot.charges * part + f.charges * mine
            left -= took
            if lot.qty - took <= EPS:
                book.pop(0)
            else:
                lot.qty, lot.value, lot.charges = lot.qty - took, lot.value * (1 - part), lot.charges * (1 - part)
        if left > EPS:
            if not f.buy and not f.can_short:
                unmatched += 1
                continue
            rest = left / f.qty
            book.append(Fill(f.key, f.symbol, f.at, f.day, f.buy, left, f.value * rest, f.intraday, f.can_short, f.charges * rest, f.tag))
    return trips, [lot for book in books.values() for lot in book], unmatched
