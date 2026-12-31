# TradeBuddy

Research on the Indian market, on the way to algorithmic trading in it. Every day it downloads what NSE
publishes, stores it, and turns it into screens for stocks, ETFs, and futures and options.

It reads your FYERS account (balance, positions, orders, trades) but does not trade: nothing in it can
place an order. What comes next, and in what order, is in
[docs/ROADMAP.md](docs/ROADMAP.md).

- **backend/**: FastAPI (the API) and a Celery worker (the daily jobs). SQLite, Redis as the queue.
- **frontend/**: Next.js 16, TypeScript, Tailwind, shadcn/ui.

## Quick start

Needs Python 3.13 with [uv](https://docs.astral.sh/uv/), Node 20.9+, and Redis on port 6379
(`brew install redis && brew services start redis`).

```bash
cp .env.example .env      # set AUTH_PIN
make install
make dev                  # API :8000, Celery worker, dashboard :3000
```

Open **http://localhost:3000**, unlock with the PIN, go to **Data & system** and run "Download the last
400 days" once. It takes about 20 minutes: files are asked for one at a time. After that the schedule
keeps it current while the worker runs.

## The pages

| Page | What it answers |
|---|---|
| Dashboard | The balance, today's positions, what needs doing, and the month's calendar, on one page |
| Portfolio | How much is available for ETFs, long term, short term, swing, intraday and options, and what needs doing today, this week, this month |
| Positions | What does FYERS say I hold: open and closed today, and the shares in demat |
| Orders | Every FYERS order and what became of it |
| Performance | Where do I make and lose money? By day, weekday, hour, strategy, market, side and stock |
| Market | How did the market close? Indices, breadth, sectors, FII and DII flows, large deals |
| Market | How did the market close? Indices, breadth, sectors, FII and DII flows, unusual volume, pre-open gaps, large deals |
| Stocks | What is worth looking at? Four screens: intraday, swing, short term, long term; and every stock. A heatmap by sector, and which sector and strategy indices lead or lag the Nifty with each stock against its sector |
| ETFs | Which ETF follows what, which is the most traded, how each has done, and its price over its NAV |
| Options | Every F&O underlying: open interest, put/call, max pain, implied volatility, and its chain |
| Diversify | Do my holdings really differ, or are they one bet? |
| Data & system | What is stored, when each job ran and will run, the event log |

**The screens are where to look, not what to buy.** None has been backtested. The only fundamental in the
data is the P/E, so the long-term screen says nothing about debt, growth or cash flow.

**The portfolio is entered by hand.** Every amount you add is split between the buckets by your percentages;
trades are priced at the last close, and nothing is copied into it from FYERS. Its split and risk
limits are rules of thumb, and all of them can be changed or ignored.

## Connecting FYERS

1. At [myapi.fyers.in](https://myapi.fyers.in/dashboard) create a **non-trading app**. FYERS gives it your
   account's data and refuses it orders, so it needs no static IP. As its redirect URL use this dashboard's
   own `http://localhost:3000/settings` if FYERS accepts it, else the one FYERS suggests.
2. On **Settings → FYERS** save the App ID, the App Secret and the same redirect URL.
3. Press **Log in to FYERS**. With the dashboard's own URL that is all; with FYERS' page, paste back the
   address it ended on. FYERS ends every login at 6:30 in the morning, so this is once a day.

After a login the past is read: this financial year and the two before it. Each evening at 19:30 adds the
day. The App Secret and the day's token are in the database, unencrypted and never returned by the API: keep
`backend/data/` to yourself.

A finished trade is one closing order matched against the oldest shares or contracts open. Its strategy is
the tag you gave the order, else how long it was held. Commodity and currency trades use the value FYERS
reports. For tax, use FYERS' own reports.

## The data

All from NSE's own published files. The files are kept as served in `backend/data/nse/`, so anything
not read today can be read later without downloading again.

| Data | History |
|---|---|
| Price, volume and delivery of every stock, SME and ETF | yes |
| Every index with P/E, P/B, yield, and India VIX | yes |
| Every futures and options contract | yes, from July 2024 |
| Index and stock derivative positions of FIIs, DIIs, clients and pros | yes |
| Splits, bonuses, dividends, rights | the past 14 months and what is announced |
| FII and DII cash flows, bulk and block deals, short sales, pre-open prices, ETF NAVs | builds up from the first download |
| Listings, industries, the stocks in each sector and strategy index, P/E, market cap, surveillance, F&O ban, board meetings | latest only |

**Schedule (IST):** 18:45, 20:45, 22:45 and 07:15 every day. A run fetches only what is missing, looking
back 10 days, so a late file or a machine that was off is caught up. With daily reports on, you get
one email once the day is in.

NSE's website terms cover this data's use. Reading it for your own research is one thing; before you
republish it, sell anything built on it, or trade other people's money with it, get NSE's data licence.

## Development

```bash
make check      # ruff, eslint, tsc, pytest, vitest
make docker     # Redis, API and worker in Docker
```

API docs, after unlocking: http://127.0.0.1:8000/api/docs. How the code is laid out, and the rules it
keeps: [CLAUDE.md](CLAUDE.md). Putting it on a server: [docs/DEPLOY.md](docs/DEPLOY.md).
