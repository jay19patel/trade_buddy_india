"""Pretend orders at live prices. It is given prices and nothing else: it has no way to reach a broker."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from app.backtest.costs import SLIPPAGE_PCT
from app.brokers.base import Order, State


class Paper:
    def __init__(self, price: Callable[[str], float]) -> None:
        self._price = price

    def _deal(self, o: Order) -> State:
        price = self._price(o.symbol)
        if o.stop is not None and price > o.stop:
            return State("open")
        paid = round(price * (1 + SLIPPAGE_PCT / 100 * (1 if o.side == "buy" else -1)), 2)
        if o.stop is None and (paid > o.limit if o.side == "buy" else paid < o.limit):
            return State("open")
        return State("filled", o.qty, paid)

    def place(self, order: Order) -> State:
        return self._deal(order)

    def look(self, order: Order, broker_id: str) -> State | None:
        return self._deal(order)

    def past(self, order: Order, broker_id: str, day: date) -> State | None:
        return State("cancelled")  # an order lasts a day

    def cancel(self, order: Order, broker_id: str) -> State:
        return State("cancelled")
