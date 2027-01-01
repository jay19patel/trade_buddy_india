# TradeBuddy

Indian stock market ke liye research aur trade planning. Roz market band hone ke baad ye NSE ka data leta hai, market, sectors
aur stocks ko dekhta hai, aur **agle trading day ka plan** banata hai: kya kharidna hai, kis price par, stop loss kahan, target kahan,
aur kyun. Jo plan tum approve karte ho, sirf wahi chalta hai.

**Shuru me sab kuch PAPER mode me hai: paisa nakli, price asli.** Broker ko koi order nahi jaata.

> Ye rules par bani research hai, salah nahi. Loss ho sakta hai. Backtest achha ho tab bhi future me profit pakka nahi hota.

- **backend/**: FastAPI (API), Celery worker (roz ke jobs), aur trader (live price dekhkar trade karta hai). SQLite aur Redis.
- **frontend/**: Next.js 16, TypeScript, Tailwind, shadcn/ui.

## User guide (PDF)

**[Open the TradeBuddy User Guide (PDF)](docs/TradeBuddy-User-Guide.pdf)**: setup, the daily routine and every page, with screenshots.

### How to use it, in short

1. **Start:** run `make docker`, then `cd frontend && npm run dev`. Open http://localhost:3000 and enter your PIN (`AUTH_PIN` in `.env` until you change it).
2. **First time only:** on **Data & system**, run "Download the last 400 days" (about 20 minutes). Set your capital and risk in **Settings → Trading**. Then run
   "Replay the strategies on past prices", and after it "Make the next day's ideas and drafts again".
3. **Every evening, after 18:30:** read the **Daily Report**, then open **Trade Plan** and approve, edit or reject each plan. A draft never trades by itself.
4. **Every trading morning:** log in to FYERS in **Settings → FYERS**. Live prices come from there, in PAPER mode too.
5. **During market hours:** watch **Live Monitor**. **STOP EVERYTHING** stops new trades at once.
6. **After the close:** check **Performance** and write a note in the **Journal**.
7. **Stop:** run `docker compose stop`, and press Ctrl + C where the dashboard runs.

Trades are on paper by default: the money is pretend and no order goes to the broker.

## Setup (pehli baar)

Chahiye: Python 3.13 aur [uv](https://docs.astral.sh/uv/), Node 20.9+, aur Redis port 6379 par
(Ubuntu: `sudo apt install redis-server`, Mac: `brew install redis && brew services start redis`).

```bash
cp .env.example .env      # AUTH_PIN badlo
make install
make dev                  # API :8000, worker, trader, dashboard :3000
```

1. **http://localhost:3000** kholo aur PIN dalo.
2. **Data & system** page par "Download the last 400 days" ek baar chalao. Lagbhag 20 minute lagte hain.
3. Wahin "Replay the strategies on past prices" (backtest) chalao, phir "Make the next day's ideas and drafts again".
4. **Settings → Trading** me apna capital aur risk dalo.
5. FYERS jodo (neeche). Live price wahin se aata hai, isliye paper trading ke liye bhi login chahiye.
6. Telegram alert ke liye `.env` me `TELEGRAM_BOT_TOKEN` aur `TELEGRAM_CHAT_ID` dalo, restart karo, phir Settings → Notifications me on karo.

Long-term rule ka backtest karna ho to "Download the prices of the last 1100 days" bhi ek baar chalao. Isme lagbhag ek ghanta lagta hai
aur tab tak doosre jobs rukte hain, isliye weekend par chalao.

### FYERS jodna

1. [myapi.fyers.in](https://myapi.fyers.in/dashboard) par app banao. **Paper mode ke liye non-trading app lo:** usse order ja hi nahi sakta.
   Redirect URL me `http://localhost:3000/settings` dalo, ya jo FYERS bataye.
2. **Settings → FYERS** me App ID, App Secret aur wahi redirect URL save karo.
3. **Log in to FYERS** dabao. FYERS ka login roz subah 6:30 par khatam hota hai, isliye **ye roz subah karna hai**.

App Secret aur din ka token database me rehte hain, bina encryption ke. API inhe kabhi nahi dikhata. `backend/data/` kisi ko mat do.

## Roz kaise use karein

| Time | Kya hota hai | Tum kya karo |
|---|---|---|
| 18:30 se | Data aata hai, check hota hai, kal ka plan banta hai, report Telegram ya email par | **Daily Report** padho. **Trade Plan** me Approve, Edit ya Reject karo |
| 08:45 | Login, live price, trader aur company news ka check | FYERS login karo. Alert me news ho to plan dobara dekho |
| 09:15 | Approved plans ARMED hote hain | **Live Monitor** dekho |
| Din me | Trigger par entry, phir stop, target ya time par exit | SEMI-AUTO me 5 minute ke andar Confirm dabao |
| 15:00 | Intraday trades band | |
| 15:15 ke baad | Din ka hisaab aata hai | **Performance** me plan vs actual dekho |

Jo plan approve nahi hua, wo kabhi nahi chalta. Data purana ya adhura ho to naya plan nahi banta.

### Plan ke status

`DRAFT → APPROVED → ARMED → TRIGGERED → ORDER_PLACED → OPEN → CLOSED`. Iske alawa `SKIPPED` (jaise gap up, ya limit lag gayi), `EXPIRED`,
`CANCELLED` aur `FAILED`. Har badlav ka time aur reason plan ki History me hai.

### "Not validated" aur "Not enough history"

- **Not validated:** is rule ka backtest nahi hua. Intraday rule ko 5-minute candles chahiye, isliye uska backtest FYERS login ke saath hi hota hai.
- **Not enough history:** backtest hua, par alag rakhe period me 30 se kam trades mile.
- **Loss wala rule:** backtest me paisa gawaya ho to us rule se koi draft nahi banta. 1 January 2027 ko short-term rule isi haal me tha.

## Teen modes

| Mode | Kya hota hai | Kya chahiye |
|---|---|---|
| **PAPER** | Nakli trade: live price, slippage aur charges ke saath | kuch nahi, yahi default hai |
| **SEMI-AUTO** | Paper trade, aur entry par alert. Confirm dabane par wahi trade FYERS me bhi | `LIVE_TRADING=true`, apna PIN, likhkar confirm |
| **LIVE AUTO** | Har paper trade apne aap FYERS me bhi, utni hi quantity me | upar ka sab, aur 30 trading days ke paper results |

**Paper trade har mode me chalta hai, asli trade uske saath alag record hota hai:**

- Yahan se paper trade becho, ya uska stop, target ya time aaye, to FYERS wala bhi bikta hai. Sirf asli wala bechoge to paper chalta rahega.
- FYERS ke mobile app se becha to sirf asli trade band hota hai, us price par, "closed in FYERS" ke saath. Paper apne stop, target ya time tak chalta hai.
- FYERS me khud khole hue trades Live Monitor par nahi aate.
- Usi company ke apne purane shares mobile se bechoge to app unhe is trade ki sale maan lega.

Asli orders se pehle: FYERS ka **trading app** (non-trading app se order nahi jaata), registered **static IP**, aur delivery shares bechne
ke liye DDPI ya eDIS. **Asli order ka code abhi sirf nakli FYERS ke saath test hua hai.** Pehla asli order 1 share ka SEMI-AUTO me karo.

**STOP EVERYTHING** (Live Monitor) turant naye trades rokta hai, aur chaho to khule positions bhi bech deta hai. Din ki loss limit lagne par naye
trades apne aap band ho jaate hain.

Asli position ka stop order FYERS ke paas hota hai, app band ho tab bhi. **Lekin target aur time exit sirf app chalne par hote hain,** aur
overnight position ka stop roz subah app hi lagata hai. Isliye market ke time app aur internet chalu rakho.

## Pages

| Page | Kaam |
|---|---|
| Daily Report | Market mood, top sectors, kal kya karna hai |
| Ideas | Intraday, Short term, Long term ke setups, chart aur reasons ke saath |
| Trade Plan | Agle trading day ka plan: approve, edit, reject |
| Live Monitor | Live price, P&L, confirm, kill switch, mode, audit log |
| Journal | Har band trade apne aap aata hai. Tum note aur galti likhte ho. Hafte ka review: kaunsa rule chala, galtiyan kitne ki padi |
| Watchlist | Jin stocks par nazar rakhni hai, price alert ke saath. Alert ek baar aata hai |
| News | Companies ne NSE ko jo bataya, NSE ke apne summary me. Har ghante padha jaata hai, 30 din rakha jaata hai |
| PDF Reports | Saari PDF ek list me: dekho, download karo, ya "Send email" |
| Performance | Paper aur asli results alag, plan vs actual, aur FYERS account ke saare trades |
| Dashboard, Portfolio, Positions, Orders | Tumhara paisa aur FYERS account |
| Market, Stocks, ETFs, Options, Diversify | Research. Sectors ka score Stocks → Sectors me hai |
| Data & system | Data, jobs, errors. Har job yahan se dobara chala sakte ho |
| Settings | Capital, risk, time, holidays, alerts, FYERS, PIN |

Trading capital (Settings) aur Portfolio page ka paisa alag hain: Portfolio tum haath se bharte ho.

### PDF email par bhejna

Settings → Notifications me To, SMTP host, port, user aur password bharo. Gmail ke liye: host `smtp.gmail.com`, port `587`, user tumhara
Gmail, aur password ki jagah [App Password](https://myaccount.google.com/apppasswords) (normal password nahi chalta). Phir PDF Reports page par
"Send email" dabao. PDF apne aap email nahi hoti, sirf button dabane par. Daily PDF shaam ke data ke saath banti hai, weekly Saturday 09:00 par.

## Dikkat aaye to

| Dikkat | Kya karein |
|---|---|
| "Data not available" ya "The data is old" | Data & system me dekho kaunsi file nahi aayi. Worker chal raha hai? "Download the day's NSE data" chalao |
| "The trader is not running" | `make dev-trader`. Server par: `docker compose logs trader` |
| "no live prices" | FYERS login khatam. Settings → FYERS se dobara login karo |
| Koi plan nahi bana | Mood weak hai, koi setup pass nahi hua, ya rule backtest me loss me hai. Ideas page par reason likha hai |
| Plan SKIPPED hua | Trade Plan me History kholo. Aam reason: gap up, price zone se bahar, loss limit |
| "not known whether FYERS took the order" | FYERS app me khud dekho. Ye app wahi order dobara nahi bhejta, sirf dhoondta hai |
| Plan FAILED, shares abhi bhi hain | FYERS app se khud becho. Ye app us position ko ab nahi dekhta |
| Setting badli par ideas wahi hain | Data & system me "Make the next day's ideas and drafts again" chalao |
| "email is not set up" ya "email failed" | Upar "PDF email par bhejna" dekho. Gmail me App Password hi lagta hai |
| Watchlist ka alert late aaya | Live alert ke liye FYERS login aur trader chahiye. Warna shaam ke data se check hota hai |
| Redis error | Redis chalu karo, phir `make dev` |

## Data

Sab NSE ki apni files se. Har file jaisi aayi waisi `backend/data/nse/` me rakhi jaati hai. Trading din par 18:30 se 22:00 tak har 15 minute
me missing files maangi jaati hain, phir 22:45 aur 07:15 par. 22:00 tak na aaye to alert aata hai, aur purani file kabhi nayi ki jagah
nahi lagti. NSE ki holidays roz padhi jaati hain. Special session ya badlav Settings → Calendar me dalo.

Backtest me ye nahi hai: purani ASM/GSM list, results ki purani dates, aur (intraday me) NIFTY VWAP ka rule. Charges ke rates
`backend/app/backtest/costs.py` me hain. Apne contract note se milao.

NSE ki website ki terms is data par lagti hain. Apni research alag baat hai. Ise republish karne, bechne, ya doosron ka paisa trade karne
se pehle NSE ka data licence lo.

## Development

```bash
make check      # ruff, eslint, tsc, pytest, vitest
make docker     # Redis, API, worker aur trader Docker me
```

API docs (unlock ke baad): http://127.0.0.1:8000/api/docs. Code kaise bana hai: [CLAUDE.md](CLAUDE.md). Aage ka plan:
[docs/ROADMAP.md](docs/ROADMAP.md). Server par lagana: [docs/DEPLOY.md](docs/DEPLOY.md).
