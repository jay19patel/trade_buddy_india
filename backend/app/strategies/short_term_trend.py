"""A rising stock, bought as it makes a new 20-day high or comes back to its 20-day average."""

from __future__ import annotations

from pydantic import Field

from app.market.indicators import atr, rsi
from app.strategies.base import Context, Decision, Params, Strategy, none


class TrendParams(Params):
    least_rsi: float = Field(50, ge=30, le=60)
    most_rsi: float = Field(70, ge=60, le=85)
    stop_atr: float = Field(2.0, ge=0.5, le=5, description="Stop this many daily ranges below the entry")
    zone_atr: float = Field(0.3, ge=0.1, le=1, description="Bought this many ranges around the close")


class ShortTermTrend(Strategy):
    name = "short_term_trend"
    label = "Trend: breakout or pullback"
    summary = "Above its rising 20 and 50-day averages, at a new 20-day high or back at the 20-day average."
    horizon = "swing"
    hold = 20
    Params = TrendParams

    def decide(self, ctx: Context) -> Decision:
        bars = ctx.bars
        if len(bars) < 60:
            return none(f"needs 60 bars, has {len(bars)}")
        last, closes = bars[-1], [b.close for b in bars]
        sma20, sma50 = sum(closes[-20:]) / 20, sum(closes[-50:]) / 50
        if not last.close > sma20 > sma50:
            return none("not in an uptrend")
        ranges = atr([b.high for b in bars], [b.low for b in bars], closes)[-1]
        breakout = last.close > max(b.high for b in bars[-21:-1])
        pullback = last.low <= sma20 + 0.25 * ranges and last.close > last.open
        if not breakout and not pullback:
            return none("neither a breakout nor a pullback")
        strength = rsi(closes)[-1]
        if not self.p.least_rsi <= strength <= self.p.most_rsi:
            return none(f"RSI {strength:.0f} is outside the band")
        risk, zone = self.p.stop_atr * ranges, self.p.zone_atr * ranges
        usual = sum(b.volume for b in bars[-21:-1]) / 20
        entry = last.close
        return Decision(
            "buy", "breakout in an uptrend" if breakout else "pullback in an uptrend", entry=entry, low=entry - zone, high=entry + zone,
            stop=entry - risk, target=entry + 2.1 * risk, target2=entry + 3 * risk,
            reasons=("Closed above its highest price of 20 days" if breakout else "Came back to its 20-day average and closed higher than it opened",
                     "Price is above its 20-day average, and that above the 50-day",
                     f"RSI {strength:.0f}: strong, not overheated" + (f"; volume {last.volume / usual:.1f}x of average" if usual else "")),
            risk="The whole market turns, and the trend with it. It can also open below the stop after bad news.",
            invalid=f"It closes below ₹{entry - risk:,.2f}, or opens above ₹{entry + zone:,.2f}.",
        )
