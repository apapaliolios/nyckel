# Nyckel 🔑 — Stockholm home radar

Scans Stockholm rental sources several times a day, scores every ad as a **deal** for *your*
profile (KTH + SSE student, Jan/Feb → end of May), drops duplicates and scams, and sends
**three email digests a day** to `apapaliolios@icloud.com`. A password-protected **map dashboard**
shows every match with price, size, commute, contact and source, plus a pipeline board and a
ready-to-send landlord message in Swedish and English.

```
 sources ──► normalise ──► enrich ──────────► score ───────────► SQLite ──► web UI (map, pipeline, pitch)
 Qasa/Blocket  Listing     geocode (OSM)       price vs market            │
 JSON-miner    dataclass   district            (Bayesian, learns)         ├─► ☀️ Morgonradar
 sites                     commute KTH/SSE     commute · dates            ├─► 🥪 Lunch drop
 bookmarklet /             dedupe              furnished · budget         └─► 🌙 Kvällsbrief
 paste                                         extras − scam risk
```

## What makes it smart

| Piece | How |
|---|---|
| **Deal score (0–100, A+…D)** | Weighted: price 35 · commute 25 · dates 15 · furnished 10 · budget 10 · extras 5, minus ½ × scam risk. Weights live in `config.yaml`. |
| **Market model that learns** | Expected rent = base + kr/m² × size × district multiplier. That prior is then *shrunk toward the live median* of what Nyckel has seen in each district: `ratio = (k·1 + n·median)/(k+n)`. Day 1 runs on priors; after a week it reflects the real market. |
| **Commute** | Minutes to KTH Valhallavägen and SSE Sveavägen. Heuristic by default; add a free Trafiklab **ResRobot** key for real SL journey times. |
| **Self-healing Qasa client** | Qasa's GraphQL schema drifts. When the server rejects a field, Nyckel prunes it and retries, so the client keeps working. If GraphQL dies entirely, it falls back to the JSON in the page. |
| **Schema-agnostic JSON miner** | Most rental sites ship results as JSON inside the HTML (Next.js/Nuxt/Apollo). One generic miner finds dicts that look like listings and maps ~60 key synonyms, so new sites are a one-line config entry. Falls back to DOM "card mining". |
| **Scam radar** | Flags Airbnb-payment and keys-by-post patterns, "I'm abroad", payment before viewing, WhatsApp-only, and prices more than 45 % under market. Risky ads are hidden by default and flagged in emails. |
| **Dedupe** | The same flat cross-posted on two sites appears once (fingerprint = rounded location + price + size). |
| **Swedish decoder** | `1 rok` = one room plus kitchen (studio-style) · `2 rok` = 1 bedroom + living room · `3 rok` = a real 2-bedroom. The 2-bed hunt accepts 2 rok (living room as the second bedroom) and tags 3 rok as **True 2-bed**. |

## Sources

| Source | Method | Status |
|---|---|---|
| **Qasa** (also powers Blocket Bostad) | Qasa's own search API (`api.qasa.se/graphql`), self-healing, with a page fallback | Main source |
| HousingAnywhere, Samtrygg, Kvalster, HomeQ, Bostadsportal, Akademisk Kvart, Homii, Colive | JSON miner | Best effort: sites change, so check the health log and fix URLs in `config.yaml` |
| Anything else | Bookmarklet or "+ Add" (paste the ad) | Any ad, any site (server mode) |

> These scrapers were built and unit-tested against sample data but have **not yet been run against the live
> sites**. My sandbox has no access to them. **Run `nyckel doctor` first**: it tests every source and prints
> what works.

## Run it: three options

### A) Free and serverless: GitHub Actions + GitHub Pages (recommended)
Step by step in **GITHUB_SETUP.md**. In short: push this folder to a GitHub repo, add 4 secrets, switch
Pages to "GitHub Actions", press *Run workflow*. GitHub then runs the hunt 3× a day (07:10 / 12:10 / 19:10
Stockholm winter time), emails you, and publishes the dashboard as an **AES-256-GCM encrypted** page —
the URL shows only a password box; your browser decrypts locally. Status and notes are saved in your browser.
*"+ Add" and "Scan now" need option B.*

### B) Full app with live UI: Docker anywhere / Fly.io (~$2–3/month, Stockholm region)
```bash
cp .env.example .env          # fill in passwords
docker compose up -d          # → http://localhost:8000
# or Fly.io (region arn = Stockholm): see the commands at the top of fly.toml
```
The built-in scheduler scrapes before each edition and again at 10:00, 16:00 and 22:30. The editions go
out at 07:30, 12:30 and 19:30.

### C) On your Mac
```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -e '.[dev]'
cp .env.example .env && nyckel demo && nyckel serve     # try the UI with sample data
nyckel doctor                                            # test live sources
nyckel hunt morning --dry                                # write the email to data/ instead of sending
```
`deploy/se.nyckel.hunt.plist` keeps it running with launchd. Emails are skipped while the laptop sleeps,
so use A or B for reliable delivery.

## Email setup (iCloud)
appleid.apple.com → Sign-In and Security → **App-Specific Passwords** → create "Nyckel".
Use it as `SMTP_PASS`. Server: `smtp.mail.me.com:587`.

## CLI
```
nyckel scrape | digest morning|lunch|evening [--dry] | hunt EDITION | serve | doctor
nyckel export-static DIR | add "ad text" [url] | demo
```

## Tests
`pytest`: 19 tests covering the Swedish/English text parser, scoring, Bayesian shrinkage, scam radar,
the JSON miner, dedupe, digests, encryption round-trip, and the web login and API.

## Safety
Never pay a deposit or rent before an in-person viewing and a signed contract. Prefer Qasa or Samtrygg,
which handle payments and verify IDs. KTH housing rooms are never legitimately sublet.
