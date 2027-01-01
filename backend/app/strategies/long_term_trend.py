"""A stock in a year-long rise. Price only: no word on the business, so never called an investment."""

from __future__ import annotations

from app.strategies.base import Context, Decision, Strategy, none


class LongTermTrend(Strategy):
    name = "long_term_trend"
    label = "Long trend (technical only)"
    summary = "Above its 200-day average with the 50-day above it too, and higher than a year ago."
    horizon = "long_term"
    hold = 247

    def decide(self, ctx: Context) -> Decision:
        closes = [b.close for b in ctx.bars]
        if len(closes) < 248:
            return none(f"needs 248 bars, has {len(closes)}")
        entry, sma50, sma200 = closes[-1], sum(closes[-50:]) / 50, sum(closes[-200:]) / 200
        gain = 100 * (entry / closes[-248] - 1)
        if not entry > sma50 > sma200 or gain <= 0:
            return none("no long uptrend")
        stop = sma200 * 0.97
        risk = entry - stop
        if not 0.05 <= risk / entry <= 0.25:
            return none("too near or too far from its 200-day average for a sensible stop")
        return Decision(
            "buy", "long uptrend", entry=entry, low=entry * 0.97, high=entry * 1.02, stop=stop, target=entry + 2 * risk, target2=entry + 3 * risk,
            reasons=(f"{100 * (entry / sma200 - 1):.0f}% above its 200-day average", "Its 50-day average is above the 200-day", f"Up {gain:.0f}% in a year"),
            risk="Only the price is looked at: debt, profit and valuation are not checked.",
            invalid=f"It closes below its 200-day average, near ₹{sma200:,.2f}.",
        )
