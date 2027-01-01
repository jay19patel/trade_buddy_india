"""What a broker has to do for the trader (`app.trader`). A broker never decides anything.

An order is known by its `key`, which is made from the plan and written down before it is sent. When a
broker cannot tell whether an order exists it raises `BrokerTimeout`: the trader then looks the key up, and
never sends it again.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class Order:
    key: str
    symbol: str  # NSE:SBIN-EQ
    side: str  # buy | sell
    qty: int
    limit: float  # the worst price accepted; a stop order has none of its own
    intraday: bool
    stop: float | None = None  # a stop order: dealt once the price is here


@dataclass(frozen=True)
class State:
    status: str  # open | filled | cancelled | rejected
    filled: int = 0
    price: float | None = None  # the average it filled at
    broker_id: str = ""
    message: str = ""


class Broker(Protocol):
    def place(self, order: Order) -> State: ...

    def look(self, order: Order, broker_id: str) -> State | None:
        """What became of it; None when the broker never had it."""
        ...

    def past(self, order: Order, broker_id: str, day: date) -> State | None:
        """How an order of an earlier day ended."""
        ...

    def cancel(self, order: Order, broker_id: str) -> State:
        """Ask for it to be cancelled, and say what it is now: it may have filled first."""
        ...
