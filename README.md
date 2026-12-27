# Dark Echo 🌒 — DEPRECATED

> [!WARNING]
> **This project is deprecated and the production service is offline.**
> Dark Echo has been replaced by **[Breach](https://github.com/christian11225/breach)**.
> **Play Breach at https://christianhoek.nl** (alias: https://game.christianhoek.nl).
> This repository is preserved for reference only; new development happens in Breach.

**A tactical hacker idle RPG that runs in your browser.** Build a passive-income
script empire while you sleep, then jack into targeted systems in turn-based
hack sessions where every action costs AP and raises your trace. Crack bank
vaults with deduction puzzles, defend your own stack against offline raids,
and hunt legendary loot across an infinite progression.

Works on desktop and mobile — fully touch-friendly. Dark terminal aesthetic
with a matrix-rain landing page included at no extra charge.

```
Your scripts earn while you sleep. The real score takes nerve.
```

## Gameplay

**Three intertwined loops:**

1. **Idle layer** — buy scripts (port scanners, credential harvesters, botnet
   nodes…) that generate credits and data 24/7, including offline (8h base,
   extendable via skills). Random events fire while you play.
2. **Active hacking** — pick a target and breach it turn-by-turn. Spend AP on
   exploits (firewall damage, but +trace), stealth moves (−trace) and utility
   (port scans reveal weaknesses). Breach the firewall before your trace hits
   100% or the turn limit expires.
3. **Vault heists** — a Mastermind-style deduction puzzle: crack the bank's
   code from exact/partial hints within limited attempts. Max **3 heists per
   hour**, 5 difficulty tiers, and the loot beats normal hacking.

### Targets

- **Story targets** — handcrafted progression from script-kiddie blogs to The
  Black Vault.
- **Enemy board** — a refreshable list of randomly generated enemies that
  scale around your level. Difficulty labels (easy / even / hard / deadly) are
  derived from the real firewall-vs-DPS ratio, so "deadly" really is deadly.
  Some carry a **modifier** that changes the fight: `honeypot`, `counter_ice`,
  `data_vault`, `shuffler`, `ap_drain`, `regenerator`, `mirror`.

### Progression

- **Infinite levels** → skill points → **four skill branches**:
  **Black Hat** (damage/AP/crit), **Ghost** (trace/stealth/loot/luck),
  **Architect** (idle rate/offline/cost/xp), **Sentinel** (firewall/antivirus).
- **Research** new exploits and stealth moves with data.
- **Heat** system: aggressive hacking attracts attention; at 100% the police
  raid you. Lay low to cool down.
- **Prestige** ("Burn Identity"): reset your level for a permanent output
  multiplier — infinitely repeatable. Inventory, achievements and hints carry over.
- **Leaderboard** (Ranks tab) comparing all operators.

### Loot & economy

- **Loot rarities**: common → uncommon → rare → epic → legendary. Gear is
  equippable (limited slots) and titles can be unlocked and displayed.
- **17 achievements** to unlock.
- **Rotating store** (refreshes every 3h) and **black market** (every 12h)
  with stock you can't get elsewhere — including store-exclusive exploits
  (*Heartbleed*, *Event Horizon*) and scripts (*Black-Market Botnet*).
  Sell duplicate gear here, too.
- **Defence**: while you're offline, other operators may raid *you*. Upgrade
  your **firewall** and **antivirus** (Sentinel branch + store gear) to reduce
  the chance and the damage, and **trace back** attackers for revenge.

### Onboarding

First time you encounter a new screen or mechanic, a contextual hint explains
it — no separate tutorial required.

## Accounts & security

- **Closed registration** — no public sign-up. The first admin is created from
  env vars (only when the DB has zero users); additional accounts are created
  by an admin in the **admin panel** (`/admin`).
- **Random temporary passwords** — admin-created accounts get a generated
  one-time password. At **first login** the player must choose their own
  password, confirm their **email address**, and enrol **TOTP (2FA)** via QR
  code (`/setup`). The game API stays locked until setup is complete.
- **TOTP 2FA** — pyotp-based, with **replay protection** (a used time-step
  can't be reused). Admins can reset a player's 2FA from the panel.
- **Password reset via email** — `/forgot` sends a single-use, 1-hour reset
  link through **SMTP** (configured in the admin panel, stored in the DB —
  never in git). The reset flow can optionally also reset TOTP.
- **Admin panel** — create accounts (random password shown once), reset a
  player's game to level 1 (with confirmation), reset passwords/2FA, toggle
  admin rights, delete accounts, and manage **SMTP settings** with a test
  button.
- **Cloudflare Turnstile** — a widget on the login form, plus an optional
  reverse-proxy gateway (anubis-ts) that can challenge the whole site.
- Login **rate limiting** (10 attempts / 5 min per IP, CF/XFF-aware), PBKDF2
  password hashing (210k iterations), HttpOnly session cookies.

## Tech stack

- **Backend:** Python · FastAPI · SQLite (WAL, per-user locks) · PBKDF2
- **Frontend:** vanilla HTML/CSS/JS — no build step, no frameworks
- **2FA:** pyotp + qrcode (SVG QR provisioning)
- **Email:** smtplib (STARTTLS), settings in DB
- **Auth:** session cookies (HttpOnly, Secure) + Cloudflare Turnstile + TOTP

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
| `ADMIN_USERNAME` | first run only | Username of the initial admin (only used when DB has 0 users) |
| `ADMIN_PASSWORD` | first run only | Password of the initial admin |
| `TURNSTILE_SITEKEY` | recommended | Cloudflare Turnstile sitekey for the login widget |
| `TURNSTILE_SECRET` | recommended | Cloudflare Turnstile secret (server-side verify) |
| `DARKECHO_DB` | no | SQLite path (default `/var/lib/dark-echo/dark-echo.db`) |
| `COOKIE_SECURE` | no | `1` (default) marks session cookies `Secure` (HTTPS) |
| `SMTP_HOST` … `SMTP_FROM` | no | Fallback SMTP config; the admin panel (DB) takes precedence |

### Run

```bash
# systemd (see deploy/dark-echo.service)
systemctl enable --now dark-echo

# or manually
./venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8096
```

Then point your reverse proxy at `127.0.0.1:8096` and visit `/`.
Log in with the admin account, then create player accounts via
**Admin → Create Account** — each gets a random temporary password to hand out.
Public registration does not exist.

## Project layout

```
app/
├── main.py            # FastAPI routes (auth, setup, game API, admin API)
├── database.py        # SQLite: users, sessions, game states, settings, reset tokens
├── auth.py            # Turnstile verification
├── totp.py            # TOTP generate/verify (replay-protected) + QR provisioning
├── emailer.py         # SMTP send + test (settings from DB)
├── game/
│   ├── content.py     # exploits, scripts, skills, targets (all game data)
│   ├── state.py       # player state, XP/level curves, migrations
│   ├── engine.py      # idle generation, market, skills, heat, prestige
│   ├── hack.py        # turn-based tactical hack engine
│   ├── enemies.py     # random enemy board, scaling, modifiers
│   ├── loot.py        # rarities, gear, titles, drops
│   ├── achievements.py# 17 achievements
│   ├── defense.py     # offline raids, firewall/antivirus, trace-back
│   ├── store.py       # rotating store + black market
│   └── codebreaker.py # bank-heist deduction puzzle
└── static/            # landing, login, setup, forgot, reset, index, admin + css/js
deploy/                # systemd unit + env example
test_*.py              # 160+ logic & auth-flow tests (no framework needed)
```

## Tests

```bash
./venv/bin/python test_game.py              # core game logic
./venv/bin/python test_loot.py              # loot & rarities
./venv/bin/python test_enemies.py           # enemy scaling & labels
./venv/bin/python test_defense_store_cb.py  # defence, store, codebreaker
./venv/bin/python test_auth_flow.py         # login/TOTP/setup/reset/admin (FastAPI TestClient)
```

## License

MIT — see [LICENSE](LICENSE).
