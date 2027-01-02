"""A strategy's rules replayed on stored daily prices: what each past evening would have said, and what
came of it. `decide()` is handed only the days up to that evening. Every stock that traded is replayed,
the since delisted too, so the survivors do not flatter the result.

What it cannot know: past surveillance lists and results dates, so those two filters are not in it.
"""

from __future__ import annotations

import statistics
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Any

from sqlmodel import delete, func, select

from app import settings
from app.backtest import costs
from app.core.db import kv_get, kv_set, session
from app.core.models import BacktestTrade, EquityDay, Security
from app.nse.sync import last_trading_day
from app.research import prices
from app.research.prices import Bar
from app.strategies.base import Context, Decision, Strategy
from app.strategies.registry import classes

WINDOW = 260  # bars a strategy is shown
WARM_UP = 60
HELD_OUT = 0.3  # the last part of the period: what the odds are read from
ENOUGH = 30  # trades
BATCH = 200  # stocks in memory at a time


def follow(bars: Sequence[Bar], i: int, d: Decision, hold: int) -> tuple[int, float, float, str] | None:
    """The trade decided on the evening of bar `i`: (bar it ended on, entry, exit, why). None: not entered.
    A day that touched both the stop and the target counts as the stop."""
    opened = bars[i + 1].open
    if d.low is None or d.high is None or d.stop is None or d.target is None or not d.low <= opened <= d.high:
        return None
    last = min(i + hold, len(bars) - 1)
    for j in range(i + 1, last + 1):
        b = bars[j]
        if b.low <= d.stop:
            return j, opened, min(d.stop, b.open), "stop"
        if b.high >= d.target:
            return j, opened, max(d.target, b.open), "target"
    return last, opened, bars[last].close, "time" if last == i + hold else "ended"


def replay(strategy: Strategy, symbol: str, bars: list[Bar], market_end: date, least_cr: float) -> list[dict[str, Any]]:
    out, i = [], WARM_UP
    while i < len(bars) - 1:
        if i + strategy.hold >= len(bars) and bars[-1].day >= market_end:
            break  # its end is not known yet: counting only the ones already stopped out would be unfair
        if bars[i].turnover_cr < least_cr / 2 or statistics.median(b.turnover_cr for b in bars[i - 19:i + 1]) < least_cr:
            i += 1
            continue
        d = strategy.decide(Context(symbol, bars[max(0, i + 1 - WINDOW):i + 1]))
        ended = follow(bars, i, d, strategy.hold) if d.side else None
        if ended is None:
            i += 1
            continue
        j, entry, exit, why = ended
        out.append({
            "strategy": strategy.name, "version": strategy.version, "symbol": symbol, "day": bars[i].day,
            "entry": entry, "stop": d.stop, "exit": exit, "exit_day": bars[j].day, "reason": why,
        })
        i = j  # one position in a stock at a time
    return out


def save(name: str, rows: list[dict[str, Any]], note: str = "") -> None:
    """Replace a strategy's past trades, the last part of the period marked as held out."""
    if rows:
        first, last = min(r["day"] for r in rows), max(r["day"] for r in rows)
        cut = first + timedelta(days=round((last - first).days * (1 - HELD_OUT)))
        for r in rows:
            r["held_out"] = r["day"] > cut
    with session() as s:
        s.exec(delete(BacktestTrade).where(BacktestTrade.strategy == name))  # type: ignore[arg-type]
        s.add_all(BacktestTrade(**r) for r in rows)
        s.commit()
    kv_set("backtest", (kv_get("backtest") or {}) | {name: {"at": last_trading_day().isoformat() if last_trading_day() else None, "note": note}})


def run(progress: Callable[[str], None] = lambda _: None) -> str:
    """Every strategy that holds overnight. An intraday one needs intraday candles: `brokers.fyers_data`."""
    end = last_trading_day()
    if end is None:
        return "no market data yet"
    with session() as s:
        first = s.exec(select(func.min(EquityDay.day))).one()
        etfs = set(s.exec(select(Security.symbol).where(Security.kind == "etf")).all())
        # Only what was ever traded enough is worth loading.
        names = [x for x in s.exec(select(EquityDay.symbol).where(EquityDay.turnover_cr >= settings.load().min_turnover_cr).distinct()).all() if x not in etfs]
    strategies = [c() for c in classes().values() if c.horizon != "intraday"]
    found: dict[str, list[dict[str, Any]]] = {x.name: [] for x in strategies}
    least = settings.load().min_turnover_cr
    for at in range(0, len(names), BATCH):
        for symbol, bars in prices.load(first, names[at:at + BATCH]).items():
            for x in strategies:
                found[x.name] += replay(x, symbol, bars, end, least)
        progress(f"{min(at + BATCH, len(names))} of {len(names)} stocks")
    for name, rows in found.items():
        save(name, rows)
    return ", ".join(f"{len(rows)} past trades of {name}" for name, rows in found.items())


# -- what the past says ------------------------------------------------------------------------------------


def _sum_up(trades: Sequence[BacktestTrade], intraday: bool, stake: float) -> dict[str, Any]:
    """In multiples of what was risked (R), so one stock's trades compare with another's."""
    trades = [t for t in trades if t.entry > t.stop]
    rs = [(t.exit - t.entry) / (t.entry - t.stop) for t in trades]
    net = [100 * (t.exit - t.entry) / t.entry - 100 * costs.round_trip(t.entry, t.exit, stake / t.entry, intraday) / stake for t in trades]
    # Won is what made money after costs, as the journal counts it.
    won, lost = [r for r, n in zip(rs, net, strict=True) if n > 0], [r for r, n in zip(rs, net, strict=True) if n <= 0]
    if not rs:
        return {"trades": 0, "win_rate": None, "avg_win_r": None, "avg_loss_r": None, "net_pct": None}
    return {
        "trades": len(rs), "win_rate": round(100 * len(won) / len(rs), 1), "avg_win_r": statistics.mean(won) if won else 0.0,
        "avg_loss_r": -statistics.mean(lost) if lost else 0.0, "net_pct": round(statistics.mean(net), 2),
    }


def stats() -> dict[str, dict[str, Any]]:
    """Each strategy's record: the whole period, and the held-out part its odds come from."""
    s_ = settings.load()
    stake = s_.capital / s_.max_positions
    about, out = kv_get("backtest") or {}, {}
    with session() as s:
        for name, cls in classes().items():
            trades = s.exec(select(BacktestTrade).where(BacktestTrade.strategy == name, BacktestTrade.version == cls.version).order_by(BacktestTrade.day)).all()
            held = _sum_up([t for t in trades if t.held_out], cls.horizon == "intraday", stake)
            out[name] = {
                "name": name, "label": cls.label, "summary": cls.summary, "horizon": cls.horizon, "tested": name in about, "note": about.get(name, {}).get("note", ""),
                "from": trades[0].day if trades else None, "to": trades[-1].day if trades else None,
                "all": _sum_up(trades, cls.horizon == "intraday", stake), "held_out": held, "enough": held["trades"] >= ENOUGH,
                # Weak: enough past trades, and they lost money after costs. No plan is drafted from it.
                "paused": held["trades"] >= ENOUGH and held["net_pct"] <= 0,
            }
    return out


def expected(record: dict[str, Any], risk: float, cost: float) -> float | None:
    """Rupees a trade makes on average: (win rate x average win) - (loss rate x average loss) - costs."""
    if not record["enough"]:
        return None
    h = record["held_out"]
    w = h["win_rate"] / 100
    return (w * h["avg_win_r"] - (1 - w) * h["avg_loss_r"]) * risk - cost
