"""The market's mood: bullish, bearish or sideways, and how many new trades that allows. Pure.

Rules of thumb, each worth one point either way; what is missing counts for nothing and is said."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

MA_SHORT, MA_LONG = 50, 200
CALM, AFRAID = 14.0, 20.0  # India VIX


def read(nifty: Sequence[float], above_50d: float | None, vix: Sequence[float], flows: dict[str, float], most: int) -> dict[str, Any]:
    """`nifty` and `vix` are closes, oldest first; `above_50d` the share of stocks over their 50-day
    average, in percent; `flows` the last day's net cash by FII and DII, in crore."""
    parts: list[dict[str, Any]] = []

    def say(name: str, points: int | None, text: str) -> None:
        parts.append({"name": name, "points": points, "text": text})

    if len(nifty) >= MA_LONG:
        now, short, long = nifty[-1], sum(nifty[-MA_SHORT:]) / MA_SHORT, sum(nifty[-MA_LONG:]) / MA_LONG
        say("trend", (now > short) + (short > long) - 1, f"NIFTY {now:,.0f}: {'upar' if now > short else 'neeche'} 50 DMA ({short:,.0f}) se, 200 DMA {long:,.0f}")
    else:
        say("trend", None, "NIFTY trend: Data not available")
    if above_50d is None:
        say("breadth", None, "Breadth: Data not available")
    else:
        say("breadth", 1 if above_50d >= 60 else -1 if above_50d <= 40 else 0, f"{above_50d:.0f}% stocks apne 50 DMA ke upar hain")
    if vix:
        say("vix", 1 if vix[-1] < CALM else -1 if vix[-1] > AFRAID else 0, f"India VIX {vix[-1]:.1f}: market {'shaant' if vix[-1] < CALM else 'dara hua' if vix[-1] > AFRAID else 'normal'}")
    else:
        say("vix", None, "India VIX: Data not available")
    if {"FII", "DII"} <= flows.keys():
        net = flows["FII"] + flows["DII"]
        say("flows", 1 if min(flows.values()) > 0 else -1 if net < 0 else 0, f"FII {flows['FII']:+,.0f} cr, DII {flows['DII']:+,.0f} cr")
    else:
        say("flows", None, "FII/DII: Data not available")
    known = [p["points"] for p in parts if p["points"] is not None]
    score = sum(known)
    mood = "bullish" if score >= 2 else "bearish" if score <= -2 else "sideways"
    trades = 0 if len(known) < 2 or score <= -3 else 1 if mood == "bearish" else most if mood == "bullish" else min(most, 3)
    advice = (
        "Data poora nahi hai. Kal koi naya trade nahi." if len(known) < 2
        else "No trade tomorrow: market bahut weak hai." if trades == 0
        else f"Market weak hai. Zyada se zyada {trades} naya trade." if mood == "bearish"
        else f"Trend saaf hai. Zyada se zyada {trades} naye trades." if mood == "bullish"
        else f"Market sideways hai. Sirf sabse ache setups, zyada se zyada {trades}."
    )
    return {"mood": mood, "score": score, "parts": parts, "max_trades": trades, "advice": advice}
