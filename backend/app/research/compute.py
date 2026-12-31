"""Rebuild the `Metric` table from the stored days. Runs after every sync; a full rebuild takes seconds,
so nothing is updated in place."""

from __future__ import annotations

import itertools
import statistics
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta

from sqlmodel import delete, select

from app.core.db import session
from app.core.models import FnoDay, IndexDay, Metric, Security
from app.market.indicators import TRADING_DAYS, atr, realised_vol, rsi
from app.nse.sync import last_trading_day
from app.research import prices, screens
from app.research.prices import Bar

HISTORY_DAYS = 400  # calendar days: a year of sessions and the one before it
WINDOWS = {"ret_1w": 5, "ret_1m": 21, "ret_3m": 63, "ret_6m": 126, "ret_1y": TRADING_DAYS}
MIN_STATS = 60  # sessions before a volatility, a beta or a drawdown is worth stating
BENCHMARK = "Nifty 50"


def change(now: float, then: float) -> float | None:
    return round(100 * (now / then - 1), 2) if then else None


def drawdown(closes: Sequence[float]) -> float:
    """The worst fall from a peak, in percent, 0 or below."""
    peak, worst = closes[0], 0.0
    for c in closes:
        peak = max(peak, c)
        worst = min(worst, c / peak - 1)
    return round(100 * worst, 2)


def beta(bars: list[Bar], index: dict[date, float]) -> float | None:
    """Daily returns regressed on the index's, over the days both have."""
    common = [(b.close, index[b.day]) for b in bars if b.day in index]
    if len(common) <= MIN_STATS:
        return None
    xs = [b[1] / a[1] - 1 for a, b in itertools.pairwise(common)]
    ys = [b[0] / a[0] - 1 for a, b in itertools.pairwise(common)]
    return round(statistics.linear_regression(xs, ys).slope, 2)


def _ratio(values: Sequence[float | None]) -> float | None:
    """The last value over the average of the 20 before it."""
    before = [v for v in values[-21:-1] if v is not None]
    if len(before) < 20 or values[-1] is None or not (average := sum(before) / len(before)):
        return None
    return round(values[-1] / average, 2)


def measure(sec: Security, bars: list[Bar], index: dict[date, float]) -> Metric:
    closes, last = [b.close for b in bars], bars[-1]
    year = bars[-TRADING_DAYS:]

    def sma(n: int) -> float | None:
        return round(sum(closes[-n:]) / n, 2) if len(closes) >= n else None

    ranges = atr([b.high for b in bars], [b.low for b in bars], closes)
    strength = rsi(closes)
    enough = len(year) >= MIN_STATS
    vol = realised_vol([b.close for b in year]) if enough else None
    return Metric(
        symbol=sec.symbol, day=last.day, kind=sec.kind, name=sec.name, industry=sec.industry, underlying=sec.underlying, asset_class=sec.asset_class,
        close=round(last.close, 2), change_1d=change(last.close, closes[-2]) if len(closes) > 1 else None,
        **{name: change(last.close, closes[-n - 1]) if len(closes) > n else None for name, n in WINDOWS.items()},
        sma20=sma(20), sma50=sma(50), sma200=sma(200), rsi=round(strength[-1], 1) if strength else None,
        atr_pct=round(100 * ranges[-1] / last.close, 2) if ranges and last.close else None,
        vol_1y=round(100 * vol, 1) if vol else None, max_dd=drawdown([b.close for b in year]) if enough else None, beta=beta(year, index),
        from_high=change(last.close, max(b.high for b in year)) if len(closes) > TRADING_DAYS // 2 else None,
        from_high_20d=change(last.close, max(b.high for b in bars[-20:])) if len(bars) >= 20 else None,
        volume_ratio=_ratio([b.volume for b in bars]), deliv_pct=last.deliv_pct, deliv_ratio=_ratio([b.deliv_pct for b in bars]),
        turnover_cr=round(statistics.median(b.turnover_cr for b in bars[-20:]), 2),
        pe=sec.pe, mcap_cr=sec.mcap_cr, surveillance=", ".join(x for x in (sec.surveillance, "F&O ban" if sec.fno_ban else "") if x),
    )


def compare(metrics: list[Metric]) -> None:
    """The numbers that need every other stock: relative strength, and P/E against the industry."""
    stocks = [m for m in metrics if m.kind == "stock"]
    ranked = [m for m in stocks if m.ret_3m is not None and m.ret_6m is not None]
    for m, p in zip(ranked, screens.percentiles([m.ret_3m + m.ret_6m for m in ranked]), strict=True):  # type: ignore[operator]
        m.rs = round(p, 1)
    groups: dict[str, list[float]] = defaultdict(list)
    for m in stocks:
        if m.industry and m.pe and m.pe > 0:
            groups[m.industry].append(m.pe)
    medians = {k: statistics.median(v) for k, v in groups.items() if len(v) >= 5}
    for m in stocks:
        if m.pe and m.pe > 0 and m.industry in medians:
            m.pe_rel = round(m.pe / medians[m.industry], 2)


def rebuild() -> str:
    day = last_trading_day()
    if day is None:
        return "no market data yet"
    since = day - timedelta(days=HISTORY_DAYS)
    bars = prices.load(since)
    with session() as s:
        securities = {x.symbol: x for x in s.exec(select(Security)).all()}
        index = {x.day: x.close for x in s.exec(select(IndexDay).where(IndexDay.name == BENCHMARK, IndexDay.day >= since)).all()}
        in_fno = set(s.exec(select(FnoDay.symbol).where(FnoDay.day == s.exec(select(FnoDay.day).order_by(FnoDay.day.desc()).limit(1)).first())).all())  # type: ignore[attr-defined]
    # Only what traded on the last day and is still listed: a suspended stock's numbers are old.
    metrics = [measure(securities[k], b, index) for k, b in bars.items() if k in securities and b[-1].day == day]
    for m in metrics:
        m.fno = m.symbol in in_fno
    compare(metrics)
    screens.score(metrics)
    with session() as s:
        s.exec(delete(Metric))
        s.add_all(metrics)
        s.commit()
    return f"{len(metrics)} securities measured for {day}"
