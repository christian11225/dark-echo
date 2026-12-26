# Dark Echo 🌒

**An idle hacker RPG that runs in your browser.** Build a passive-income
script empire while you sleep, then jack into targeted systems in turn-based
tactical hack sessions where every action costs AP and raises your trace.

Works on desktop and mobile — fully touch-friendly, no typing required
in-game. Dark terminal aesthetic included at no extra charge.

```
Your scripts earn while you sleep. The real score takes nerve.
```

## Gameplay

**Two intertwined loops:**

1. **Idle layer** — buy scripts (port scanners, credential harvesters, botnet
   nodes…) that generate credits and data 24/7, including offline (up to 8h,
   extendable via skills).
2. **Active layer** — pick a target and hack it turn-by-turn. Spend AP on
   exploits (firewall damage, but +trace), stealth moves (−trace) and utility
   (port scans reveal weaknesses). Breach the firewall before your trace hits
   100% or the turn limit expires.

**Progression:**
- Infinite levels → skill points → three skill branches: **Black Hat**
  (damage), **Ghost** (stealth), **Architect** (idle economy)
- Research new exploits and stealth moves with data
- **Heat** system: aggressive hacking attracts attention; at 100% the police
  raid you
- **Prestige** ("Burn Identity"): reset your level for a permanent output
  multiplier — infinitely repeatable
- Handcrafted targets from script-kiddie blogs to The Black Vault, followed by
  **infinitely scaling procedural endgame targets**

## Tech stack

- **Backend:** Python · FastAPI · SQLite (WAL) · PBKDF2 password hashing
- **Frontend:** vanilla HTML/CSS/JS — no build step, no frameworks
- **Auth:** session cookies (HttpOnly) + **Cloudflare Turnstile** on login
- **Accounts:** closed registration — the first admin is created from env
  vars; additional accounts only via the admin panel at `/admin`

## Self-hosting

### Requirements
- Python 3.11+
- A reverse proxy (Caddy/nginx/Cloudflare Tunnel) for HTTPS

### Install

```bash
git clone https://github.com/christian11225/dark-echo.git /opt/dark-echo
cd /opt/dark-echo
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
```

### Configuration (environment variables)

Copy `deploy/dark-echo.env.example` to `/etc/dark-echo/dark-echo.env`:

| Variable | Required | Description |
|---|---|---|
| `ADMIN_USERNAME` | first run only | Username of the initial admin account |
| `ADMIN_PASSWORD` | first run only | Password of the initial admin account |
| `TURNSTILE_SITEKEY` | recommended | Cloudflare Turnstile sitekey for the login widget |
| `TURNSTILE_SECRET` | recommended | Cloudflare Turnstile secret (server-side verify) |
| `DARKECHO_DB` | no | SQLite path (default `/var/lib/dark-echo/dark-echo.db`) |
| `COOKIE_SECURE` | no | `1` (default) to mark session cookies `Secure` (HTTPS) |

### Run

```bash
# systemd (see deploy/dark-echo.service)
systemctl enable --now dark-echo

# or manually
./venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8096
```

Then point your reverse proxy at `127.0.0.1:8096` and visit `/login`.
Log in with the admin account from your env vars, then create player accounts
via **Admin → Create Account**. Public registration does not exist.

## Project layout

```
app/
├── main.py            # FastAPI routes (auth, game API, admin API)
├── database.py        # SQLite: users, sessions, game states
├── auth.py            # Turnstile verification
├── game/
│   ├── content.py     # exploits, scripts, skills, targets (all game data)
│   ├── state.py       # player state, XP/level curves
│   ├── engine.py      # idle generation, market, skills, heat, prestige
│   └── hack.py        # turn-based tactical hack engine
└── static/            # login.html, index.html, admin.html, css, js
deploy/                # systemd unit + env example
```

## License

MIT — see [LICENSE](LICENSE).
