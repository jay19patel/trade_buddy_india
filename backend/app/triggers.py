"""When a plan is entered, given up or left. Pure: the clock and the prices are handed in."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from app.core.models import TradePlan

NO_CANDLES = "not enough 5-minute candles yet"
GRACE = timedelta(minutes=5)  # a time trigger found later than this (the app was off) is not caught up
AVERAGE_OF = 20  # candles
LAST_EXIT = time(15, 0)  # of a position whose sessions are over


@dataclass(frozen=True)
class Quote:
    price: float
    open: float
    average: float | None = None  # the day's volume-weighted price


Candle = Sequence[float]  # start, open, high, low, close, volume; finished ones only, oldest first


def _clock(v: str) -> time:
    return time.fromisoformat(v)


def over(p: TradePlan, now: datetime) -> str:
    """Why it can no longer be entered, or ""; needs no price."""
    if now.date() > p.day:
        return "the day is over"
    if p.trigger == "time":
        return f"missed {p.at}: there was no live price, or the trader was not running" if now > datetime.combine(p.day, _clock(p.at), now.tzinfo) + GRACE else ""
    return f"not triggered by {p.until}" if now.time() > _clock(p.until) else ""


def enter(p: TradePlan, now: datetime, q: Quote, candles: Sequence[Candle] = (), index: Quote | None = None) -> tuple[str, str]:
    """("wait" | "enter" | "skip", why)."""
    if q.open > p.high:
        return "skip", f"gap up: opened at ₹{q.open:,.2f}, above the maximum entry ₹{p.high:,.2f}"
    if q.open <= p.stop:
        return "skip", f"gap down: opened at ₹{q.open:,.2f}, below the stop ₹{p.stop:,.2f}"
    if q.price <= p.stop:
        return "skip", f"fell to ₹{q.price:,.2f}, below the stop, before the entry"
    if p.trigger == "time":
        if now.time() < _clock(p.at):
            return "wait", f"waiting for {p.at}"
        if p.low <= q.price <= p.high:
            return "enter", f"{p.at}: ₹{q.price:,.2f} is inside the entry zone"
        return "skip", f"{p.at}: ₹{q.price:,.2f} is outside ₹{p.low:,.2f} to ₹{p.high:,.2f}"
    if now.time() < _clock(p.since):
        return "wait", f"watched from {p.since}"
    if p.level is None or q.price < p.level:
        return "wait", f"₹{q.price:,.2f}, below the level"
    if q.price > p.high:
        return "wait", f"₹{q.price:,.2f} is above the maximum entry: not chased"
    if p.trigger == "price":
        return "enter", f"₹{q.price:,.2f} crossed ₹{p.level:,.2f}"
    if len(candles) <= AVERAGE_OF:
        return "wait", NO_CANDLES
    last, usual = candles[-1], sum(c[5] for c in candles[-AVERAGE_OF - 1:-1]) / AVERAGE_OF
    if datetime.fromtimestamp(last[0], now.tzinfo) < datetime.combine(p.day, _clock(p.since), now.tzinfo):
        return "wait", "no finished candle since it is watched"
    if last[4] <= p.level:
        return "wait", "the last 5-minute candle did not close above the level"
    if last[5] <= p.volume_x * usual:
        return "wait", f"volume is {last[5] / usual if usual else 0:.1f}x of average, needs {p.volume_x:g}x"
    if p.with_index and (index is None or not index.average):
        return "wait", "no price for the NIFTY future"
    if p.with_index and index and index.average and index.price <= index.average:
        return "wait", "NIFTY future is below its VWAP"
    return "enter", f"a 5-minute candle closed at ₹{last[4]:,.2f}, above ₹{p.level:,.2f}, on {last[5] / usual if usual else 0:.1f}x volume"


def leave(p: TradePlan, now: datetime, price: float, sessions: int) -> str:
    """Why an open position is sold now, or "". `sessions` held, today's included."""
    if p.close_asked:
        return "you asked"
    if p.stop_now is not None and price <= p.stop_now:
        return "stop"
    if price >= (p.target2 if p.trail else p.target):
        return "target"
    if p.exit_by and (now.time() >= _clock(p.exit_by) or now.date() > p.day):
        return "time"
    if not p.exit_by and (sessions > p.hold or (sessions == p.hold and now.time() >= LAST_EXIT)):
        return "time"
    return ""
