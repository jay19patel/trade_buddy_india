# TradeBuddy India: Audit Report

Date: 2 Jan 2027. Commit: `851ecae` (branch `dev`). Code mein koi badlav nahi kiya gaya.
Paths, jab tak alag na likha ho, `backend/app/` ke andar hain.

## Fix status (2 Jan 2027)

Neeche ki report fix se **pehle** ki hai, file:line bhi purane code ke hain. Fix ke baad ka output: `audit/repro_output_after.txt`, screenshots: `audit/screenshots/after-*`.

| ID | Status |
|---|---|
| F-01, F-03, F-05, F-06, F-07, F-09 | Fixed, tests ke saath |
| F-02 | **Aadha.** Market khulne se 30 minute pehle se har 15 minute alert, aur price na mile tab bhi stop lagta hai. Login ke bina stop abhi bhi nahi lagta: GTT chahiye, aur FYERS docs ye nahi batate ki GTT se nikla order kaise pehchana jaye |
| F-04 | Fixed: split aur bonus. Rights/demerger mein sirf alert |
| F-08 | Fixed. Ye report se zyada gambhir tha: pause khud ko badhata rehta tha aur khatam nahi hota tha. Ab trader 60 second mein lautta hai |
| F-10, F-11 | Fixed: real mode ke liye pahuncha hua test email; real paisa sirf kamane wali strategy par (SEMI mein 1 share ka test chalega) |
| F-12 | Fix nahi: 1 share ke asli test se hi pata chalega |
| F-13 | Semi aur live mode mein 08:45 check FYERS se DDPI padhta hai |
| F-14, F-16, F-17, F-19, F-22, F-24, F-26, F-29, F-33 | Fixed |
| F-15 | Entry 10:00 ki jagah 09:20. Backtest open par kharidta hai, 5 minute ka farak bacha hai |
| F-18 | File permission 600. Secrets encrypt nahi kiye: key bhi usi server par hoti |
| F-20 | Nahi kiya: paisa kam ho to FYERS khud order mana karta hai |
| F-21 | F-01 ke baad zaroorat nahi: app ab bechi na ja saki position ko FAILED nahi karta |
| F-23 | Win rate ab charges ke baad ka hai. Slippage naapna aur trades ka jhund (ek hi hafte ke) baaki |
| F-25 | Roz 03:30 ka backup, 3 copy. Server ke bahar bhejna tumhe karna hai |
| F-27 | Faisla tumhara: NSE ki terms |
| F-28 | Dashboard packages update. Python mein version pinned nahi hai, naya install naya version lega |
| F-30, F-32 | Chhod diye: abhi values sahi hain, sirf cleanup |
| F-31 | Tumhe karna hai: bot token revoke karo, `.env` se Telegram ki do lines hatao |

## 1. Verdict

**Nahi, abhi real money ke liye ready nahi hai. Paper trading ke liye theek hai.**
1. Pehle 5 P0 theek hon (F-01 se F-05): abandoned position, subah stop na lagna, galat day-loss limit, bonus/split par galat sale, stop ki galat quantity.
2. Phir P1 mein F-06 se F-13, aur 1 share ka asli test order.
3. Sabse badi baat code ki nahi hai: `docs/ROADMAP.md` ke hisaab se kisi bhi strategy ne held-out period mein paisa nahi kamaya. Bugs theek hone ke baad bhi real money ka reason abhi nahi hai.

## 2. Scorecard

| Perspective | Score | Ek line mein |
|---|---|---|
| Trader | 6 | Entry, gap aur target rules saaf hain; circuit limit aur corporate action handle nahi |
| Risk manager | 5 | Har entry `risk.refuse` se guzarti hai, par day-loss ka number galat hai |
| Order execution | 6 | Duplicate order se bachav bahut achha; exit reject hone par position chhoot jati hai |
| Market data | 8 | File ki date check, split adjustment, raw copy; ek-ek stock ka stale price nahi pakadta |
| Quant | 6 | Look-ahead nahi mila, costs sahi; entry time live se alag aur edge abhi sabit nahi |
| Backend | 7 | Saaf code, 243 tests pass; ek plan ki error poora tick rok deti hai |
| Security | 7 | 73 mein se sirf 3 routes public; secrets DB mein plain text, login lockout ka DoS |
| Operations | 5 | Restart recovery achhi; trader marne par din mein koi alert nahi, backup manual |
| Compliance | 6 | Static IP aur rate ka khayal hai; NSE site se automated download ki terms ek risk hain |
| UI/UX | 7 | Saaf aur tez; "Live" aur "Running" purane data par bhi hare rehte hain |
| Product | 7 | Roz ka flow poora hai; feed status aur broker reconcile view nahi |

## 3. System map

Ek trade ka poora safar (sab paths `backend/app/` ke andar):

| Step | File aur function | Kya hota hai |
|---|---|---|
| Market data (EOD) | `nse/sync.py: sync, fetch` -> `nse/datasets.py` | NSE files, file ke andar ki date check, `EquityDay` mein store |
| Research | `research/compute.py: rebuild`, `research/prices.py: load/adjust` | split/bonus adjusted bars, `Metric` table |
| Signal | `strategies/*.py: decide` <- `research/ideas.py: build` | Nifty 500 par ideas, `ideas.size` se quantity |
| Plan | `plans.py: draft, add, edit, approve` | DRAFT -> APPROVED (owner ya AI agent) |
| Live quote | `trader.py: Feed.quotes` -> `brokers/fyers.py: quotes` | har 3 second REST polling (broker WebSocket nahi hai) |
| Trigger | `trader.py: tick, _armed` -> `triggers.py: enter` | ARMED -> TRIGGERED |
| Risk check | `risk.py: refuse` | switch, day loss, positions, sector, capital |
| Order | `trader.py: _triggered, _send` -> `brokers/paper.py` ya `brokers/fyers_orders.py: place` | key pehle DB mein, phir order |
| Real copy | `trader.py: _copy` -> `plans.py: copy` | paper fill ke baad hi real order |
| Fill | `trader.py: _entry, _refresh` -> `look` | ORDER_PLACED -> OPEN, partial fill bhi |
| Position | `trader.py: _position, _stop, _outside` -> `triggers.py: leave` | DAY SL-M broker par, target/time app dekhta hai |
| P&L | `trader.py: _done` -> `backtest/costs.py: charges`; live `risk.py: pnl_of, state` | CLOSED, charges estimate |
| UI | `api/routes/trade.py: live` -> `plans.py: live` -> `frontend/src/app/(dashboard)/monitor/page.tsx` | Live Monitor |

Processes: FastAPI, Celery `data` worker + beat, Celery `quick` worker, `app.trader`, Redis (sirf queue), SQLite (WAL).

**Tests (scratch copy mein chalaye):** backend 243 pass, frontend 14 pass, ruff, tsc aur eslint saaf.

**Haath se check kiye trades:** quantity, charges aur P&L alag likhe formula se nikale, phir API se milaye. Charge rates FYERS ki list se match karte hain.

| Trade | Qty | Entry -> exit/last | Charges | P&L haath | P&L API |
|---|---|---|---|---|---|
| ITC (closed) | 10 | 297.25 -> 285.36 | 41.86 | -160.76 | -160.76 |
| TCS (closed) | 10 | 2506.00 -> 2631.30 | 119.00 | 1134.00 | 1134.00 |
| SBIN (open) | 20 | 1102.10 -> 1070.00 | 110.32 | -752.32 | -752.32 |
| INFY (open) | 12 | 1052.52 -> 1074.00 | 90.32 | 167.44 | 167.44 |

Ye maine banaye sample trades hain, asli trades nahi. Intraday charges bhi match hue (40 @ 500 -> 495: 21.13). Idea sizing bhi: PPLPHARMA qty 49 dono taraf.

## 4. Findings

Har "script X" ka matlab `audit/repro.py` ka case X hai; output `audit/repro_output.txt` mein hai. Usme broker nakli hai.
CONFIRMED ka matlab: script se reproduce hua, ya code path poora padhkar pakka hua. Asli FYERS par kuch test nahi hua.

### P0

| ID | Perspective | File:line | Problem | Asli trade mein kya hoga | Fix | Effort | Status |
|---|---|---|---|---|---|---|---|
| F-01 | Execution | `trader.py:329-337`, `brokers/fyers_orders.py:50` | Exit se pehle broker ka stop cancel hota hai. Exit 3 baar reject ho to plan `FAILED` ho jata hai aur app dekhna band kar deta hai. 429 aur login error bhi "rejected" gine jate hain | Stock lower circuit ke paas hai. Exit limit price se 1% neeche hai, yaani band ke bahar: reject. Kareeb 10 second mein stop bhi gaya, app bhi gaya, shares abhi bhi haath mein | Limit ko circuit band ke andar rakho; reject par stop wapas lagao; 429/login ko rejection mat gino; position ko kabhi chhodo mat, sirf alert do | M | CONFIRMED (script A, B) |
| F-02 | Operations | `trader.py:374-392`, `brokers/account.py:62` | Broker stop sirf DAY ka hai aur har subah FYERS login ke baad hi dobara lagta hai. Login roz manual hai | Owner subah login bhool gaya: swing position poore din bina stop ke. Sirf alert jata hai, aur email default mein off hai | Overnight positions ke liye FYERS GTT stop (pehle API mein check karo); tab tak 09:00 par login na ho to baar-baar alert | M | CONFIRMED (script H) |
| F-03 | Risk | `risk.py:78-94` | "Day" P&L mein open position ka entry se ab tak ka poora P&L aata hai, aaj ka nahi. Closed trade ka bhi poora P&L | Aaj ₹4,000 ka nuksan, par purane profit ki wajah se +₹3,912 dikha aur limit nahi lagi. Ulta bhi: purana loss bina aaj ke move ke trading rok deta hai | Aaj ka P&L pichhle close se nikalo (jo position aaj khuli, uska entry se) | M | CONFIRMED (script D) |
| F-04 | Trader | `trader.py:287-342`, `triggers.py:82` | Open position ke stop, target aur quantity bonus/split par adjust nahi hote | 1:1 bonus ke ex-date par price aadha: app "stop" samajhkar bech deta hai, -₹5,080 ka jhootha loss likhta hai. Bonus wale shares app ko pata hi nahi | Ex-date se pehle position par flag; us din auto exit roko, ya NSE ke factor se stop/target/qty badlo | M | CONFIRMED (script E) |
| F-05 | Execution | `trader.py:374-389` | Stop aadha bhar chuka ho to app use cancel karke naya stop lagata hai, par cancel ke dauran bike shares dobara nahi ginta | 100 mein se 70 bik gaye, naya stop 30 ki jagah 60 ka. Intraday mein short position ban sakti hai. Chance kam hai: kuch second ki race, agle look par theek ho jata hai | Cancel ke baad `held` dobara gino; bharte hue stop ko cancel mat karo | S | CONFIRMED (script C) |

### P1

| ID | Perspective | File:line | Problem | Asli trade mein kya hoga | Fix | Effort | Status |
|---|---|---|---|---|---|---|---|
| F-06 | Backend | `trader.py:139-144`, `brokers/fyers_orders.py:34` | Loop sirf `BrokerError` pakadta hai. Koi aur error poora tick rok deti hai. Asli raasta: FYERS ka naya status `KeyError` deta hai | Ek stock ki ajeeb order row se baaki sab positions ke target, time aur stop exit ruk jate hain, har 3 second | Har plan ke liye `except Exception`, log aur alert; `SAYS` mein anjaan status ko `BrokerError` banao | S | CONFIRMED (script G, G2) |
| F-07 | Risk | `risk.py:61-69` | "Stop and sell everything" sirf `OPEN` plans ko bechta hai | Jo buy order usi pal bhar raha tha, wo baad mein `OPEN` hokar pada rehta hai | `ORDER_PLACED` par bhi `close_asked` lagao | S | CONFIRMED (script F) |
| F-08 | Execution | `brokers/account.py:59-76` | Ek 429 ke baad 5 minute tak app ka har FYERS call band, aur ye pause UI, watchlist aur trader mein common hai | Dashboard ki wajah se limit lagi to trader 5 minute tak na price dekh sakta hai, na bech sakta hai | Exit ke liye alag raasta; UI ke calls kam priority par | M | CONFIRMED (code) |
| F-09 | Operations | `morning.py:43`, `plans.py:284` | Trader ka heartbeat sirf 08:45 par check hota hai. Uske baad bas UI mein dikhta hai | Trader 11 baje mar gaya: target aur time exit nahi honge, koi message nahi aayega | Market hours mein `quick` worker har 2 minute heartbeat dekhe aur alert bheje | S | CONFIRMED (code) |
| F-10 | Operations | `settings.py:26`, `risk.py:39-49` | Email default mein off hai, aur real mode on karte waqt ye check nahi hota | "ACT NOW in FYERS" jaisa alert sirf dashboard par rahega | Real mode ke liye ek successful test alert zaroori karo | S | CONFIRMED (code) |
| F-11 | Quant/Risk | `risk.py:39-49`, `plans.py:99,119` | Real mode ke liye 30 din ka paper chahiye, profit nahi. Semi mode ko paper days bhi nahi chahiye. Untested strategy draft hoti hai, aur `add_idea` haarne wali ko bhi plan mein daal deta hai | Jis strategy ka record negative hai, uspar asli paisa lag sakta hai | Real copy se pehle: strategy tested ho, `paused` na ho, paper result positive ho | S | CONFIRMED (code) |
| F-12 | Execution | `brokers/fyers_orders.py:41-45` | Stop SL-M hai. FYERS API par SL-M ab MPP (price protection) ke saath jata hai, yaani limit jaisa | Tez girawat mein stop trigger hokar bhi adhoora reh sakta hai. App chal raha ho to khud bechta hai, band ho to nahi | FYERS se MPP band pucho; 1 share par test karo | M | SUSPECTED |
| F-13 | Execution | `docs/ROADMAP.md` stage 4; code mein check nahi | Delivery shares bechne ke liye DDPI/eDIS chahiye. Code ise check nahi karta | Overnight stop aur exit dono reject, phir F-01 ho jata hai | Real mode se pehle checklist; pehli rejection par saaf message | S | SUSPECTED |
| F-14 | UI | `frontend/src/app/(dashboard)/monitor/page.tsx:119,122` | "Live" badge hamesha hara hai; "Running" FYERS login ke bina bhi hara. Feed ka status kahin nahi | 3 ghante purana price "Live" ke saath dikha (screenshot). Owner samjhega sab theek hai | Price 30 second se purana ho to "STALE"; alag "FYERS feed" tile | S | CONFIRMED (screenshot) |
| F-15 | Quant | `core/models.py:405`, `backtest/engine.py:37` | Backtest agle din ke open par kharidta hai, live 10:00 baje | Backtest ke odds us trade ke nahi hain jo asal mein hota hai | Trigger 09:15-09:20 karo, ya 5-minute data par 10:00 ki entry test karo | M | CONFIRMED (code) |
| F-16 | Market data | `trader.py:182-188` | Stale check sab stocks ko milakar hota hai | Ek halted stock ka purana price chalta rahega jab tak baaki hil rahe hain | Har stock ka `tt` (last trade time) check karo | S | CONFIRMED (code) |

### P2

| ID | Perspective | File:line | Problem | Asar | Fix | Effort | Status |
|---|---|---|---|---|---|---|---|
| F-17 | Security | `api/routes/auth.py:61` | 30 galat PIN (kisi bhi IP se) ke baad owner bhi 5 minute lock | Bahar wala owner ko kill switch se door rakh sakta hai | Jis browser mein purana valid cookie ho use chhoot do; ya VPN ke peeche rakho | M | CONFIRMED (`audit/lockout_check.py`) |
| F-18 | Security | `core/db.py`, `brokers/account.py:103` | FYERS secret, token, SMTP password DB mein plain text; file permission 644 | Server ka koi bhi user ya backup file secrets de sakti hai | DB aur `.before-*.db` par 600; secrets encrypt | S | CONFIRMED |
| F-19 | Security | `api/routes/auth.py:39` | Session cookie par `Secure` flag nahi | HTTP par cookie leak ho sakti hai | Production mein `secure=True` | S | CONFIRMED |
| F-20 | Risk | `risk.py:127` | Capital ek settings number hai; FYERS ka asli balance nahi dekha jata | Order margin ki kami se reject | Entry se pehle available funds dekho | S | CONFIRMED |
| F-21 | Risk | `risk.py:87-94` | `FAILED` plan (jisme shares ho sakte hain) exposure aur day P&L se gayab | Limit asli risk se kam dikhati hai | `held > 0` wale FAILED ko gino | S | CONFIRMED |
| F-22 | Execution | `trader.py:344-360` | Real position manage karne se pehle FYERS ki poori order book padhi jati hai; ek row na padhi jaye to us look mein exit nahi | F-06 jaisa, par sirf real positions | Kharab row chhodo aur alert do | S | CONFIRMED (code) |
| F-23 | Quant | `backtest/engine.py:30`, `costs.py:16` | 30 trades "kaafi" maan liye jate hain, chahe sab ek hi hafte ke hon; slippage 0.05% andaza hai; win rate costs se pehle ka hai | Odds zyada bharose wale lagte hain | Alag-alag hafte gino; paper fills se slippage napo; label theek karo | M | CONFIRMED |
| F-24 | Trader | `trader.py:409-415` | Holding days `EquityDay` se gine jate hain | Ek din ki file na aaye to position ek din zyada rukti hai | Trading calendar se gino | S | CONFIRMED |
| F-25 | Operations | `docs/DEPLOY.md` | Backup haath se hai, restore test nahi, aur usi server par | Disk gayi to open trades ka record gaya | Roz automatic backup, server ke bahar | S | CONFIRMED |
| F-26 | UI | `frontend/src/components/trade/shared.tsx`, `header.tsx` | Kill switch aur P&L sirf Monitor page par; keyboard se 28 Tab; button contrast 3.0 | Emergency mein der | Header mein STOP aur P&L; "skip to content" | S | CONFIRMED |
| F-27 | Compliance | `nse/client.py` | NSE ki website se automated download; search result ke hisaab se NSE terms ise mana karti hain | Block ya legal risk | Neeche compliance dekho; NSE se pucho ya licensed data lo | M | SUSPECTED |
| F-28 | Security | `frontend/package-lock.json`, Python env | `npm audit`: es-toolkit (high), semver (moderate). `pip-audit`: filelock, pillow par CVE | Is app mein exploit ka raasta nahi dikha | `npm audit fix`; filelock aur pillow update | S | CONFIRMED |

### P3

| ID | File:line | Problem | Fix |
|---|---|---|---|
| F-29 | `frontend/src/lib/format.ts:66` | Order aur audit log ka time browser ke timezone mein, IST nahi | `timeZone: "Asia/Kolkata"` |
| F-30 | `trader.py:84`, `brokers/fyers_orders.py:20` | NIFTY expiry (last Tuesday) aur tick size code mein fixed. Lot size aur session timing fixed nahi hain | FYERS symbol master se lo |
| F-31 | `.env` lines 10-13 | Purane Telegram token aur chat id ki entries bachi hain, code ab use nahi karta (value nahi dekhi) | Bot token revoke karke hatao |
| F-32 | `journal.py:17` | Mistake keys Hinglish mein, UI English mein | Migration ke saath badlo, ya chhod do |
| F-33 | `market/calendar.py` | Weekend ka special session owner ko khud dalna padta hai | Morning check mein yaad dilao |

Git history mein common secret patterns (API key, Telegram token, JWT, private key) nahi mile; `.env` kabhi commit nahi hui.

### Compliance

| Niyam | Source | App ki sthiti |
|---|---|---|
| Framework 1 April 2026 se laagu | [FYERS support](https://support.fyers.in/portal/en/kb/articles/what-are-the-new-sebi-rules-for-retail-algo-trading-from-april-01-2026) | - |
| Order sirf registered App ID aur static IP se | wahi page | Settings mein IP dikhta hai; register owner ko karna hai |
| Max 10 orders per second | wahi page | Theek: ek-ek request, 0.35 second pause |
| Roz 2FA login | wahi page | Theek: login 06:30 par khatam mana jata hai |
| Market order MPP mein badalta hai, SL-M bhi | wahi page, [FYERS community](https://fyers.in/community/t/no-more-stop-market-orders-from-api/13689) | F-12 |
| Naye app ka type 200 | [FYERS troubleshooting](https://support.fyers.in/portal/en/kb/articles/how-to-troubleshoot-api-order-placement-restrictions-sebi-algo-rules) | Code ise check nahi karta; test karna hoga |
| SEBI circular 4 Feb 2025 | [SEBI](https://www.sebi.gov.in/legal/circulars/feb-2025/safer-participation-of-retail-investors-in-algorithmic-trading_91614.html) | Sirf header khula, niyam VERIFY NAHI hue |
| 10 OPS se neeche registration nahi, generic algo ID tag | [NSE FAQ](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/FAQ_Retail_Algo_03112025_NSE.pdf), [Zerodha summary](https://zerodha.com/z-connect/general/a-comprehensive-overview-of-nses-circular-on-the-new-retail-algo-trading-framework) | NSE PDF nahi khula; search summary par aadharit, VERIFY NAHI |
| NSE website se automated data collection mana | [NSE Terms](https://www.nseindia.com/static/nse-terms-of-use) | Page nahi khula; search summary par aadharit, VERIFY NAHI. F-27 |
| Charges | [FYERS list](https://fyers.in/charges-list.md) | `costs.py` ke rates match |

## 5. UI review

App paper mode mein chala: scratch DB, asli NSE data, FYERS login nahi, sample trades. 21 pages, desktop 1440px aur mobile 390px. Screenshots `audit/screenshots/` mein (`<page>-desktop.png`, `<page>-mobile.png`).

**5 second test (Monitor):** mode haan, P&L haan (par F-03 ki wajah se galat ho sakta hai), open positions haan, risk used haan, **feed status nahi**. Baaki pages par sirf mode dikhta hai.

**Har jagah achha:** pages 50-700 ms mein khule (local), console error nahi, mobile par page ki sideways scroll nahi, ₹1,57,600 format, +/- sign aur arrow (sirf colour nahi), loading/empty/error states. Mode badalne aur STOP par confirmation hai. Chhote buttons (28px se kam) mobile par kai jagah hain, sabse zyada Options aur ETFs par.

| Page | Score | Reason | Top fixes |
|---|---|---|---|
| Live Monitor | 6 | Layout saaf, par purane data par "Live" aur "Running" | 1. Feed tile 2. STALE badge 3. Backend band ho to numbers dhundhle karo (`monitor-backend-down-desktop.png`) |
| Trade Plan | 8 | Risk, reward, qty sab card par | 1. Card par "Not validated" badge 2. Expected move ke saath costs 3. Mobile par approve button upar |
| Idea detail | - | Alag screenshot nahi liya, sirf code padha | - |
| AI Agents | 8 | Kharcha, limit aur status saaf | 1. Off hone par page chhota karo 2. "46.5h" ki jagah din/time 3. Log aur faisle jodo |
| Portfolio | 7 | Khaali state achhi hai; bhara hua nahi dekha | 1. FYERS holdings se bharo 2. Positions se farak upar likho 3. Routine ko collapse karo |
| Positions | 7 | Demo data saaf likha hai | 1. App ke trade aur bahar ke trade alag dikhao 2. Mismatch warning 3. Mobile par P&L column pehle |
| Orders | 8 | Status aur rejection reason saaf | 1. IST 2. Plan ka link 3. Date filter |
| Performance | 7 | Paper aur real alag | 1. Default "Today" ki jagah 30 days 2. 2 trades par chart mat dikhao 3. Nifty se tulna |
| Journal | 8 | "30 se pehle judge mat karo" bahut achha | 1. Plan vs actual link 2. Filter 3. Save ka feedback |
| PDF Reports | 7 | Seedha aur saaf | 1. Preview 2. Search 3. Kam jagah lo |
| Market | 8 | Jaldi samajh aata hai | 1. Breadth bar poori width ka karo 2. Chart par axis 3. Mobile par chhote cards |
| Stocks | 8 | "Not backtested" likha hai | 1. Symbol column sticky 2. Mobile par kam columns 3. Aakhri column kat raha hai |
| Stock detail | 8 | Candles saaf, adjusted likha hai | 1. Plan ke stop/target chart par 2. Axis par saal kat raha hai 3. Index links kam karo |
| Heatmap | 8 | Number aur colour dono | 1. Legend 2. Mobile labels 3. Keyboard focus |
| Indices | 7 | Dense par upyogi | 1. Columns kam 2. "1Y -" chhupao 3. Mobile |
| ETFs | 8 | NAV se premium ka warning achha | 1. Bade tap targets 2. Saal ka data 3. Filter yaad rakho |
| Options | 7 | Chain saaf | 1. ATM par auto-scroll 2. Mobile par strike sticky 3. Bade tap targets |
| News | 7 | Filter theek | 1. "Abhi padho" button yahin 2. Time IST 3. Plan stocks upar |
| Diversify | 6 | Result dekhe bina khaali page | 1. Default result 2. Holdings se bharo 3. Portfolio page mein jodo |
| Notifications | 7 | Saaf | 1. Severity filter 2. Trade alerts upar 3. Description mein trade alerts likho |
| Data & system | 8 | Har job ka time aur status | 1. Backup status 2. DB/disk size 3. Error wale jobs upar |
| Settings | 8 | Tabs saaf | 1. Alert test zaroori (F-10) 2. Real-money checklist 3. Mobile par Security tab chhup raha hai |

## 6. Jo achha hai, mat chhedo

- Order key pehle DB mein, phir broker ko; timeout par dobara nahi bhejta, look up karta hai.
- Real order ka ek hi darwaza (`trader.broker`), aur entry se pehle `risk.refuse` har raaste par.
- `plans.move` atomic status change aur audit log.
- NSE file ki andar wali date ka check, 70% rows rule, raw file rakhna.
- Split/bonus adjustment (research mein), delisted stocks backtest mein, same-day stop ko pehle maanna.
- Strategy ka `decide()` backtest aur live dono mein ek hi hai.
- Backtest record na ho to "Not validated" likhna.
- AI agents price, size ya real money nahi chhoo sakte.
- Ek hi trader process (file lock), migration se pehle DB copy, WebSocket reconnect.

## 7. Improvements (bugs nahi), impact ke hisaab se

| # | Kya | Impact | Effort |
|---|---|---|---|
| 1 | Nayi strategy research; jab tak edge na mile, paper hi | Bahut zyada | L |
| 2 | Broker reconcile screen: app ke shares vs FYERS ke shares | Zyada | M |
| 3 | "Real money checklist" page: login, alert, DDPI, static IP, PIN, backup | Zyada | S |
| 4 | Telegram ya phone push, email ke saath | Zyada | S |
| 5 | FYERS WebSocket, REST polling ki jagah | Medium | M |
| 6 | Paper fills vs asli quotes se slippage napna | Medium | M |
| 7 | Diversify ko Portfolio mein milao; menu chhota | Kam | S |

## 8. Fix order

1. **F-01, F-05, F-06, F-07**: sab `trader.py`/`risk.py` ke exit raaste mein hain. Inme position bina protection ke reh jati hai. `audit/repro.py` ke cases ko tests bana do.
2. **F-03**: iske bina daily loss limit par bharosa nahi.
3. **F-02, F-09, F-10**: login, trader aur alert ek saath, kyunki ek ke bina doosra kaam ka nahi.
4. **F-04**: bonus/split.
5. **F-11**: code se hi losing strategy ko real money se roko.
6. **F-14, F-16, F-08**: stale data aur pause.
7. **F-12, F-13**: 1 share ka hand-confirmed test, contract note se charges milao. Ye tumhe khud karna hoga.
8. **F-15, F-23**: backtest ko live jaisa karo, phir strategies dobara naapo.
9. Baaki P2 aur P3.

## 9. Kya check nahi ho paya

- **Asli FYERS:** login nahi tha. Quotes, order format, tag, GTT, MPP aur DDPI sirf code aur docs se dekhe.
- **Backtest ke numbers:** ROADMAP ke nateeje maine dobara nahi chalaye. Mere paas kareeb 100 sessions ka data tha, 747 din chahiye the.
- **Market hours:** audit Saturday ko hua, isliye live tick, pre-open aur closing auction nahi dekhe.
- **NSE FAQ, NSE Terms, SEBI circular ka text:** pages nahi khule. Real money se pehle khud padho.
- **Production server aur Vercel:** sirf `docs/DEPLOY.md` padha.
- **AI agents:** model key nahi thi, sirf code aur tests dekhe.
- **Bhara hua Portfolio aur Diversify result, idea detail aur sector detail page:** screenshot nahi liya.
- **Server, Redis ya DB ko chalte trade ke beech maarna:** nahi kiya; code aur restart wale tests par bharosa kiya.
