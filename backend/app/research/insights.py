"""What the numbers say of the market, a sector or a stock, and how such readings turned out before. Pure.

A lean is the usual reading of the data, not a forecast: `record` says what followed it."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from app.market.indicators import realised_vol

BULL, BEAR, MIXED = "bullish", "bearish", "mixed"
MIN_HISTORY = 60  # days before a reading can be called high or low for its group
AHEAD = 5  # sessions a reading is judged on
MIN_CASES = 20
YEAR = 252
MONTH, QUARTER = 21, 63  # sessions
VOL_DAYS = 20


def lean(value: float, low: float, high: float) -> str:
    return BULL if value >= high else BEAR if value <= low else MIXED


def rank(values: Sequence[float]) -> float | None:
    """How much of its own past the last value is at or above, in percent."""
    *past, last = values
    return 100 * sum(v <= last for v in past) / len(past) if len(past) >= MIN_HISTORY else None


def record(leans: Sequence[str | None], closes: Sequence[float]) -> dict[str, Any] | None:
    """After days that read as the last one does, how often Nifty was higher `AHEAD` sessions on, beside
    how often it was after any day. Both lists are by day, oldest first."""
    up = [closes[i + AHEAD] > closes[i] for i in range(len(closes) - AHEAD)]
    same = [u for u, x in zip(up, leans, strict=False) if x == leans[-1]]
    if leans[-1] is None or len(same) < MIN_CASES:
        return None
    return {"cases": len(same), "up_pct": round(100 * sum(same) / len(same)), "any_pct": round(100 * sum(up) / len(up)), "sessions": AHEAD}


def expected_range(closes: Sequence[float], vix: Sequence[float], digits: int = 0) -> list[dict[str, Any]]:
    """The move India VIX prices in (one standard deviation), and how often Nifty stayed inside it."""
    out = []
    for n in (1, AHEAD):
        share = [v / 100 * math.sqrt(n / YEAR) for v in vix]
        held = [abs(closes[i + n] / closes[i] - 1) <= share[i] for i in range(len(closes) - n)]
        points = closes[-1] * share[-1]
        out.append({
            "sessions": n, "points": round(points, digits), "low": round(closes[-1] - points, digits), "high": round(closes[-1] + points, digits),
            "held_pct": round(100 * sum(held) / len(held)) if len(held) >= MIN_CASES else None, "cases": len(held),
        })
    return out


def usual_range(closes: Sequence[float]) -> list[dict[str, Any]]:
    """`expected_range` for what has no VIX: from its own last `VOL_DAYS` moves."""
    vols = [100 * (realised_vol(closes[i - VOL_DAYS : i + 1]) or 0) for i in range(VOL_DAYS, len(closes))]
    return expected_range(closes[VOL_DAYS:], vols, 2) if vols else []


def phase(ratio: Sequence[float]) -> str | None:
    """Where a sector stands against the Nifty, from the one's close over the other's by day, oldest first:
    ahead or behind over a quarter, and gaining or losing over the last month."""
    if len(ratio) <= QUARTER:
        return None
    ahead, gaining = ratio[-1] > ratio[-QUARTER - 1], ratio[-1] > ratio[-MONTH - 1]
    return {(True, True): "leading", (True, False): "weakening", (False, True): "improving", (False, False): "lagging"}[ahead, gaining]


def trend(close: float, sma50: float | None, sma200: float | None) -> str | None:
    if sma50 is None or sma200 is None:
        return None
    return {(True, True): "uptrend", (False, True): "pullback", (True, False): "recovering", (False, False): "downtrend"}[close > sma50, sma50 > sma200]
