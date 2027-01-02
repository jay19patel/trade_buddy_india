# Roadmap

The goal: a complete algorithmic trading system for the Indian market. Long term, short term, swing and
intraday in stocks; ETFs on their own; options; and a portfolio spread across them.

Each stage rests on the one before it. Update this file when a stage is done or the plan changes.

## Done: data and research

- NSE's daily files, downloaded on a schedule, checked, stored, adjusted for splits and bonuses.
- Sectors against the Nifty, with their stocks; pre-open prices, short sales and ETF NAVs, kept from January 2027.
- A trading calendar, retries every 15 minutes until the day is in, checks that each file is whole, and alerts by email.
- Screens by holding period, ETF comparison, F&O analysis, diversification.

## Done: ideas, a plan for the next day, and its trades

- The market's mood, a score for each sector, and three strategies (intraday breakout, short-term trend, long trend) with a
  backtest after costs and a held-out period.
- A plan for the next trading day: drafted, approved by hand, entered on a time, a price or a combination, and left at the
  stop, the target or the time. On paper, half-automatic or automatic.
- Risk a trade and a day, positions, sectors, and the stop-everything switch.
- A journal that fills itself, with the owner's notes and a weekly review; a watchlist with price alerts; the companies'
  announcements in NSE's own summary; and the daily and weekly reports as PDFs, sent by email on a button.

## Done: AI agents

- Five agents that judge what the code found: Researcher, Fund Manager, Intraday, Trade Manager, Strategy Scientist. Any model LiteLLM knows,
  with two fallbacks, and a limit a day. Off by default; they advise, and deal only on paper and only when let.
- Every idea they judge is scored later, taken or not, against the code alone. Until 30 finished trades on each side nothing is claimed.
- Not done: no run with a real model yet. Whether they help is not known.

## 1. Find a strategy that earns money

On 1 January 2027, on 747 days of prices, no strategy earned money in its held-out period after costs: short-term trend lost 0.58% a
trade (3,187 trades), intraday breakout 0.17% (137 trades), and the long trend had 6 trades, too few to say. This decides whether real money
is worth risking, and no later stage does, nor do the agents.

- Tried once, and not added: each month the 20 strongest of the 200 most traded stocks. January 2025 to January 2027 it made 13.7% after
  costs; all 200 held equally made 14.8% before costs.
- Since 2 January 2027 a plan on a time is entered at 09:20, not 10:00: the backtest buys at the open.
- Change one rule at a time, raise its `version`, and judge it only on the held-out part.
- Keep each day's surveillance list and results dates from now on, so a backtest can apply them.
- The older screens on the Stocks page are still untested.

## 2. Fundamentals, for the long term

- Quarterly results and shareholding from NSE's filings: growth, margins, debt, promoter holding and pledge.
- A long-term screen that uses them.

## 3. Portfolio

Done: deposits and holdings entered by hand, a share of every deposit for each of ETFs, long term, short term, swing, intraday and
options, risk limits per trade, stock and industry, and a list of what needs doing.

- Fill it from the FYERS account instead of typing: each holding needs its bucket chosen once.
- The evening email carries the "what to do" list.
- Shares and limits set from stage 1's results; today they are rules of thumb.

## 4. A broker

FYERS. Done: its account is read (balance, positions, holdings, orders, trades, charges) and every finished
trade is analysed by day, hour, strategy, market and stock.

- Orders are written (`backend/app/brokers/fyers_orders.py`) and tested against a pretended FYERS only. Before real money: the
  "trading app", a registered static IP, one share bought and sold by hand-confirmed order, and a contract note compared
  with `backend/app/backtest/costs.py`.
- Selling shares held overnight needs DDPI at the depository. In semi and live the 08:45 check reads it from FYERS and says when it is missing.
- The stop of an overnight position is a day order, placed again each morning after the login. A GTT order at FYERS would stay without one. Not done:
  FYERS' documents do not say how the order a GTT fires is tied to it, and guessing could sell a position twice. Find out with one share first.
- FYERS treats a stop order (SL-M) as a limit order with a protection range of its own: see how it fills in a fast fall, with one share.

## 5. Options

- Strategies on the stored option history, their payoff and margin (`backend/app/options/pricing.py` has the
  arithmetic), then live.

## Data NSE publishes that is not read yet

Derivative volumes by participant, price-band changes, IPOs, currency and commodity derivatives.
