"""The process that watches prices and deals.

    python -m app.trader

One of it, apart from the worker so that no download can hold a trigger up. All it knows is in the
database: a restart goes on where it was. An order is written down under a key made from its plan before
it is sent, and one whose fate is unknown is looked up, never sent again.

Every plan is traded on paper. In the modes semi and live a real trade is made beside each paper trade
that was entered: the same shares, sold when the paper one is. It goes one way: what the owner does in
FYERS ends the real trade, never the paper one.
"""

from __future__ import annotations

import fcntl
import logging
import math
import threading
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlmodel import col, func, select

from app import plans, risk, settings, triggers, watch
from app.backtest import costs
from app.brokers import account, fyers
from app.brokers.base import Broker, Order, State
from app.brokers.paper import Paper
from app.config import get_config
from app.core import logstore
from app.core.db import init_db, kv_get, kv_set, session
from app.core.events import publish
from app.core.models import KV, PlanEvent, PlanOrder, TradePlan
from app.errors import BrokerError, BrokerTimeout
from app.market import calendar
from app.market.calendar import IST
from app.notify import notifier
from app.research import prices
from app.triggers import Candle, Quote

log = logging.getLogger(__name__)

EVERY = 3.0  # seconds between looks at the prices: 20 requests a minute of the 50 allowed
STALE = 120  # seconds in which not one watched price or volume changed: the feed is dead
ENTRY_WAIT, EXIT_WAIT = 30, 15  # seconds an order may wait for its price
UNKNOWN_WAIT = 30  # seconds to look for an order of which no answer came
CONFIRM_WAIT = 300
BUFFER_PCT = 0.2  # a buy's limit above the price seen, never above the plan's maximum
EXIT_BUFFER_PCT = 1.0
TRIES = 3
TRY_AGAIN = 60  # seconds between sell orders once `TRIES` in a row were rejected
AT_PRICE = 1.0003  # a limit that, rounded down to NSE's step, is not below the price seen
TELL_AGAIN = 900  # seconds before the same trouble is told once more


class Feed:
    """Live prices, from FYERS."""

    def __init__(self) -> None:
        self._candles: dict[str, tuple[int, list[Candle]]] = {}

    def quotes(self, symbols: list[str], today: datetime) -> dict[str, tuple[Quote, float]]:
        """Each symbol's quote and its volume; one that has not traded today is left out."""
        with account.client(pause=0, urgent=True) as api:
            found = api.quotes(symbols)
        out = {}
        for name, v in found.items():
            if v.get("lp") and v.get("open_price") and v.get("volume") and datetime.fromtimestamp(float(v.get("tt") or 0), IST).date() == today.date():
                out[name] = Quote(float(v["lp"]), float(v["open_price"]), float(v["atp"]) if v.get("atp") else None), float(v["volume"])
        return out

    def candles(self, symbol: str, now: datetime) -> list[Candle]:
        """Finished 5-minute candles, asked for once per candle: a little after it ends."""
        slot = int((now.timestamp() - 5) // 300)
        have = self._candles.get(symbol)
        if have is None or have[0] != slot:
            with account.client(pause=fyers.DATA_PAUSE_SECONDS) as api:
                rows = api.candles(symbol, 5, now.date() - timedelta(days=5), now.date())
            have = self._candles[symbol] = slot, [r for r in rows if r[0] + 300 <= now.timestamp()]
        return have[1]


def index_future(day: datetime) -> str:
    """The NIFTY future of this month, the next one's after its last Tuesday."""
    month = day.replace(day=1)
    end = (month + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    if day.date() > (end - timedelta(days=(end.weekday() - 1) % 7)).date():
        month = (month + timedelta(days=32)).replace(day=1)
    return f"NSE:NIFTY{month:%y}{fyers.MONTHS[month.month - 1]}FUT"


def broker(mode: str, price: Callable[[str], float]) -> Broker:
    """The only door to a real order, and a plan on paper does not pass through it."""
    if mode == "paper":
        return Paper(price)
    if mode not in ("semi", "live"):
        raise ValueError(f"no broker for the mode {mode!r}")
    from app.brokers.fyers_orders import FyersOrders

    return account.client(FyersOrders, urgent=True)


def tell(subject: str, text: str, level: str = "info") -> None:
    """To the dashboard, and by email on a thread: a slow message must not delay a sale."""
    publish("TradeAlert", f"{subject}: {text}", level)
    threading.Thread(target=notifier.send, args=(settings.load(), subject, text), daemon=True).start()


class Trader:
    def __init__(self, feed: Any = None) -> None:
        self.feed = feed or Feed()
        self._quotes: dict[str, Quote] = {}
        self._moved: dict[str, tuple[Any, float]] = {}  # each symbol's price and volume, and since when they stand
        self._whole: set[tuple[int | None, Any]] = set()  # plans looked at for a split, and the day
        self._trouble = ""
        self._told: dict[str, float] = {}
        self._book: list[dict[str, Any]] | None = None  # FYERS' orders of today, read at most once a look
        self._read_past: set[tuple[int | None, Any]] = set()

    # -- one look --------------------------------------------------------------------------------------

    def tick(self, now: datetime) -> None:
        self._book = None
        hours = calendar.hours(now.date())
        plans.expire(now.date())
        # Until the F&O stocks stop for the closing auction, when FYERS takes no stop orders either.
        trading = hours is not None and hours.opens <= now.time() < hours.fno_closes
        if trading:
            self._arm(now)
        with session() as s:
            active = list(s.exec(select(TradePlan).where(col(TradePlan.status).in_(("ARMED", "TRIGGERED", "ORDER_PLACED", "OPEN")))).all())
        for p in list(active):
            if p.status == "ARMED" and (why := triggers.over(p, now)):
                plans.move(p.id, "SKIPPED" if p.trigger == "time" else "EXPIRED", why)  # type: ignore[arg-type]
                active.remove(p)
        if trading and active:
            self._look_at_prices(active, now)
            # What is held comes first: a sale must not wait for a purchase.
            for p in sorted(active, key=lambda p: ("OPEN", "ORDER_PLACED", "TRIGGERED", "ARMED").index(p.status)):
                try:
                    self._one(p, now)
                except BrokerError as exc:
                    account.heard(exc)
                    self._say_trouble(f"{p.symbol}: {exc}", p.symbol)
                except Exception as exc:  # whatever is wrong with one must not keep the others from being sold
                    log.exception("plan_failed plan=%s", p.id)
                    self._say_trouble(f"{p.symbol}: {type(exc).__name__}, see the System page", p.symbol)
        elif not active:
            self._say_trouble("")
        if hours is not None and now.time() >= hours.fno_closes:
            self._sum_up(now)
        kv_set("trader:beat", {"at": time.time(), "trouble": self._trouble})

    def _say_trouble(self, text: str, what: str = "prices") -> None:
        if text and time.time() - self._told.get(what, 0) > TELL_AGAIN:
            self._told[what] = time.time()
            tell("Trading has a problem", f"{text}. Check what is open in FYERS yourself until this is over.", "error")
        self._trouble = text

    def _sum_up(self, now: datetime) -> None:
        """Once, after the close: what became of today's plans."""
        with session() as s:
            today = s.exec(select(TradePlan).where((TradePlan.day == now.date()) | (TradePlan.status == "OPEN"), col(TradePlan.status).not_in(("DRAFT", "CANCELLED")))).all()
        if today and kv_once("told:close", now):
            tell("Today's trades", "\n".join(f"{p.symbol} ({p.mode or 'not entered'}): {p.status}, {p.reason}" + (f", ₹{risk.pnl_of(p):+,.0f}" if p.entry_price else "") for p in today))

    def _arm(self, now: datetime) -> None:
        with session() as s:
            ready = s.exec(select(TradePlan).where(TradePlan.day == now.date(), TradePlan.status == "APPROVED")).all()
        for p in ready:
            plans.move(p.id, "ARMED", "the market is open: watching")  # type: ignore[arg-type]

    def _look_at_prices(self, active: list[TradePlan], now: datetime) -> None:
        names = sorted({p.ticker for p in active} | ({index_future(now)} if any(p.trigger == "combined" and p.with_index and p.status == "ARMED" for p in active) else set()))
        self._quotes = {}
        try:
            got = self.feed.quotes(names, now)
        except BrokerError as exc:
            account.heard(exc)
            self._say_trouble(f"no live prices: {exc}")
            return
        if not got:
            self._say_trouble("no live prices: FYERS sent none for today")
            return
        for k, (q, volume) in got.items():
            if k not in self._moved or self._moved[k][0] != (q.price, volume):
                self._moved[k] = (q.price, volume), now.timestamp()
        if all(self._old(k, now) for k in got):
            self._say_trouble(f"prices have not moved for {STALE} seconds: they are old")
            return
        self._say_trouble("")
        self._quotes = {k: q for k, (q, _) in got.items()}
        for p in active:
            if q := self._quotes.get(p.ticker):
                p.last, p.last_at = q.price, self._moved[p.ticker][1]
                plans.put(p.id, last=p.last, last_at=p.last_at)  # type: ignore[arg-type]
        for mode in {p.mode for p in active if p.status == "OPEN"}:
            state = risk.state(mode)
            if risk.limit_hit(state) and kv_once(f"told:limit:{mode}", now):
                tell("Daily loss limit reached", f"{mode}: ₹{state['pnl']:,.0f}. No more trades today; what is open keeps its stop.", "error")

    def _old(self, ticker: str, now: datetime) -> bool:
        return now.timestamp() - self._moved[ticker][1] >= STALE

    def _one(self, p: TradePlan, now: datetime) -> None:
        if p.status == "ORDER_PLACED":
            self._entry(p, now)
        elif p.status == "OPEN":
            self._position(p, now)
        elif (q := self._quotes.get(p.ticker)) and not self._old(p.ticker, now):  # one that is halted is not bought
            if p.status == "ARMED":
                self._armed(p, now, q)
            else:
                self._triggered(p, now, q)

    # -- getting in --------------------------------------------------------------------------------------

    def _armed(self, p: TradePlan, now: datetime, q: Quote) -> None:
        act, why = triggers.enter(p, now, q)
        if act == "wait" and why == triggers.NO_CANDLES:  # all but the candles is there
            act, why = triggers.enter(p, now, q, self.feed.candles(p.ticker, now), self._quotes.get(index_future(now)))
        if act == "skip":
            plans.move(p.id, "SKIPPED", why)  # type: ignore[arg-type]
            tell(f"{p.symbol} skipped", why)
        if act != "enter":
            return
        if refused := risk.refuse(p, "paper"):
            plans.move(p.id, "SKIPPED", f"triggered, but {refused}")  # type: ignore[arg-type]
            tell(f"{p.symbol} skipped", refused)
            return
        if plans.move(p.id, "TRIGGERED", why, mode="paper", triggered_at=now.timestamp()):  # type: ignore[arg-type]
            self._triggered(plans.get(p.id), now, q)  # type: ignore[arg-type]

    def _copy(self, p: TradePlan, now: datetime) -> None:
        """A paper trade was entered: the same with real money, if the mode says so."""
        mode = settings.load().mode
        if mode == "paper" or p.approved_by == "agent":  # no person said yes to this one
            return
        real = plans.copy(p, mode, now.timestamp())
        if q := self._quotes.get(p.ticker):
            self._triggered(real, now, q)
        if mode == "semi" and plans.get(real.id).status == "TRIGGERED":  # type: ignore[arg-type]
            tell(f"{p.symbol}: confirm the trade", f"Bought on paper. Buy {real.qty} in FYERS up to ₹{p.high:,.2f}, stop ₹{p.stop:,.2f}? Confirm on the Live Monitor within 5 minutes.", "warning")

    def _triggered(self, p: TradePlan, now: datetime, q: Quote) -> None:
        """Also where a restart between the trigger and the order goes on: no order was written down yet."""
        late = now.timestamp() - (p.triggered_at or 0) > CONFIRM_WAIT
        why = (
            f"the mode changed from {p.mode}" if p.mode not in ("paper", settings.load().mode)
            else "not confirmed in 5 minutes" if late
            else f"₹{q.price:,.2f} left the entry range" if not p.stop < q.price <= p.high
            else risk.refuse(p, p.mode)
        )
        if why:
            plans.move(p.id, "SKIPPED", why)  # type: ignore[arg-type]
            tell(f"{p.symbol} skipped", why)
            return
        if p.mode == "semi" and not p.confirmed:
            return
        order = Order(f"TB{p.id}E", p.ticker, "buy", p.qty, min(p.high, q.price * (1 + BUFFER_PCT / 100)), p.exit_by is not None)
        if plans.move(p.id, "ORDER_PLACED", f"buying {p.qty} up to ₹{order.limit:,.2f}"):  # type: ignore[arg-type]
            self._send(p, "entry", order, now)
            self._entry(p, now)

    def _entry(self, p: TradePlan, now: datetime) -> None:
        row = self._row(f"TB{p.id}E")
        if row is None:  # stopped between the two writes: nothing was sent
            plans.move(p.id, "SKIPPED", "the app stopped before the order was sent")  # type: ignore[arg-type]
            return
        row = self._refresh(p, row, now)
        waited = now.timestamp() - row.at
        if row.status == "open" and (waited > ENTRY_WAIT or risk.state(p.mode)["stopped"]):
            row = self._cancel(p, row)
        if row.status == "rejected":
            plans.move(p.id, "FAILED", f"the order was rejected: {row.message}")  # type: ignore[arg-type]
            tell(f"{p.symbol}: order rejected", row.message, "error")
        elif row.status == "sending" and waited > UNKNOWN_WAIT:
            raise BrokerTimeout("it is not known whether FYERS took the buy order; it is looked up again and never sent twice")
        elif row.status in ("filled", "cancelled") and row.filled:
            part = "" if row.filled == p.qty else f" of {p.qty}"
            if plans.move(p.id, "OPEN", f"bought {row.filled}{part} at ₹{row.price:,.2f}", bought=row.filled, held=row.filled, entry_price=row.price,  # type: ignore[arg-type]
                          stop_now=p.stop, opened_at=now.timestamp()):
                p = plans.get(p.id)  # type: ignore[arg-type]
                tell(f"{p.symbol} bought", f"{row.filled}{part} at ₹{row.price:,.2f} ({p.mode}). Stop ₹{p.stop:,.2f}, target ₹{p.target:,.2f}.")
                self._stop(p, now)
                if p.mode == "paper":
                    self._copy(p, now)
        elif row.status == "cancelled":
            plans.move(p.id, "SKIPPED", "the price moved away before the order filled")  # type: ignore[arg-type]

    # -- getting out --------------------------------------------------------------------------------------

    def _position(self, p: TradePlan, now: datetime) -> None:
        legs = [self._refresh(p, r, now) if r.leg != "outside" else r for r in self._rows(p) if r.leg != "entry"]
        if p.mode != "paper":
            legs = self._outside(p, legs, now)
        sold = sum(r.filled for r in legs)
        if sold != p.bought - p.held:
            p.held = p.bought - sold
            plans.put(p.id, held=p.held)  # type: ignore[arg-type]
        if p.held <= 0:
            for r in legs:
                if r.status in ("open", "sending") and self._cancel(p, r).status in ("open", "sending"):
                    return  # nothing may be left at FYERS that could still sell: looked at again
            legs = [r for r in self._rows(p) if r.leg != "entry"]
            if (extra := sum(r.filled for r in legs) - p.bought) > 0:
                plans.move(p.id, "FAILED", f"{extra} shares too many were sold, by you and by this app")  # type: ignore[arg-type]
                tell(f"{p.symbol}: ACT NOW in FYERS", f"You and this app sold at the same moment: {extra} shares too many. Look at the position there.", "error")
                return
            self._done(p, legs, now)
            return
        if p.exit_by and p.mode != "paper" and now.date() > p.day:
            why = "an intraday position from an earlier day: FYERS will have closed it. Enter nothing, look at it there"
            plans.move(p.id, "FAILED", why)  # type: ignore[arg-type]
            tell(f"{p.symbol}: ACT NOW in FYERS", f"{why}. {p.held} shares may still be held, and this app no longer watches them.", "error")
            return
        exits = [r for r in legs if r.leg == "exit"]
        waiting = next((r for r in exits if r.status in ("open", "sending")), None)
        if waiting:
            age = now.timestamp() - waiting.at
            if waiting.status == "sending" and age > UNKNOWN_WAIT:
                raise BrokerTimeout("it is not known whether FYERS took the sell order")
            elif waiting.status == "open" and age > EXIT_WAIT:
                self._cancel(p, waiting)  # the next look sells what is left at a lower limit
            return
        q = self._quotes.get(p.ticker)
        if not self._restated(p, q, now):
            return
        if q is None:
            if p.mode != "paper":  # the price is not known here, but FYERS can hold the stop
                self._stop(p, now)
            return
        if p.trail and q.price >= p.target and p.entry_price and (p.stop_now or 0) < p.entry_price:
            p.stop_now = p.entry_price
            plans.put(p.id, stop_now=p.stop_now)  # type: ignore[arg-type]
            risk.note(f"{p.symbol}: target 1 reached, the stop is now the entry, ₹{p.stop_now:,.2f}", "TRAIL")
        why = triggers.leave(p, now, q.price, self._sessions(p, now))
        if why:
            if p.close_asked and p.paper_id and (paper := plans.get(p.paper_id)).status == "CLOSED":
                why = f"with its paper trade ({paper.reason.partition(':')[0]})"
            if len(exits) >= TRIES and all(r.status == "rejected" for r in exits[-TRIES:]) and now.timestamp() - exits[-1].at < TRY_AGAIN:
                if q.price > (p.stop_now or p.stop):
                    self._stop(p, now)  # protected while it waits; a stop above the price would be refused as well
                raise BrokerError(f"the sell order is rejected: {exits[-1].message}. {p.held} shares are still held, and it is tried again every minute")
            stop = next((r for r in legs if r.leg == "stop" and r.status in ("open", "sending")), None)
            if stop and self._cancel(p, stop).status not in ("cancelled", "rejected"):
                return  # it filled first: the next look finds that
            if stop and self._row(stop.key).filled:  # type: ignore[union-attr]
                return  # a part was sold: count again
            # Near the lower circuit 1% below is outside the day's range and is rejected; the price itself never is.
            limit = q.price * (AT_PRICE if exits and exits[-1].status == "rejected" else 1 - EXIT_BUFFER_PCT / 100)
            self._send(p, "exit", Order(f"TB{p.id}X{len(exits) + 1}", p.ticker, "sell", p.held, limit, p.exit_by is not None), now, why)
            fresh = self._row(f"TB{p.id}X{len(exits) + 1}")
            if fresh and fresh.status == "filled":
                self._position(p, now)
            return
        self._stop(p, now)

    def _outside(self, p: TradePlan, legs: list[PlanOrder], now: datetime) -> list[PlanOrder]:
        """What was sold of this position in FYERS and not by this app: by the owner on the phone, or by FYERS
        at the end of an intraday day. Written down as a sale, so that it is never sold a second time.
        shortcut: shares of the same company the owner held besides count as these, until FYERS tells lots apart."""
        first, today = datetime.fromtimestamp(p.opened_at or 0, IST).date(), now.date()
        if self._book is None:
            self._book = self._ask(p.mode, lambda b: b.orders())
        found = list(self._book)
        if first < today and (p.id, today) not in self._read_past:
            found += self._ask(p.mode, lambda b: b.orders(first, today - timedelta(days=1)))
        with session() as s:
            ours = {x for r in s.exec(select(PlanOrder).where(PlanOrder.mode != "paper", PlanOrder.leg != "outside")).all() for x in (r.key, r.broker_id) if x}
        have = {r.broker_id: r for r in legs if r.leg == "outside"}
        for o in found:
            if "error" in o:
                if o["symbol"].partition(":")[2].rsplit("-", 1)[0] in ("", p.symbol):
                    raise BrokerError(f"an order of it in FYERS cannot be read: {o['error']}")
                continue
            c, known = fyers.contract(o["symbol"]), o["exchange_id"] or o["id"]  # the history may number an order anew, the exchange does not
            if (o["side"] == "sell" and o["filled"] and o["at"] >= (p.opened_at or 0) and not {o["id"], o["tag"]} & ours
                    and c.kind == "share" and c.name == p.symbol and ("INTRA" in o["product"].upper()) == (p.exit_by is not None)):
                if not o["price"]:
                    raise BrokerError("it was sold in FYERS, which does not say at what price")
                left = p.bought - sum(r.filled for r in legs if r.leg != "outside") - sum(r.filled for r in have.values() if r.broker_id != known)
                if (sold := min(int(o["filled"]), left)) > 0:
                    have[known] = PlanOrder(key=f"TB{p.id}M{known}", plan_id=p.id or 0, leg="outside", mode=p.mode, side="sell", qty=sold, limit=0, at=o["at"],
                                              status="filled", broker_id=known, filled=sold, price=o["price"], message="closed in FYERS, not by this app")
        with session() as s:
            for r in have.values():
                s.merge(r)
            s.commit()
        self._read_past.add((p.id, today))
        return [r for r in self._rows(p) if r.leg != "entry"]

    def _restated(self, p: TradePlan, q: Quote | None, now: datetime) -> bool:
        """After a split or a bonus the same money is in more shares at a lower price: the plan is put in today's
        shares before the price is compared with its stop. False while that waits for a price."""
        first, today, key = datetime.fromtimestamp(p.opened_at or now.timestamp(), IST).date(), now.date(), f"restated:{p.id}"
        if first >= today or (p.id, today) in self._whole:
            return True
        found = prices.actions_since(p.symbol, date.fromisoformat(kv_get(key) or first.isoformat()), today)
        if found and q is None:
            return False
        if found:
            factor, changes = math.prod(map(prices.stated_factor, found)), {}
            if factor != 1:
                # Bonus shares reach the account days later: the real trade goes on with those that can be sold.
                later = [x for x in found if p.mode != "paper" and "bonus" in x.lower()]
                count = factor / math.prod(map(prices.stated_factor, later))
                sold, held = p.bought - p.held, max(1, int(p.held / count + 1e-6))
                changes = {k: round(v * factor, 2) for k in ("low", "high", "level", "stop", "target", "target2", "stop_now") if (v := getattr(p, k)) is not None}
                changes |= {"held": held, "bought": sold + held, "qty": max(1, int(p.qty / count + 1e-6)),
                            "entry_price": (p.entry_price or 0) * (sold + held * factor) / (sold + held)}
                text = f"now {held} shares, stop ₹{changes.get('stop_now', changes['stop']):,.2f}, target ₹{changes['target']:,.2f}"
                if later:
                    text += ". The bonus shares are not part of this trade: deal with them yourself, after it has ended"
            else:
                text = "the price may fall by itself today and the app cannot tell by how much: check the stop now"
            with session() as s:  # in one step: a restart must not do it twice
                plan = s.get(TradePlan, p.id)
                for k, v in changes.items():
                    setattr(plan, k, v)
                    setattr(p, k, v)
                s.add(plan)
                s.add(PlanEvent(plan_id=p.id, at=time.time(), status="SPLIT", reason=f"{'; '.join(found)}: {text}"[:500]))
                s.merge(KV(key=key, value=today.isoformat()))
                s.commit()
            tell(f"{p.symbol}: {'; '.join(found)}", text, "warning")
        self._whole.add((p.id, today))
        return True

    def _stop(self, p: TradePlan, now: datetime) -> None:
        """Keep one stop order with the broker for all that is held, at today's stop. It lasts a day."""
        stops = [r for r in self._rows(p) if r.leg == "stop"]
        last = stops[-1] if stops else None
        today = [r for r in stops if datetime.fromtimestamp(r.at, IST).date() == now.date()]
        if last and last in today and last.status in ("open", "sending"):
            if last.trigger == round(p.stop_now or 0, 2) and last.qty - last.filled == p.held:
                return
            gone = self._cancel(p, last)
            if gone.status != "cancelled" or gone.filled != last.filled:
                return  # more of it was sold meanwhile: the next look counts again
        if sum(r.status == "rejected" for r in today) >= TRIES:
            return  # told already; the price is still watched here, and sold at the stop
        key = f"TB{p.id}S{len(stops) + 1}"
        self._send(p, "stop", Order(key, p.ticker, "sell", p.held, 0, p.exit_by is not None, round(p.stop_now or p.stop, 2)), now)
        row = self._row(key)
        if row and row.status == "rejected":
            tell(f"{p.symbol}: NO STOP AT FYERS", f"The stop order was rejected: {row.message}. This app sells at the stop itself, but only while it runs.", "error")

    def _done(self, p: TradePlan, legs: list[PlanOrder], now: datetime) -> None:
        sales = [r for r in legs if r.filled]
        value = sum(r.filled * (r.price or 0) for r in sales)
        bought = p.bought * (p.entry_price or 0)
        charges = costs.charges(bought, value, p.exit_by is not None)
        why = "stop" if sales[-1].leg == "stop" else sales[-1].message or "sold"
        pnl = value - bought - charges
        if plans.move(p.id, "CLOSED", f"{why}: sold at ₹{value / p.bought:,.2f}", exit_price=value / p.bought, charges=charges, pnl=pnl, held=0, closed_at=now.timestamp()):  # type: ignore[arg-type]
            tell(f"{p.symbol} sold", f"{why}, at ₹{value / p.bought:,.2f} ({p.mode}). {'Profit' if pnl > 0 else 'Loss'} ₹{abs(pnl):,.0f} after charges.")
            if p.mode == "paper":
                plans.end_copy(p.id)  # type: ignore[arg-type]

    @staticmethod
    def _sessions(p: TradePlan, now: datetime) -> int:
        """Sessions held, the day it was bought and today included."""
        return calendar.sessions(datetime.fromtimestamp(p.opened_at or now.timestamp(), IST).date(), now.date())

    # -- orders --------------------------------------------------------------------------------------------

    def _price(self, symbol: str) -> float:
        if q := self._quotes.get(symbol):
            return q.price
        raise BrokerTimeout("no live price")

    @staticmethod
    def _row(key: str) -> PlanOrder | None:
        with session() as s:
            return s.get(PlanOrder, key)

    @staticmethod
    def _rows(p: TradePlan) -> list[PlanOrder]:
        with session() as s:
            return list(s.exec(select(PlanOrder).where(PlanOrder.plan_id == p.id).order_by(col(PlanOrder.at), func.length(PlanOrder.key), col(PlanOrder.key))).all())

    def _ask(self, mode: str, what: Callable[[Any], Any]) -> Any:  # a real broker lists its orders too
        b = broker(mode, self._price)
        if isinstance(b, fyers.Fyers):
            with b:
                return what(b)
        return what(b)

    @staticmethod
    def _keep(row: PlanOrder, state: State) -> PlanOrder:
        with session() as s:
            mine = s.get(PlanOrder, row.key)
            assert mine is not None
            mine.status, mine.filled, mine.price = state.status, state.filled, state.price
            mine.broker_id, mine.message = state.broker_id or mine.broker_id, state.message or mine.message
            s.add(mine)
            s.commit()
        return mine

    def _send(self, p: TradePlan, leg: str, o: Order, now: datetime, why: str = "") -> None:
        """Write it down, then send it. A key that is there already was sent: it is left alone."""
        row = PlanOrder(key=o.key, plan_id=p.id or 0, leg=leg, mode=p.mode, side=o.side, qty=o.qty, limit=round(o.limit, 2), trigger=o.stop, at=now.timestamp(), status="sending", message=why)
        try:
            with session() as s:
                s.add(row)
                s.commit()
        except IntegrityError:
            log.error("order_key_used_before key=%s", o.key)
            return
        try:
            state = self._ask(p.mode, lambda b: b.place(o))
        except BrokerTimeout:
            return  # nobody knows: it stays "sending", and is looked up
        except BrokerError as exc:
            account.heard(exc)
            # Too many requests, or the login is gone: the order never got as far as being judged. A sale is simply sent again.
            turned_away = isinstance(exc, (fyers.RateLimited, fyers.NotConnected)) and leg != "entry"
            state = State("cancelled" if turned_away else "rejected", message=str(exc))
        if state:
            self._keep(row, state)
        risk.note(f"{p.symbol}: {leg} order {o.key}, {o.side} {o.qty}, {state.status if state else 'unknown'}", "ORDER")

    def _order(self, p: TradePlan, r: PlanOrder) -> Order:
        return Order(r.key, p.ticker, r.side, r.qty, r.limit, p.exit_by is not None, r.trigger)

    def _refresh(self, p: TradePlan, r: PlanOrder, now: datetime) -> PlanOrder:
        if r.status not in ("open", "sending"):
            return r
        day = datetime.fromtimestamp(r.at, IST).date()
        if day < now.date():
            # FYERS' order book is of today only. It may have filled while nothing was looking: never assumed.
            ended = self._ask(p.mode, lambda b: b.past(self._order(p, r), r.broker_id, day)) if p.mode == "paper" or r.broker_id else None
            if ended is None or ended.status == "open":
                raise BrokerTimeout(f"it is not known how the {r.leg} order of {day:%d %b} ended: look in FYERS")
            return self._keep(r, ended)
        try:
            state = self._ask(p.mode, lambda b: b.look(self._order(p, r), r.broker_id))
        except BrokerTimeout:
            return r
        if state is None and now.timestamp() - r.at > UNKNOWN_WAIT:
            state = State("rejected", r.filled, r.price, message="FYERS never had this order")
        return self._keep(r, state) if state else r

    def _cancel(self, p: TradePlan, r: PlanOrder) -> PlanOrder:
        return self._keep(r, self._ask(p.mode, lambda b: b.cancel(self._order(p, r), r.broker_id)) or State(r.status))


def kv_once(key: str, now: datetime) -> bool:
    if kv_get(key) == now.date().isoformat():
        return False
    kv_set(key, now.date().isoformat())
    return True


def main() -> None:
    cfg = get_config()
    logging.basicConfig(level=cfg.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    with Path(f"{cfg.db_path}.trader.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("another trader is running on this database: there may be only one") from None
        init_db(cfg.db_path)
        logstore.install()
        trader = Trader()
        threading.Thread(target=watch.loop, args=(trader.feed,), daemon=True).start()  # apart: it must not delay a sale
        log.info("trader_started mode=%s", settings.load().mode)
        while True:
            started = time.monotonic()
            try:
                trader.tick(datetime.now(IST))
            except Exception:
                log.exception("trader_tick_failed")  # the next look starts from the database again
            time.sleep(max(0.5, EVERY - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
