# Nippon AMC Gold/Silver ETF Arbitrage Monitor

A Python CLI that tracks **Nippon India Gold ETF** (`NIPPOGOLD.NS`) and **Nippon
India Silver ETF** (`NIPPOSILVR.NS`) against an indicative fair value (iNAV),
flags spread opportunities, alerts you (console/Telegram), logs every tick to
CSV, and includes a backtester to sanity-check the signal before you trust it.

## Read this before using it with real money

- **This is a relative-value signal, not risk-free arbitrage you can execute
  as a retail investor.** Converting ETF units to/from the physical gold
  basket ("creation/redemption") is only available to Authorized
  Participants. As a retail trader, a signal here means "the ETF looks
  cheap/rich vs. fair value," not "lock in a guaranteed spread right now."
- **Yahoo Finance data is delayed and free-tier rate-limited.** Expect
  occasional `Too Many Requests` errors — the tool retries with backoff and
  keeps running, but don't poll faster than every ~30s, and don't wire this
  to automated execution without a proper (paid/broker) data feed.
- **Calibrate before trusting basket-mode numbers.** `ounces_per_unit` and
  `domestic_premium_bps` in [`src/config.py`](src/config.py) are best-effort
  guesses, not verified figures. Every scheme ships with `calibrated=False`
  until you check them against the AMC factsheet and flip it.

## How iNAV is computed

Two methods, tried in this order:

1. **Chained (default, more robust).** Pulls the AMC's actual last-published
   NAV from AMFI's daily NAV file, then projects it forward using the live
   % move in COMEX gold/silver × USDINR since that NAV was struck. This
   sidesteps the need to know exact import duty / GST / local bullion
   premium — they're already baked into the real NAV anchor, and only the
   *ratio* of price movement needs to be right.
2. **Basket (fallback).** If AMFI's feed is unreachable or the scheme name
   doesn't match, falls back to reconstructing an absolute price from
   COMEX + USDINR + `ounces_per_unit` + `domestic_premium_bps`. This is the
   method the original script used, and it's meaningfully less trustworthy
   unless you calibrate those two numbers.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate   # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
```

## Monitor (live)

```bash
python -m src.etf_arb_monitor monitor --interval 30 --threshold-bps 40
```

Options:

- `--symbols NIPPOGOLD.NS NIPPOSILVR.NS`
- `--threshold-bps 40` — signal threshold in basis points
- `--dry-run-once` — fetch and print one snapshot then exit
- `--log-csv data/snapshots.csv` — append every tick to a CSV for later review/backtesting
- `--config config.json` — override scheme calibration and alert settings (see `config.example.json`)

### Alerts

By default, alerts just print to the console. To also get a Telegram
message when a real signal fires (not `NO_ACTION`), set
`telegram_bot_token` and `telegram_chat_id` in your config file (see
`config.example.json`). Create a bot via
[@BotFather](https://t.me/BotFather) to get a token, and message
[@userinfobot](https://t.me/userinfobot) to get your chat ID.

Repeat alerts on the same symbol/direction are suppressed for
`cooldown_seconds` (default 900s) so a persistent opportunity doesn't spam
you every poll.

## Opening watch (9:15–9:2x IST)

Nippon's official NAV is struck the prior evening off COMEX/London prices.
Overnight moves in gold/silver + USDINR mean the ETF often opens away from
fair value and takes a few minutes to converge as market makers catch up —
that's the window this mode targets:

```bash
python -m src.etf_arb_monitor open-watch --window-minutes 10 --interval 10 --lead-seconds 120
```

It waits (with a countdown) until `--lead-seconds` before 9:15 IST — using
`Asia/Kolkata` explicitly, so it's correct regardless of your machine's
timezone — then polls every `--interval` seconds through the opening
window, printing/logging/alerting each tick exactly like `monitor` does.
Run it via cron/Task Scheduler each morning, or just start it manually a
few minutes before market open.

**Caveat:** Yahoo's free feed is roughly 1-minute resolution, so polling
faster than ~10s mostly re-reads the same bar rather than getting fresher
data — it doesn't buy you tick-level edge. The iNAV side (COMEX + FX) is
fine at this resolution since gold/silver don't gap much minute-to-minute.
The ETF price side is the risk: Yahoo NSE quotes can lag, and this is
exactly the moment lag matters most. Treat the printed iNAV as your fair
value anchor, but confirm the live ETF print against your broker terminal
before acting — don't place orders off the Yahoo print alone in this
window. NSE trading holidays aren't accounted for either (only weekends
are skipped) — check the exchange calendar around long weekends.

## Optional: real-time ETF quote feeds

Four optional feeds can replace Yahoo's delayed/rate-limited ETF quote.
All are off by default and have zero effect on anything else until
enabled. If you enable more than one, priority is
**Kite > Upstox > Dhan > NSE scrape > Yahoo** (first enabled one wins).
The fair-value side (COMEX gold/silver + USDINR + AMFI NAV) always stays
on Yahoo/AMFI regardless — none of this affects that half of the
calculation, only the ETF's own market price.

None of these are live-tested against a real account (I don't have
Kite/Upstox/Dhan credentials) except the NSE scrape, which I did test and
found currently blocked — see that section below. Test each with
`monitor --dry-run-once` before trusting it.

| Feed | Cost | Setup effort | Status |
|---|---|---|---|
| Kite | Paid (₹2000/mo-ish, check developers.kite.trade) | OAuth login helper built (`kite-login`) | Built, unverified |
| Upstox | Free | OAuth login helper built (`upstox-login`) | Built, unverified |
| Dhan | Free | No login flow - copy token from Dhan's website | Built, unverified |
| NSE scrape | Free, no account | Nothing to set up | Built, **confirmed blocked by Akamai** |

### Kite live feed

Off by default, zero impact on anything else when disabled - `kiteconnect`
isn't even imported unless you turn this on. It swaps the ETF's own quote
(the side where Yahoo's ~1-minute resolution actually hurts, especially
during `open-watch`) for Kite's real-time WebSocket ticker. The fair-value
side (COMEX gold/silver + USDINR + AMFI NAV) stays on Yahoo/AMFI either
way — that side doesn't need tick-level data.

Requires a **paid** Kite Connect developer subscription
(developers.kite.trade — check current pricing there) separate from your
regular trading account, plus a fresh `access_token` every trading day
(Kite tokens expire daily). To set it up when you're ready:

```bash
pip install -r requirements-kite.txt
python -m src.etf_arb_monitor kite-login --api-key YOUR_KEY --api-secret YOUR_SECRET
```

This prints a login URL — open it, log in with your own Zerodha
credentials in your own browser (this tool never sees your password),
paste back the `request_token` Kite redirects you with, and it prints an
`access_token` to put in `config.json`:

```json
"kite": { "enabled": true, "api_key": "...", "access_token": "..." }
```

You'll need to re-run `kite-login` each trading day before market open
(e.g. as an earlier step in whatever cron/Task Scheduler job runs
`open-watch`). Also double-check `kite_tradingsymbol` in your scheme
config against Kite's actual instrument dump — it defaults to guessing
from the Yahoo symbol (`NIPPOGOLD.NS` → `NIPPOGOLD`), which may not match
what Kite lists the ETF as.

### Upstox live feed

Free (no data subscription, unlike Kite Connect) - just a free Upstox
trading account. Polls Upstox's REST LTP endpoint (`src/upstox_feed.py`)
rather than streaming via WebSocket, which keeps the implementation
simple (plain `requests`, no extra dependency to install) at the cost of
being poll-based rather than push-based - fine for `open-watch`'s
10s-interval polling. `access_token` expires daily (~3:30am the next
day), more forgiving than Kite's same-day expiry.

```bash
python -m src.etf_arb_monitor upstox-login --client-id YOUR_ID --client-secret YOUR_SECRET --redirect-uri YOUR_REDIRECT_URI
```

Opens the login URL — log in with your own Upstox credentials in your own
browser, paste back the `code` param Upstox redirects you with, and it
prints an `access_token`:

```json
"upstox": { "enabled": true, "access_token": "..." }
```

Symbol resolution reuses `nse_symbol` from your scheme config (defaults
to guessing from the Yahoo symbol). **Unverified** - built from Upstox's
published API docs without a real account to test against; if the
instrument-master download or LTP response shape has changed, you'll get
a clear exception rather than a silently wrong price, but check
`monitor --dry-run-once` output carefully the first time.

### Dhan live feed

Free (no data subscription) - just a free Dhan trading account. Polls
Dhan's REST LTP endpoint (`src/dhan_feed.py`), plain `requests`, no extra
dependency. No login flow to run: generate `client_id` and `access_token`
yourself from Dhan's web platform (DhanHQ → API access) and paste them
into config — Dhan doesn't use an OAuth redirect dance like Kite/Upstox.

```json
"dhan": { "enabled": true, "client_id": "...", "access_token": "..." }
```

Symbol resolution reuses `nse_symbol` from your scheme config. **Unverified**
for the same reason as Upstox — no real Dhan account to test against while
building this; verify with `monitor --dry-run-once` before trusting it.

### NSE live-quote fallback (currently non-functional)

There's also a free, no-account `nse` feed (`src/nse_feed.py`) that polls
NSE's own quote-equity JSON endpoint instead of Yahoo. **As tested
(2026-07), this doesn't work**: nseindia.com sits behind Akamai Bot
Manager and returns 403 on the plain homepage request itself, before even
reaching the quote API — browser-like headers and cookie priming aren't
enough to get past it. The code is left in (off by default, its
tick-parsing logic is unit tested, costs nothing to keep) in case Akamai's
posture changes, but don't plan around it working today. It's not worth
chasing further with TLS/fingerprint-spoofing tricks to defeat the bot
detection — if you want reliable free real-time data, a free broker API
account (Upstox, Angel One, or Dhan — none of them charge a data
subscription, unlike Kite Connect) is the actually-working option.

```json
"nse": { "enabled": true }
```

## Backtest

Before trusting the threshold, replay it over historical daily bars:

```bash
python -m src.etf_arb_monitor backtest --period 6mo --threshold-bps 40 --cost-bps 20
```

This uses basket-mode iNAV over daily closes (AMFI doesn't expose a free
historical NAV API), fires the same signal logic, and reports how often the
spread reverted in your favor net of an assumed round-trip cost
(`--cost-bps`, default 20bps for brokerage/STT/slippage). Results are only
as good as your `ounces_per_unit`/`domestic_premium_bps` calibration —
garbage in, garbage out.

## Calibrating scheme data

1. Get the latest factsheet from Nippon AMC for each scheme (holdings,
   metal quantity per unit, expense ratio).
2. Update `ounces_per_unit` and `annual_fee_bps` in a config JSON
   (`config.example.json` shows the shape) — don't edit `src/config.py`
   defaults directly, override via `--config`.
3. Calibrate `domestic_premium_bps` empirically: run in `--dry-run-once`
   chained mode for a few days, compare chained iNAV to the ETF's actual
   closing price on days with no real dislocation, and adjust so basket
   mode roughly agrees with chained mode.
4. Set `calibrated: true` once you trust the numbers.

## Project layout

```
src/
  config.py          scheme + alert configuration, calibration flags
  market_data.py      retrying Yahoo Finance fetch, AMFI NAV lookup
  pricing.py           chained + basket iNAV math, spread/signal classification
  alerts.py             console/Telegram alerting with per-symbol cooldown
  storage.py             CSV snapshot logger
  backtest.py             historical replay of the signal logic
  market_calendar.py       IST-aware NSE opening-window timing
  kite_feed.py              optional real-time ETF quote via Kite's WebSocket ticker
  upstox_feed.py             optional real-time ETF quote via Upstox's REST LTP endpoint
  dhan_feed.py                optional real-time ETF quote via Dhan's REST LTP endpoint
  nse_feed.py                  optional NSE-scrape fallback (currently blocked by Akamai)
  etf_arb_monitor.py            CLI entrypoint (monitor / open-watch / backtest / kite-login / upstox-login)
tests/                testable, network-free unit tests (mocked yfinance calls)
```

## Disclaimer

Educational tool, not investment advice. Live arbitrage requires robust
market data, an understanding of who can actually execute
creation/redemption, and compliance checks. Nothing here places trades —
it only monitors and alerts.
