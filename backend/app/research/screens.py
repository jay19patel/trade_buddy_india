"""The four horizon screens. Each is a set of gates a stock must pass, then a ranking: its percentile
among those that passed on each factor, averaged, 0 to 100.

They are where to look, not what to buy: none has been backtested yet (docs/ROADMAP.md), and the only
fundamental in the data is the P/E.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.core.models import Metric


@dataclass(frozen=True)
class Screen:
    name: str
    label: str
    holding: str
    gates: list[tuple[str, Callable[[Metric], bool]]]
    factors: list[tuple[str, Callable[[Metric], float]]]  # higher is better


# A gate or factor that needs a number the stock does not have raises TypeError: it does not pass.
SCREENS = [
    Screen(
        "intraday", "Intraday", "the next session",
        [
            ("traded in F&O and not banned", lambda m: m.fno and "ban" not in m.surveillance),
            ("₹100 cr or more traded a day", lambda m: m.turnover_cr >= 100),
            ("moves 1.5% or more a day", lambda m: m.atr_pct >= 1.5),
        ],
        [
            ("volume against its average", lambda m: m.volume_ratio),
            ("size of the last move", lambda m: abs(m.change_1d)),
            ("average daily range", lambda m: m.atr_pct),
        ],
    ),
    Screen(
        "swing", "Swing", "days to weeks",
        [
            ("₹10 cr or more traded a day", lambda m: m.turnover_cr >= 10),
            ("not under surveillance", lambda m: not m.surveillance),
            ("price above its 20-day average, that above the 50-day", lambda m: m.close > m.sma20 > m.sma50),
            ("RSI between 50 and 72", lambda m: 50 <= m.rsi <= 72),
        ],
        [
            ("nearness to the 20-day high", lambda m: m.from_high_20d),
            ("volume against its average", lambda m: m.volume_ratio),
            ("delivery against its average", lambda m: m.deliv_ratio),
            ("1-month return", lambda m: m.ret_1m),
        ],
    ),
    Screen(
        "short_term", "Short term", "1 to 3 months",
        [
            ("₹10 cr or more traded a day", lambda m: m.turnover_cr >= 10),
            ("not under surveillance", lambda m: not m.surveillance),
            ("price above its 50-day average, that above the 200-day", lambda m: m.close > m.sma50 > m.sma200),
            ("within 15% of the 52-week high", lambda m: m.from_high >= -15),
        ],
        [
            ("strength against other stocks", lambda m: m.rs),
            ("nearness to the 52-week high", lambda m: m.from_high),
            ("calmness (low daily range)", lambda m: -m.atr_pct),
            ("delivery against its average", lambda m: m.deliv_ratio),
        ],
    ),
    Screen(
        "long_term", "Long term", "a year or more",
        [
            ("worth ₹5,000 cr or more", lambda m: m.mcap_cr >= 5000),
            ("₹5 cr or more traded a day", lambda m: m.turnover_cr >= 5),
            ("not under surveillance", lambda m: not m.surveillance),
            ("profitable (has a P/E)", lambda m: m.pe > 0),
            ("price above its 200-day average", lambda m: m.close > m.sma200),
        ],
        [
            ("return of the year before the last month", lambda m: (100 + m.ret_1y) / (100 + m.ret_1m)),
            ("low P/E for its industry", lambda m: -m.pe_rel),
            ("low volatility", lambda m: -m.vol_1y),
            ("small worst fall of the year", lambda m: m.max_dd),
        ],
    ),
]


def _values(screen: Screen, m: Metric) -> list[float] | None:
    try:
        return [f(m) + 0.0 for _, f in screen.factors] if all(gate(m) for _, gate in screen.gates) else None
    except TypeError:
        return None


def percentiles(values: list[float]) -> list[float]:
    """Each value's rank among all, 0 to 100, equal values sharing theirs."""
    if len(values) < 2:
        return [50.0] * len(values)
    order = sorted(values)
    first: dict[float, int] = {}
    last: dict[float, int] = {}
    for i, v in enumerate(order):
        first.setdefault(v, i)
        last[v] = i
    return [100 * (first[v] + last[v]) / 2 / (len(values) - 1) for v in values]


def score(metrics: list[Metric]) -> None:
    """Set each stock's score on every screen it passes."""
    for screen in SCREENS:
        passed = [(m, v) for m in metrics if m.kind == "stock" and (v := _values(screen, m)) is not None]
        columns = [percentiles([v[i] for _, v in passed]) for i in range(len(screen.factors))]
        for i, (m, _) in enumerate(passed):
            setattr(m, screen.name, round(sum(c[i] for c in columns) / len(columns), 1))
