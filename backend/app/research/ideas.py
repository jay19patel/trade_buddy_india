"""The next trading day's ideas: what each strategy says of the Nifty 500 tonight, what the rules leave of
it, and how large, how likely and how costly each one is for the owner's capital."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from sqlmodel import col, delete, select

from app import settings
from app.backtest import costs, engine
from app.core.db import kv_get, kv_set, session
from app.core.models import BoardMeeting, CashFlow, Idea, IndexDay, IndexMember, Metric
from app.market import calendar
from app.nse import datasets
from app.nse.sync import last_trading_day
from app.nse.validate import UNIVERSE
from app.research import mood, prices, views
from app.research.compute import BENCHMARK, HISTORY_DAYS
from app.research.screens import percentiles
from app.settings import Settings
from app.strategies.base import Context, Decision
from app.strategies.registry import classes

LEAST_REWARD = 1.5  # times the risk
KEEP = 15  # ideas a strategy
Scored = tuple[Metric, float | None]
# Each horizon's own score: a stock's rank on each, averaged, 0 to 100. Higher is better.
FACTORS: dict[str, list[Callable[[Metric], float | None]]] = {
    "intraday": [lambda m: m.volume_ratio, lambda m: m.turnover_cr, lambda m: m.atr_pct, lambda m: m.change_1d],
    "swing": [lambda m: m.rs, lambda m: m.deliv_ratio, lambda m: m.volume_ratio, lambda m: m.from_high],
    "long_term": [lambda m: m.rs, lambda m: m.ret_1y, lambda m: None if m.vol_1y is None else -m.vol_1y, lambda m: m.max_dd],
}


def size(s: Settings, high: float, stop: float) -> int:
    """Shares: the fewer of what the risk allows and what one position's share of the capital buys."""
    if high <= stop:
        return 0
    return math.floor(min(s.capital * s.trade_risk_pct / 100 / (high - stop), s.capital / s.max_positions / high))


def outcome(entry: float, exit: float, qty: int, intraday: bool) -> tuple[float, float]:
    """(rupees after costs, the costs)."""
    cost = costs.round_trip(entry, exit, qty, intraday)
    return (exit - entry) * qty - cost, cost


def refuse(m: Metric, d: Decision, results: date | None, until: date, s: Settings) -> str:
    """Why an idea is not one for the owner, or ""."""
    if d.entry is None or d.stop is None or d.target is None or d.high is None:
        return "no stop or target"
    if (m.turnover_cr or 0) < s.min_turnover_cr:
        return "too little traded"
    if m.surveillance:
        return "under surveillance or F&O ban"
    if results and results <= until:
        return "results due while it is held"
    if (d.target - d.entry) / (d.entry - d.stop) < LEAST_REWARD - 1e-9:
        return "reward below 1.5 times the risk"
    if not (qty := size(s, d.high, d.stop)):
        return "one share is more than a trade may use"
    if outcome(d.entry, d.target, qty, False)[0] <= 0:
        return "costs eat the profit"
    return ""


def market_mood(day: date, most: int) -> dict[str, Any]:
    since = day - timedelta(days=HISTORY_DAYS)
    with session() as s:
        def closes(name: str) -> list[float]:
            return list(s.exec(select(IndexDay.close).where(IndexDay.name == name, IndexDay.day >= since, IndexDay.day <= day).order_by(col(IndexDay.day))).all())
        nifty, vix = closes(BENCHMARK), closes("India VIX")
        flows = {f.who: f.net_cr for f in s.exec(select(CashFlow).where(CashFlow.day == day)).all()}
        stocks = s.exec(select(Metric.close, Metric.sma50).where(Metric.kind == "stock", col(Metric.sma50).is_not(None))).all()
    above = 100 * sum(c > a for c, a in stocks) / len(stocks) if stocks else None  # type: ignore[operator]
    return mood.read(nifty, above, vix, flows, most)


def build() -> str:
    """Tonight's ideas, in place of any made from the same day's data before."""
    day = last_trading_day()
    if day is None:
        return "no ideas: no market data yet"
    s_, for_day = settings.load(), calendar.next_trading_day(day)
    now = market_mood(day, s_.max_positions)
    records = engine.stats()
    sector_scores = {r["name"]: r["score"] for r in views.sectors()["rows"]}
    mine: dict[str, list[float]] = defaultdict(list)
    with session() as s:
        universe = select(IndexMember.symbol).where(IndexMember.index_name == UNIVERSE)
        metrics = {m.symbol: m for m in s.exec(select(Metric).where(Metric.day == day, Metric.kind == "stock", col(Metric.symbol).in_(universe))).all()}
        for x in s.exec(select(IndexMember).where(col(IndexMember.index_name).in_(tuple(datasets.SECTOR_FILES)))).all():
            if sector_scores.get(x.index_name) is not None:
                mine[x.symbol].append(sector_scores[x.index_name])
        results: dict[str, date] = {}
        for b in s.exec(select(BoardMeeting).where(BoardMeeting.day >= for_day, col(BoardMeeting.purpose).icontains("result")).order_by(col(BoardMeeting.day).desc())).all():
            results[b.symbol] = b.day
    bars = prices.load(day - timedelta(days=HISTORY_DAYS), metrics)
    ideas: list[Idea] = []
    refused: Counter[str] = Counter()
    for name, cls in classes().items():
        strategy, record, intraday = cls(), records[name], cls.horizon == "intraday"
        until = for_day if intraday else for_day + timedelta(days=math.ceil(cls.hold * 1.5))
        passed: list[tuple[Metric, Decision]] = []
        for symbol, m in metrics.items():
            d = strategy.decide(Context(symbol, bars[symbol]))
            if d.side != "buy":
                continue
            # A long-term idea is held through results: only the shorter ones avoid them.
            why = refuse(m, d, None if cls.horizon == "long_term" else results.get(symbol), until, s_)
            if why:
                refused[why] += 1
            else:
                passed.append((m, d))
        columns = []
        for factor in [*FACTORS[cls.horizon], lambda m: sum(v) / len(v) if (v := mine.get(m.symbol)) else None]:
            values = [factor(m) for m, _ in passed]
            least = min((v for v in values if v is not None), default=0.0)
            columns.append(percentiles([least if v is None else v for v in values]))  # a missing number ranks last
        made = []
        for i, (m, d) in enumerate(passed):
            qty = size(s_, d.high, d.stop)  # type: ignore[arg-type]
            profit, cost = outcome(d.entry, d.target, qty, intraday)  # type: ignore[arg-type]
            loss, _ = outcome(d.entry, d.stop, qty, intraday)  # type: ignore[arg-type]
            made.append(Idea(
                day=day, for_day=for_day, horizon=cls.horizon, strategy=name, symbol=m.symbol, name=m.name, sector=m.industry,
                score=round(sum(c[i] for c in columns) / len(columns), 1), close=m.close,
                **{k: round(getattr(d, k), 2) for k in ("entry", "low", "high", "stop", "target", "target2")},
                qty=qty, hold=cls.hold, profit=round(profit), loss=round(loss), costs=round(cost), past_trades=record["held_out"]["trades"],
                win_rate=record["held_out"]["win_rate"] if record["enough"] else None, tested=record["tested"],
                expected=None if (e := engine.expected(record, (d.entry - d.stop) * qty, cost)) is None else round(e),  # type: ignore[operator]
                reasons=list(d.reasons), risk=d.risk, invalid=d.invalid,
            ))
        ideas += sorted(made, key=lambda x: -x.score)[:KEEP]
    with session() as s:
        s.exec(delete(Idea).where(Idea.day == day))  # type: ignore[arg-type]
        s.add_all(ideas)
        s.commit()
    kv_set("ideas", {"day": day.isoformat(), "for_day": for_day.isoformat(), "mood": now, "refused": dict(refused.most_common())})
    return f"{len(ideas)} ideas for {for_day:%d %b}"


def latest() -> dict[str, Any]:
    about = kv_get("ideas")
    if not about:
        return {"day": None, "for_day": None, "mood": None, "refused": {}, "stale": True, "ideas": [], "strategies": []}
    with session() as s:
        rows = s.exec(select(Idea).where(Idea.day == date.fromisoformat(about["day"])).order_by(col(Idea.score).desc())).all()
    return about | {"stale": about["for_day"] < calendar.today().isoformat(), "ideas": [r.model_dump() for r in rows], "strategies": list(engine.stats().values())}
