# Engineering Guide

## System Purpose

TradeBuddy downloads what NSE publishes every day, stores it, and turns it into research on Indian
stocks, ETFs, and futures and options. From that it makes ideas and a trade plan for the next trading day,
and enters and leaves what the owner approved. `docs/ROADMAP.md` is the plan and is kept current. **Trades are
on paper by default; a real order needs `LIVE_TRADING=true`, a mode chosen with typed words, and an approved plan.**

- `backend/`: FastAPI on port 8000, two Celery workers (`data` with the beat, `quick`), and one trader process. SQLite through SQLModel. Redis
  is only Celery's queue.
- `frontend/`: Next.js 16 (App Router, TypeScript), Tailwind v4, shadcn/ui, SWR, recharts,
  lightweight-charts. Port 3000; it proxies `/api` to the backend, and the live WebSocket connects to
  the backend's `/ws` directly.

## Architecture

```
NSE files ─► nse/client ─► nse/datasets (read) ─► nse/sync (store, keep the raw file) ─► SQLite
                                                                                            │
   Celery worker (worker.py: schedule, JobRun) ─► research/compute ─► Metric table ◄────────┘
                                                       │
                              research/views ─► api/routes/research ─► dashboard
   worker, evening: research/ideas ─► Idea ─► plans.draft ─► TradePlan (DRAFT) ─► the owner approves (API)
   app/trader.py, every 3 s: FYERS quotes ─► triggers ─► risk.refuse ─► paper.py | fyers_orders.py ─► TradePlan, PlanOrder
   worker, quick: app/agents (LiteLLM) judge ideas, the plan, open trades ─► AgentRun, AgentDecision ─► the AI page; paper only, if let
   core/events.publish ─► EventLog table ─► EventHub (API follows the table) ─► /ws
```

- `app/worker.py`: every job, its schedule, and the record of its runs.
- `app/nse/client.py`: the only code that talks to NSE. `datasets.py`: every report, where it is, how it
  is read and where it goes. `sync.py`: which days are missing. `validate.py`: whether a file is whole.
- `app/research/`: `prices.py` (split-adjusted bars; the only way prices are read for analysis),
  `compute.py` (the `Metric` table), `screens.py` (the horizon screens), `portfolio.py`, `insights.py` (what the
  numbers say of the market, a sector or a stock, and their past record), `views.py` (what the pages read), `report.py` (the evening message).
- `app/holdings.py`: the owner's money, entered by hand: deposits split between buckets, positions, what each is worth, and what needs
  doing. Rows are kept as dealt; splits are applied on reading. The API writes them, never the worker.
- `app/research/mood.py`, `ideas.py`: the market's mood, and what each strategy says of the Nifty 500 tonight, sized for the owner.
- `app/backtest/`: `costs.py` (every charge), `engine.py` (daily replay and each strategy's record), `intraday.py` (on FYERS' 5-minute candles).
- `app/plans.py`: a plan's life; `plans.move` is the only way its status changes. `app/triggers.py`: when to enter and leave. Pure.
- `app/risk.py`: the stop-everything switch, the limits, and which mode is allowed. `app/trader.py`: the process that deals.
  Every plan is dealt on paper; in semi and live `plans.copy` puts a real trade (`TradePlan.paper_id`) beside each one entered.
- `app/morning.py`: the 08:45 check, and the guard that tells every few minutes when the trader is down.
- `app/agents/`: the five AI agents. `llm.py` (the only code that talks to a model: LiteLLM, fallbacks, keys masked), `base.py` (the run's log,
  the day's limit), one file an agent, `score.py` (was listening to them worth it), `desk.py` (who they are, running one, what the page reads).
- `app/journal.py`: finished trades with the owner's note, and the week's review. `app/watch.py`: the watchlist; its live alerts run on a thread
  of the trader process, apart from dealing, and the worker checks the day's range in the evening. `app/news.py`: the companies' announcements.
- `app/reports.py`: the daily and weekly PDFs, kept in the `Report` table and mailed only when the owner asks.
- `app/options/pricing.py`: payoff, probability, Black-Scholes, implied volatility. Pure.
- `app/market/calendar.py`: which days trade and when, and the next one. NSE's holidays, with the owner's changes over them.
- `app/market/indicators.py`: EMA, RSI, ATR, supertrend, MACD, volatility. Pure, on plain lists.
- `app/brokers/`: `fyers.py` (reads FYERS), `fyers_orders.py` (the only code that can place or cancel an order), `paper.py` (pretended orders), `account.py` (the daily login,
  the stored copy of the account, what the pages read), `trips.py` (fills matched into finished trades; pure).
- `app/brokers/base.py`, `app/strategies/`: the interfaces brokers and strategies are written against.
- `app/migrations/`: every change to the tables (Alembic), applied at start after a copy of the database is made.
- `app/core/`: `db.py`, `models.py` (every table), `events.py`, `logstore.py` (warnings and errors kept in
  the event log), `security.py` (PIN, sessions).

## Invariants

Enforced by tests (`backend/tests`).

1. **The date inside a file decides.** NSE answers a holiday with the last session's file and a 200. A
   file whose own date differs from the day asked for is never stored.
2. **A changed format is an error**, recorded and notified, never silent zeros.
3. **Idempotent.** A dataset-day that is `ok` is not fetched again; every other one is retried within the
   window. One bad file never stops the rest, and what did arrive is still researched. The day's news and report wait
   until its prices, adjusted closes and indices are all in.
4. **Raw is kept.** Tables hold what traded; the file is kept as served. Adjustment happens on reading.
5. **Splits and bonuses adjust, by NSE's own restated close,** only on a date its corporate actions name, or
   where the price file's previous close is not the last one stored (a consolidation during a suspension).
6. **Absent over wrong.** Too little history gives None and a dash, never a number; a stock without a
   number a screen needs does not pass it.
7. **One data worker, one quick worker, one trader.** The data worker runs one job at a time and is the one writer of market data, the trader of orders.
   A job is `quick` only if it needs nothing of the data jobs; three of those run at once, never one beside itself.
8. **Gentle.** One request at a time to NSE, with a pause, across every process. No headers or tricks to get past a refusal.
9. **Private by default.** Every `/api` route and `/ws` needs the PIN session unless in `PUBLIC_PATHS`.
10. **Secrets stay in the process.** No endpoint returns one.
11. **Orders have one door.** `trader.broker` alone imports `fyers_orders.py`, and never for a paper plan. Every entry passes
    `risk.refuse` first. A login needs the `state` this app made; a rate limit stops the asking.
12. **Screens say what they are.** Untested research is labelled so wherever it is shown.
13. **An order is sent once.** Its key is made from its plan and stored before it is sent. One whose fate is unknown is looked
    up, never sent again and never assumed.
14. **Paper leads, one way.** A paper trade's end ends its real copy; what happens in FYERS ends only the real one. What was sold
    there outside this app is written down as a sale (leg `outside`) before this app sells, so nothing is sold twice.
    A position is never given up because its sale was rejected: it is tried again, with a stop at FYERS meanwhile.
15. **No claim without a record.** Odds come from the held-out part of a backtest, after costs, from 30 trades up; else the page
    says "Not enough history" or "Not validated". A strategy that lost there is not drafted, and only one that earned there gets
    real money (`risk.unproven`); one share in semi may go, to test the way to FYERS.
16. **Agents judge, code deals.** A model never sets an entry, a size or a limit, and its answer is checked before it is used. What an agent
    approves (`approved_by`) is never copied to real money; it may only close, or raise the stop of, a paper trade an agent approved. Off by default.

## Extension Points

- **A dataset:** a reader and a line in `nse/datasets.py` (`DAILY`, `LATEST` or `LAST_DAY`), a table in
  `core/models.py`, and a test on a few lines in NSE's own format.
- **A table or column:** change `core/models.py`, then `make migration m="..."` and read what it wrote. Never edit an old revision.
- **A screen:** an entry in `SCREENS` and a column of the same name on `Metric`. The page follows.
- **A strategy:** copy `strategies/_template.py`, and raise its `version` when its rule changes: old results then no longer count.
- **An agent:** a module in `app/agents/` with `due()` and `run(log)`, an entry in `AGENTS` in `desk.py`, and what calls it in `worker.py`.
- **A job:** a task and an entry in `JOBS` in `worker.py`. The System page follows.
- **A page:** a folder under `frontend/src/app/(dashboard)/`, an entry in `components/layout/nav.ts`, reads
  via `useApi()`, writes via `api()`. If an event makes its data stale, add it in `lib/live.tsx`.

## Commands

```bash
make install               # .venv with the backend, npm install for the dashboard
make dev                   # API :8000, both workers, trader, dashboard :3000 (dev-backend / dev-worker / dev-quick / dev-trader / dev-frontend alone)
make check                 # ruff, eslint, tsc, pytest, vitest
make docker                # Redis, API and worker in Docker
```

The workers and the trader do not reload: restart them after changing backend code.

## Change Rules

- Parameterised SQL only.
- Never return a credential from an endpoint.
- Add a dependency only with a runtime owner.
- Every behaviour change ships with a test. Say so when behaviour changes.

## Working Rules

These bias toward caution over speed. For a trivial task, use judgement.

### Think before coding

Don't assume, don't hide confusion, surface tradeoffs.

- State assumptions explicitly; if uncertain, ask.
- If a request has more than one reading, present them — don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop, name what is confusing, and ask.

### Simplicity first

The minimum code that solves the problem, nothing speculative.

- No features beyond what was asked.
- No abstraction for single-use code.
- No flexibility or configurability nobody requested.
- No error handling for impossible cases.
- If it is 200 lines and could be 50, rewrite it.

The test: would a senior engineer call this overcomplicated? If yes, simplify.

### Surgical changes

Touch only what you must; clean up only your own mess.

- Don't "improve" adjacent code, comments or formatting.
- Don't refactor what isn't broken.
- Match the surrounding style, even where you would do it differently.
- Unrelated dead code gets mentioned, not deleted.
- Remove the imports, variables and functions YOUR change orphaned — and only those.

The test: every changed line traces directly to the request.

### Goal-driven execution

Define success, then loop until it is verified.

- "Add validation" → write tests for invalid input, then make them pass.
- "Fix the bug" → write a test that reproduces it, then make it pass.
- "Refactor X" → tests pass before and after.

For multi-step work, state the plan as steps with their checks:

```
1. [step] → verify: [check]
2. [step] → verify: [check]
```

Strong criteria let the work run independently; "make it work" needs constant
clarification. These rules are working if diffs carry fewer unnecessary changes,
fewer rewrites follow from overcomplication, and the clarifying question comes
before the implementation rather than after the mistake.
