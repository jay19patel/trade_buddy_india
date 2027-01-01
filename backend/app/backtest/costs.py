"""What a trade in NSE shares costs at FYERS, in rupees. Every rate is here and nowhere else.

Read from https://fyers.in/charges-list/ on 1 January 2027; check them against a contract note."""

from __future__ import annotations

BROKERAGE = 20.0  # an order, or the share below when that is less
BROKERAGE_PCT = {"intraday": 0.03, "delivery": 0.3}
STT_BUY_PCT = {"intraday": 0.0, "delivery": 0.1}
STT_SELL_PCT = {"intraday": 0.025, "delivery": 0.1}
STAMP_PCT = {"intraday": 0.003, "delivery": 0.015}  # on the purchase
EXCHANGE_PCT = 0.0030699
SEBI_PCT = 0.0001  # ₹10 a crore
GST_PCT = 18.0  # on brokerage, exchange and SEBI charges
DP_CHARGE = 12.5 * 1.18  # a delivery sale, per stock and day
SLIPPAGE_PCT = 0.05  # each side: what is paid beyond the price seen. Assumed, not measured.


def charges(bought: float, sold: float, intraday: bool) -> float:
    """Brokerage and taxes on a round trip worth `bought` and `sold` rupees; either may be 0."""
    kind = "intraday" if intraday else "delivery"
    brokerage = sum(min(BROKERAGE, v * BROKERAGE_PCT[kind] / 100) for v in (bought, sold))
    fees = (bought + sold) * (EXCHANGE_PCT + SEBI_PCT) / 100
    taxes = (bought * (STT_BUY_PCT[kind] + STAMP_PCT[kind]) + sold * STT_SELL_PCT[kind]) / 100
    return brokerage + fees + (brokerage + fees) * GST_PCT / 100 + taxes + (DP_CHARGE if sold and not intraday else 0)


def round_trip(entry: float, exit: float, qty: float, intraday: bool) -> float:
    """Charges and slippage together: all that stands between the chart's profit and the owner's."""
    return charges(entry * qty, exit * qty, intraday) + (entry + exit) * qty * SLIPPAGE_PCT / 100
