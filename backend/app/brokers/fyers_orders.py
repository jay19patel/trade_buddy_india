"""The only code that can place or cancel a real order. Imported in one place, `trader.broker`, and only for
a plan that is not on paper.

FYERS takes orders from its "trading app" called from a registered static IP, and never more than 10 a
second; one request at a time with a pause stays far below.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from datetime import date
from typing import Any

from app.brokers import fyers
from app.brokers.base import Order, State
from app.errors import BrokerError, BrokerTimeout

LIMIT, STOP = 1, 3
SAYS = {"filled": "filled", "cancelled": "cancelled", "expired": "cancelled", "rejected": "rejected", "pending": "open", "transit": "open"}


def tick(price: float) -> float:
    """NSE's price step. It is set from last month's close: 20% above is allowed for, as a coarser step always fits."""
    return next((step for most, step in ((250, 0.01), (1000, 0.05), (5000, 0.1), (10_000, 0.5), (20_000, 1.0)) if price * 1.2 <= most), 5.0)


def on_tick(price: float) -> float:
    """Down, always: a buy is never above its maximum, and a sell fills sooner."""
    step = tick(price)
    return round(math.floor(round(price / step, 6)) * step, 2)


def _state(o: dict[str, Any]) -> State:
    if o["status"] not in SAYS:
        raise BrokerError(f"FYERS changed its format: {o['status']!r} is not an order status")
    return State(SAYS[o["status"]], int(o["filled"]), o["price"], o["id"], o["message"])


def _readable(rows: Iterable[dict[str, Any]], read: Callable[[dict[str, Any]], dict[str, Any]]) -> list[dict[str, Any]]:
    """One odd row, of a stock that is not even held, must not hide all the others: it is handed on with its `error`."""
    out = []
    for r in rows:
        try:
            o = read(r)
            fyers.contract(o["symbol"])
        except BrokerError as exc:
            o = {"symbol": str(r.get("symbol") or ""), "error": str(exc)}
        out.append(o)
    return out


class FyersOrders(fyers.Fyers):
    def place(self, order: Order) -> State:
        buy = order.side == "buy"
        body = {
            "symbol": order.symbol, "qty": order.qty, "side": 1 if buy else -1, "type": STOP if order.stop is not None else LIMIT,
            "productType": "INTRADAY" if order.intraday else "CNC", "validity": "DAY", "disclosedQty": 0, "offlineOrder": False,
            "limitPrice": 0 if order.stop is not None else on_tick(order.limit),
            "stopPrice": 0 if order.stop is None else on_tick(order.stop), "stopLoss": 0, "takeProfit": 0, "orderTag": order.key,
        }
        try:
            sent = self._send("POST", "/orders/sync", json=body, headers=self._auth)
        except (BrokerTimeout, fyers.RateLimited, fyers.NotConnected):
            raise
        except BrokerError as exc:
            return State("rejected", message=str(exc))
        return State("open", broker_id=str(fyers.need(sent, "id")))

    def look(self, order: Order, broker_id: str) -> State | None:
        rows = fyers.need(self.read("/orders", **({"id": broker_id} if broker_id else {"order_tag": f"1:{order.key}"})), "orderBook") or []
        # Checked here too: were the filter ignored, another order would be taken for this one.
        mine = [r for r in rows if (str(r.get("id")) == broker_id if broker_id else r.get("orderTag") == f"1:{order.key}")]
        return _state(fyers.order(mine[0])) if mine else None

    def orders(self, since: date | None = None, until: date | None = None) -> list[dict[str, Any]]:
        """Every order of the account: today's, or those of earlier days."""
        if since and until:
            return _readable(self.report("/order-history", since, until), fyers.past_order)
        return _readable(fyers.need(self.read("/orders"), "orderBook") or [], fyers.order)

    def past(self, order: Order, broker_id: str, day: date) -> State | None:
        rows = [fyers.past_order(r) for r in self.report("/order-history", day, day)]
        mine = [o for o in rows if o["id"] == broker_id]
        return _state(mine[0]) if mine else None

    def cancel(self, order: Order, broker_id: str) -> State:
        try:
            self._send("DELETE", "/orders/sync", json={"id": broker_id}, headers=self._auth)
        except BrokerTimeout:
            raise
        except BrokerError:
            pass  # it may have filled a moment ago: what it is now decides
        now = self.look(order, broker_id)
        if now is None:
            raise BrokerTimeout(f"FYERS does not show the order {order.key}")
        return now
