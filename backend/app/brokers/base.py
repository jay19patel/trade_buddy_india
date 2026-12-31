"""What a broker will have to do. None is implemented yet: this is the interface the first Indian
broker is written against (docs/ROADMAP.md).

A broker never decides anything; it fills or refuses. It is idempotent on `client_order_id` and raises
`BrokerTimeout` (never `BrokerError`) when it cannot tell whether an order exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Account:
    broker: str
    equity: float  # cash plus open positions marked to market, in rupees
    available: float
    margin_used: float


@dataclass(frozen=True)
class Order:
    client_order_id: str
    symbol: str
    side: str  # buy | sell
    qty: int
    limit_price: float  # the worst price accepted


@dataclass(frozen=True)
class Fill:
    client_order_id: str
    qty: int
    price: float
    charges: float
    exchange_id: str = ""


class Broker(Protocol):
    name: str

    def not_ready(self) -> str:
        """Why this broker cannot take orders right now, or ""."""
        ...

    async def account(self) -> Account: ...

    async def execute(self, order: Order) -> Fill:
        """Fill now at `limit_price` or better, or raise BrokerError. A partial fill returns the filled quantity."""
        ...

    async def lookup(self, client_order_id: str) -> Fill | None:
        """The fill of an order sent earlier, or None when the broker never filled it."""
        ...
