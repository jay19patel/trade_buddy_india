# Roadmap

The goal: a complete algorithmic trading system for the Indian market. Long term, short term, swing and
intraday in stocks; ETFs on their own; options; and a portfolio spread across them.

Each stage rests on the one before it. Update this file when a stage is done or the plan changes.

## Done: data and research

- NSE's daily files, downloaded on a schedule, checked, stored, adjusted for splits and bonuses.
- Sectors against the Nifty, with their stocks; pre-open prices, short sales and ETF NAVs, kept from January 2027.
- Screens by holding period, ETF comparison, F&O analysis, diversification.

## 1. Know whether the screens work

Nothing here has been tested on the past, and that decides whether any later stage is worth building.

- Replay each screen day by day on stored prices: what its top 10 or 20 did next, after costs, against
  the Nifty 500.
- More years of history (the price files go back to 2020 at least). Include stocks since delisted, or the
  result flatters itself: the daily files hold them, today's listing does not.
- Indian costs in one place: STT, stamp duty, exchange and SEBI charges, GST, DP charges, slippage.

## 2. Fundamentals, for the long term

- Quarterly results and shareholding from NSE's filings: growth, margins, debt, promoter holding and pledge.
- A long-term screen that uses them.

## 3. Strategies

- One file each in `backend/app/strategies/` (the interface and a template are there), one per horizon to
  begin with, each through stage 1's test.
- Intraday strategies need intraday prices, which NSE's daily files do not have: a broker's data feed first.

## 4. Portfolio

Done: deposits and holdings entered by hand, a share of every deposit for each of ETFs, long term, short term, swing, intraday and
options, risk limits per trade, stock and industry, and a list of what needs doing.

- Fill it from the FYERS account instead of typing: each holding needs its bucket chosen once.
- The evening email carries the "what to do" list.
- Shares and limits set from stage 1's results; today they are rules of thumb.

## 5. A broker

FYERS. Done: its account is read (balance, positions, holdings, orders, trades, charges) and every finished
trade is analysed by day, hour, strategy, market and stock.

- Orders, behind `backend/app/brokers/base.py`. FYERS takes them only from its one "trading app" per user, called from
  a registered static IP, under SEBI's rules on retail algorithmic trading: read the current ones first.
- Orders by hand first, then automatic; loss limits and a stop-everything switch before either.

## 6. Options

- Strategies on the stored option history, their payoff and margin (`backend/app/options/pricing.py` has the
  arithmetic), then live.

## Data NSE publishes that is not read yet

Derivative volumes by participant, price-band changes, corporate
announcements, IPOs, currency and commodity derivatives.
