# Production deploy — tbapis.njtechstudio.in (engine) + Vercel (dashboard)

> The new system has not been deployed yet. The server set up below was running the earlier crypto engine from
> the `trading_system` branch. Moving it over: "Updating to new code".

How TradeBuddy's backend runs on the `nj-studio` server (Oracle Cloud, Ubuntu 26.04, ARM, `ssh nj-studio`), how it
was set up, and how to update and look after it. No secret is written down (the PIN lives only in the server's `.env`).

## What runs where

```
browser ──► Vercel: the dashboard (Next.js, `frontend/`)
              └─ /api/* ──(Vercel's own proxy, next.config.ts)──► https://tbapis.njtechstudio.in/api/*
browser ──wss──────────────────────────────────────────────────► https://tbapis.njtechstudio.in/ws

tbapis.njtechstudio.in = nginx :443 (Let's Encrypt) ──► engine 127.0.0.1:8000, a Docker container
                         nginx :80  ─► 301 to https (and the Let's Encrypt challenge)
```

| Piece | Where | How it runs |
|---|---|---|
| Dashboard | Vercel, project root `frontend/` | built and served by Vercel |
| Code | `/home/ubuntu/Projects/Celery-Strategies-Analysis` (branch `main`) | a git checkout |
| Backend, two workers, trader, Redis | five Docker containers | `docker compose up -d` (production: no code mount, no reload) |
| Database | Docker volume `celery-strategies-analysis_tradebuddy-data`, at `/data` in the container | survives rebuilds |
| Web server | nginx, `/etc/nginx/conf.d/tbapis.njtechstudio.in.conf` | systemd `nginx` |
| Certificates | `/etc/letsencrypt/live/tbapis.njtechstudio.in/` | certbot, renewed by `certbot.timer` |

The dashboard calls `/api` on its own Vercel address and Vercel forwards it to the engine, so the
session cookie belongs to the dashboard's site and no CORS is involved. The live socket cannot go
through that proxy: the dashboard asks `/api/auth/ws` where the socket is (the engine answers
`wss://tbapis.njtechstudio.in/ws`) and a one-time ticket into it, and connects there directly.

`vm.njtechstudio.in` is a separate site on the same nginx (`vm.njtechstudio.in.conf`) and shows the
static page in `/usr/share/nginx/html`; it has nothing to do with TradeBuddy.

Port 8000 listens on the server but the firewall only lets 22, 80 and 443 in, so the engine is
reachable only through nginx.

## One-time setup (already done — the steps, in order)

1. **DNS.** An `A` record `tbapis.njtechstudio.in → 130.210.42.110` (DNS only, not proxied).
2. **Firewall.** Port 443 opened on the server (`iptables`, saved in `/etc/iptables/rules.v4` so it
   survives a reboot) and in the Oracle Cloud security list (ingress TCP 80 and 443).
3. **Code.** `git clone https://github.com/jay19patel/Celery-Strategies-Analysis.git ~/Projects/Celery-Strategies-Analysis`,
   on `main`.
4. **`.env`.** Copied from `.env.example` with a new random `AUTH_PIN` (the example's `242425` is
   public), `chmod 600 .env`:
   ```bash
   cd ~/Projects/Celery-Strategies-Analysis
   cp .env.example .env && nano .env     # set AUTH_PIN
   chmod 600 .env
   ```
5. **Backend.**
   ```bash
   docker compose up -d --build
   curl -s localhost:8000/api/health     # {"ok":true,...}
   ```
   Plain `docker compose` uses only `docker-compose.yml`. Never run `make docker` here: it adds
   `docker-compose.dev.yml`, which mounts the code and reloads the engine on every file change.
6. **Certificate.** First only the port-80 server block below (so Let's Encrypt can reach the
   challenge), then:
   ```bash
   sudo mkdir -p /var/www/certbot
   sudo certbot certonly --webroot -w /var/www/certbot -d tbapis.njtechstudio.in \
     --non-interactive --agree-tos --register-unsafely-without-email
   ```
   A deploy hook reloads nginx after every renewal: `/etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh`
   contains `systemctl reload nginx` (executable). `sudo certbot renew --dry-run` tests renewal.
7. **nginx.** The full site below, then `sudo nginx -t && sudo systemctl reload nginx`.
8. **Dashboard on Vercel.** New project from the GitHub repo, production branch `main`:
   - **Root Directory:** `frontend` (framework: Next.js, the defaults for build and output).
   - **Environment variable:** `BACKEND_URL` = `https://tbapis.njtechstudio.in` (Production and
     Preview). It is read when the dashboard is built, so change it only with a redeploy.
   - Do **not** set `NEXT_PUBLIC_WS_URL`: unset, the dashboard asks the engine where the socket is
     and gets a ticket for it, which is what a dashboard on another host needs.
   - No CORS setting on the engine: the browser never calls it across sites except the socket,
     which CORS does not cover.

## The nginx site

`/etc/nginx/conf.d/tbapis.njtechstudio.in.conf`:

```nginx
server {
    listen 80;
    server_name tbapis.njtechstudio.in;

    location /.well-known/acme-challenge/ { root /var/www/certbot; }
    location / { return 301 https://$host$request_uri; }
}

server {
    listen 443 ssl;
    http2 on;
    server_name tbapis.njtechstudio.in;

    ssl_certificate     /etc/letsencrypt/live/tbapis.njtechstudio.in/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/tbapis.njtechstudio.in/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    ssl_session_cache   shared:SSL:10m;
    add_header Strict-Transport-Security "max-age=31536000" always;

    client_max_body_size 5m;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;

    # The engine only: the dashboard runs on Vercel and reaches /api through its own proxy, /ws directly.
    location / { proxy_pass http://127.0.0.1:8000; proxy_read_timeout 120s; }
    location /ws {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 3600s;
    }
}
```

Why each part is there:

- **Everything to the engine.** This host serves the API and the socket and nothing else; the
  dashboard lives on Vercel.
- **`/ws` repeats `Host` and `X-Forwarded-*`.** A `location` that sets any `proxy_set_header` inherits
  none from the server block. The engine builds the socket's address from `Host` and
  `X-Forwarded-Proto` (`/api/auth/ws` answers `wss://tbapis.njtechstudio.in/ws`), so without them
  the dashboard would be sent to `ws://127.0.0.1:8000/ws`.
- **`proxy_read_timeout 3600s` on `/ws`.** The live socket stays open; nginx's 60s default would cut it.
- **HSTS.** Browsers remember to use https only, for a year.

## Updating to new code

```bash
ssh nj-studio
cd ~/Projects/Celery-Strategies-Analysis
git pull
docker compose up -d --build
```

**Once, to move from the crypto engine:** first close every open position on Delta and switch its automatic
trading off; the new code neither knows nor watches them. The history was restarted, so `git pull` cannot
join the two:

```bash
docker compose down
git fetch origin && git checkout -B main origin/main
docker compose up -d --build
```

Then run the first download from Data & system. The database volume is reused: the PIN stays, the old
tables are left unread. On Vercel, set the production branch to `main`.

The dashboard deploys on its own: Vercel rebuilds it on every push to `main`.

The database is upgraded at start (Alembic, `backend/app/migrations/`), after a copy is made beside it as
`tradebuddy.db.before-<revision>.db`. The copy is as large as the database: delete it once the new version has
run well. To go back, stop everything, put the copy in place of `tradebuddy.db` and run the old code.

**Do not update while a position is open on a market day:** the trader is down for the build. It goes on where it was, but
a target or time exit in between is late. A real position's stop stays with FYERS.

**Real orders** need, in this order: weeks on paper; a FYERS "trading app" in place of the non-trading one, with this server's
address registered as its static IP; DDPI active in the FYERS account; email set up, with a test that arrived; a PIN of your own; `LIVE_TRADING=true` in `.env` and `docker compose up -d`.

## Day to day

| Task | Command |
|---|---|
| Is everything up? | `docker compose ps` · `systemctl status nginx` |
| Engine health | `curl -s localhost:8000/api/health` |
| Engine logs | `docker compose logs -f backend` (JSON lines; WARNING and ERROR are also on the System page) |
| nginx logs | `/var/log/nginx/access.log`, `/var/log/nginx/error.log` |
| Restart | `docker compose restart backend worker quick trader` |
| Nothing new is downloaded | `docker compose logs --tail 100 worker`, and the jobs on the Data & system page |
| Nothing is entered or sold | `docker compose logs --tail 100 trader`, and the notices on the Live Monitor |
| Change nginx | edit the `.conf`, then `sudo nginx -t && sudo systemctl reload nginx` |
| Certificates | `sudo certbot certificates` (renewal is automatic) |
| Change the PIN | on the Settings page (stored hashed in the database; the `.env` one is only the first) |

**Backups.** Every night at 03:30 the database is copied to `backups/` in the data volume, and the newest three are kept. They are on the same
disk as the database, so bring one to another machine regularly. They hold the FYERS login and the passwords: keep them private.

```bash
docker compose cp backend:/data/backups ~/backups/
```

**A copy right now** (consistent while the engine runs):

```bash
cd ~/Projects/Celery-Strategies-Analysis && mkdir -p ~/backups
docker compose exec backend python -c "import sqlite3; sqlite3.connect('/data/tradebuddy.db').backup(sqlite3.connect('/data/backup.db'))"
docker compose cp backend:/data/backup.db ~/backups/tradebuddy-$(date +%F).db
docker compose exec backend rm /data/backup.db
```

## Do not, on this server

- `make docker` — development mode (code mounted, reload on change). Use `docker compose up -d --build`.
- Leave `AUTH_PIN` at `242425`, or open port 8000 in the firewall.

## When something is wrong

| Symptom | Look at |
|---|---|
| Site does not load at all | `systemctl status nginx`; `sudo nginx -t`; DNS still points at 130.210.42.110 |
| Dashboard down | Vercel: the project's deployments and their logs |
| Dashboard loads, every call fails | `BACKEND_URL` on Vercel, then redeploy; `curl https://tbapis.njtechstudio.in/api/health` |
| 502 from tbapis | the engine: `docker compose ps`, `docker compose logs --tail 100 backend` |
| The dashboard says "Connecting…" for ever | the socket: `/api/auth/ws` must answer `wss://tbapis.njtechstudio.in/ws`; check the `/ws` block's headers and that `NEXT_PUBLIC_WS_URL` is not set on Vercel |
| Login loops back to the PIN page | clear the dashboard site's cookies |
| "env file ... .env not found" | step 4 above: the `.env` is per server and not in git |
| Certificate warning | `sudo certbot renew` then `sudo systemctl reload nginx` |

Earlier versions of both nginx sites (the one that also served the dashboard included) are kept in `/root/nginx-backups/` (outside `conf.d`, so nginx
does not load them).
