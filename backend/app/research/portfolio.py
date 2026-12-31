"""How a set of holdings moves together: the case for or against holding them at once."""

from __future__ import annotations

import itertools
import math
import statistics
from datetime import timedelta
from typing import Any

from sqlmodel import col, select

from app.core.db import session
from app.core.models import Metric
from app.errors import NotFound, Refused
from app.market.indicators import TRADING_DAYS
from app.nse.sync import last_trading_day
from app.research import prices
from app.research.compute import HISTORY_DAYS, MIN_STATS, drawdown

HIGH_CORRELATION = 0.8


def _mix(returns: list[list[float]], weights: list[float]) -> dict[str, float]:
    """A mix brought back to its weights every day, over the period."""
    daily = [sum(w * r for w, r in zip(weights, day, strict=True)) for day in zip(*returns, strict=True)]
    value = list(itertools.accumulate(daily, lambda v, r: v * (1 + r), initial=1.0))
    return {
        "volatility": round(100 * statistics.stdev(daily) * math.sqrt(TRADING_DAYS), 1),
        "return": round(100 * (value[-1] - 1), 1), "max_dd": drawdown(value),
    }


def analyse(symbols: list[str]) -> dict[str, Any]:
    symbols = list(dict.fromkeys(symbols))
    day = last_trading_day()
    if day is None:
        raise Refused("no market data yet: run the first download on the System page")
    bars = prices.load(day - timedelta(days=HISTORY_DAYS), symbols)
    if missing := [s for s in symbols if s not in bars]:
        raise NotFound(f"no prices for {', '.join(missing)}")
    common = sorted(set.intersection(*({b.day for b in bars[s]} for s in symbols)))[-TRADING_DAYS - 1:]
    if len(common) <= MIN_STATS:
        raise Refused(f"these have only {len(common)} days in common; at least {MIN_STATS + 1} are needed to compare them")
    closes = {s: {b.day: b.close for b in bars[s]} for s in symbols}
    returns = [[closes[s][b] / closes[s][a] - 1 for a, b in itertools.pairwise(common)] for s in symbols]
    vols = [statistics.stdev(r) for r in returns]
    if flat := [s for s, v in zip(symbols, vols, strict=True) if v == 0]:
        raise Refused(f"{', '.join(flat)} did not move at all in the period: nothing to compare")
    corr = [[1.0 if i == j else round(statistics.correlation(a, b), 2) for j, b in enumerate(returns)] for i, a in enumerate(returns)]
    equal = [1 / len(symbols)] * len(symbols)
    inverse = [1 / v / sum(1 / x for x in vols) for v in vols]
    with session() as s:
        info = {m.symbol: m for m in s.exec(select(Metric).where(col(Metric.symbol).in_(symbols))).all()}
    pairs = [
        {"a": symbols[i], "b": symbols[j], "correlation": corr[i][j]}
        for i, j in itertools.combinations(range(len(symbols)), 2) if corr[i][j] >= HIGH_CORRELATION
    ]
    return {
        "from": common[0], "to": common[-1], "sessions": len(common) - 1,
        "holdings": [
            {
                "symbol": s, "name": m.name if (m := info.get(s)) else "", "kind": m.kind if m else "",
                "group": (m.industry or m.underlying) if m else "",
                "volatility": round(100 * v * math.sqrt(TRADING_DAYS), 1), "return": round(100 * (closes[s][common[-1]] / closes[s][common[0]] - 1), 1),
                "equal_weight": round(100 * e, 1), "risk_weight": round(100 * w, 1),
            }
            for s, v, e, w in zip(symbols, vols, equal, inverse, strict=True)
        ],
        "correlation": corr, "too_similar": sorted(pairs, key=lambda p: -p["correlation"]),
        "equal": _mix(returns, equal), "risk_weighted": _mix(returns, inverse),
        "average_volatility": round(100 * statistics.mean(vols) * math.sqrt(TRADING_DAYS), 1),
    }
