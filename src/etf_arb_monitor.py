from __future__ import annotations

import argparse
import datetime as dt
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Protocol

from src.alerts import CooldownGate, build_alerter
from src.backtest import run_backtest, print_backtest_result
from src.config import AppConfig, SchemeConfig, load_config
from src.dhan_feed import DhanLiveFeed
from src.kite_feed import KiteLiveFeed
from src.market_calendar import next_market_open, now_ist
from src.market_data import AmfiNavCache, fetch_history, last_trade_price
from src.nse_feed import NseLiveFeed
from src.pricing import (
    classify_signal,
    indicative_nav_basket,
    indicative_nav_chained,
    seconds_since,
    spread_bps,
)
from src.storage import SnapshotLogger
from src.upstox_feed import UpstoxLiveFeed

METAL_TICKERS = {"gold": "GC=F", "silver": "SI=F"}


class LiveFeed(Protocol):
    """Common shape of every optional real-time ETF-quote source (Kite/Upstox/Dhan/NSE)."""

    def get_ltp(self, symbol: str) -> float: ...
    def close(self) -> None: ...


@dataclass(frozen=True)
class Snapshot:
    ts: dt.datetime
    usd_inr: float
    metal_usd: Dict[str, float]  # "gold"/"silver" -> USD/oz
    etf_prices: Dict[str, float]


def kite_tradingsymbol(config: SchemeConfig) -> str:
    return config.kite_tradingsymbol or config.symbol.replace(".NS", "")


def nse_symbol_for(config: SchemeConfig) -> str:
    """Plain NSE tradingsymbol, used by the NSE/Upstox/Dhan feeds (they all
    share the same symbol space, unlike Kite's own instrument dump)."""
    return config.nse_symbol or config.symbol.replace(".NS", "")


def fetch_snapshot(
    configs: list[SchemeConfig],
    feed: Optional[LiveFeed] = None,
    resolver: Callable[[SchemeConfig], str] = nse_symbol_for,
) -> Snapshot:
    """Fair-value inputs (metal, FX) always come from Yahoo/AMFI - only the ETF's
    own quote is swapped to a faster feed when one is supplied, since that's the
    side where Yahoo's delay/resolution actually hurts."""
    usd_inr = last_trade_price("INR=X")
    metals_needed = {c.metal for c in configs}
    metal_usd = {metal: last_trade_price(METAL_TICKERS[metal]) for metal in metals_needed}

    if feed is not None:
        etf_prices = {c.symbol: feed.get_ltp(resolver(c)) for c in configs}
    else:
        etf_prices = {c.symbol: last_trade_price(c.symbol) for c in configs}

    return Snapshot(ts=dt.datetime.now(), usd_inr=usd_inr, metal_usd=metal_usd, etf_prices=etf_prices)


@dataclass
class ChainAnchor:
    nav: float
    nav_date: dt.date
    prior_metal_usd: float
    prior_usdinr: float


def _closest_close_on_or_before(history, target_date: dt.date) -> float:
    for ts, row in history[::-1].iterrows():
        if ts.date() <= target_date:
            return float(row["Close"])
    raise RuntimeError(f"No history on or before {target_date}")


def get_chain_anchor(
    config: SchemeConfig,
    amfi_cache: AmfiNavCache,
    anchor_cache: Dict[str, ChainAnchor],
) -> ChainAnchor:
    nav, nav_date = amfi_cache.lookup(config.amfi_name_hint)

    cached = anchor_cache.get(config.symbol)
    if cached is not None and cached.nav_date == nav_date:
        return cached

    metal_hist = fetch_history(METAL_TICKERS[config.metal], period="5d", interval="1d")
    fx_hist = fetch_history("INR=X", period="5d", interval="1d")

    anchor = ChainAnchor(
        nav=nav,
        nav_date=nav_date,
        prior_metal_usd=_closest_close_on_or_before(metal_hist, nav_date),
        prior_usdinr=_closest_close_on_or_before(fx_hist, nav_date),
    )
    anchor_cache[config.symbol] = anchor
    return anchor


def compute_inav(
    config: SchemeConfig,
    snapshot: Snapshot,
    amfi_cache: AmfiNavCache,
    anchor_cache: Dict[str, ChainAnchor],
    interval_seconds: int,
) -> tuple[float, str]:
    """Returns (inav, method). method is 'chained' or 'basket-fallback'."""
    try:
        anchor = get_chain_anchor(config, amfi_cache, anchor_cache)
        prior_metal_inr = anchor.prior_metal_usd * anchor.prior_usdinr
        current_metal_inr = snapshot.metal_usd[config.metal] * snapshot.usd_inr
        nav_ts = dt.datetime.combine(anchor.nav_date, dt.time(21, 0))
        elapsed = seconds_since(nav_ts, snapshot.ts)
        inav = indicative_nav_chained(
            prior_nav=anchor.nav,
            prior_metal_price=prior_metal_inr,
            current_metal_price=current_metal_inr,
            annual_fee_bps=config.annual_fee_bps,
            elapsed_seconds=elapsed,
        )
        return inav, "chained"
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] Chained NAV unavailable for {config.symbol} ({exc}); using basket fallback.")
        metal_oz_inr = snapshot.metal_usd[config.metal] * snapshot.usd_inr
        inav = indicative_nav_basket(config, metal_oz_inr, interval_seconds=interval_seconds)
        return inav, "basket-fallback"


def print_snapshot_header(snapshot: Snapshot) -> None:
    metals = " ".join(f"{metal.upper()}_USD_OZ={price:.2f}" for metal, price in snapshot.metal_usd.items())
    print(f"[{snapshot.ts:%Y-%m-%d %H:%M:%S}] USDINR={snapshot.usd_inr:.4f} {metals}")


def build_active_feed(
    app_config: AppConfig, configs: list[SchemeConfig]
) -> tuple[Optional[LiveFeed], Callable[[SchemeConfig], str], str]:
    """Picks at most one live feed to replace Yahoo's ETF quote, by priority:
    Kite (real push feed, paid) > Upstox (free) > Dhan (free) > NSE scrape
    (free, currently non-functional) > Yahoo (the no-config default)."""
    kite_config = app_config.kite
    if kite_config.enabled:
        if not kite_config.api_key or not kite_config.access_token:
            raise RuntimeError(
                "kite.enabled=true but api_key/access_token missing from config. "
                "Run `python -m src.etf_arb_monitor kite-login` to generate a token."
            )
        tradingsymbols = [kite_tradingsymbol(c) for c in configs]
        feed = KiteLiveFeed(kite_config.api_key, kite_config.access_token, tradingsymbols)
        return feed, kite_tradingsymbol, "kite"

    upstox_config = app_config.upstox
    if upstox_config.enabled:
        if not upstox_config.access_token:
            raise RuntimeError(
                "upstox.enabled=true but access_token missing from config. "
                "Run `python -m src.etf_arb_monitor upstox-login` to generate one."
            )
        tradingsymbols = [nse_symbol_for(c) for c in configs]
        feed = UpstoxLiveFeed(upstox_config.access_token, tradingsymbols)
        return feed, nse_symbol_for, "upstox"

    dhan_config = app_config.dhan
    if dhan_config.enabled:
        if not dhan_config.client_id or not dhan_config.access_token:
            raise RuntimeError(
                "dhan.enabled=true but client_id/access_token missing from config. "
                "Generate them from Dhan's web platform (DhanHQ > API access)."
            )
        tradingsymbols = [nse_symbol_for(c) for c in configs]
        feed = DhanLiveFeed(dhan_config.client_id, dhan_config.access_token, tradingsymbols)
        return feed, nse_symbol_for, "dhan"

    nse_config = app_config.nse
    if nse_config.enabled:
        feed = NseLiveFeed(cookie_refresh_seconds=nse_config.cookie_refresh_seconds)
        return feed, nse_symbol_for, "nse"

    return None, nse_symbol_for, "yahoo"


def run_tick(
    configs: list[SchemeConfig],
    threshold_bps: float,
    interval_for_fee_drag: int,
    amfi_cache: AmfiNavCache,
    anchor_cache: Dict[str, ChainAnchor],
    logger: Optional[SnapshotLogger],
    alerter,
    cooldown: CooldownGate,
    feed: Optional[LiveFeed] = None,
    resolver: Callable[[SchemeConfig], str] = nse_symbol_for,
) -> None:
    """Fetch one snapshot, compute iNAV/spread/signal for every symbol, print/log/alert."""
    try:
        snapshot = fetch_snapshot(configs, feed=feed, resolver=resolver)
        print_snapshot_header(snapshot)

        for cfg in configs:
            market = snapshot.etf_prices[cfg.symbol]
            inav, method = compute_inav(cfg, snapshot, amfi_cache, anchor_cache, interval_for_fee_drag)
            spr = market - inav
            spr_bps = spread_bps(market, inav)
            sig = classify_signal(spr_bps, threshold_bps)

            print(
                f"{cfg.symbol:14} MKT={market:8.2f} iNAV={inav:8.2f} "
                f"Spread={spr:+7.2f} ({spr_bps:+7.1f} bps) SIGNAL={sig} [{method}]"
            )

            if logger:
                logger.log(snapshot.ts, cfg.symbol, market, inav, spr, spr_bps, sig)

            if cooldown.should_fire(cfg.symbol, sig):
                alerter.notify(
                    f"{cfg.symbol}: {sig} | MKT={market:.2f} iNAV={inav:.2f} "
                    f"Spread={spr_bps:+.1f} bps [{method}]"
                )
    except Exception as exc:  # noqa: BLE001
        print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] ERROR: {exc}")


def run_monitor(
    configs: list[SchemeConfig],
    threshold_bps: float,
    interval: int,
    dry_run_once: bool,
    alert_config,
    app_config: AppConfig,
    log_csv: Optional[str],
) -> None:
    amfi_cache = AmfiNavCache(ttl_seconds=3600)
    anchor_cache: Dict[str, ChainAnchor] = {}
    alerter = build_alerter(alert_config)
    cooldown = CooldownGate(cooldown_seconds=alert_config.cooldown_seconds)
    logger = SnapshotLogger(log_csv) if log_csv else None
    feed, resolver, feed_name = build_active_feed(app_config, configs)
    if feed_name != "yahoo":
        print(f"[INFO] ETF quote source: {feed_name}")

    try:
        while True:
            run_tick(configs, threshold_bps, interval, amfi_cache, anchor_cache, logger, alerter, cooldown, feed, resolver)
            if dry_run_once:
                break
            time.sleep(interval)
    finally:
        if logger:
            logger.close()
        if feed:
            feed.close()


def _wait_until(target: dt.datetime) -> None:
    """Sleep until target (IST-aware), printing a coarse-to-fine countdown."""
    while True:
        remaining = (target - now_ist()).total_seconds()
        if remaining <= 0:
            return
        if remaining > 300:
            print(f"[{now_ist():%H:%M:%S IST}] Waiting for market open — {remaining / 60:.1f} min remaining...")
            time.sleep(min(remaining - 300, 120))
        elif remaining > 30:
            print(f"[{now_ist():%H:%M:%S IST}] {remaining:.0f}s to open...")
            time.sleep(min(remaining - 30, 15))
        else:
            print(f"[{now_ist():%H:%M:%S IST}] {remaining:.0f}s to open...")
            time.sleep(min(remaining, 5))


def run_open_watch(
    configs: list[SchemeConfig],
    threshold_bps: float,
    window_minutes: int,
    interval: int,
    lead_seconds: int,
    alert_config,
    app_config: AppConfig,
    log_csv: Optional[str],
) -> None:
    """Fast-poll the NSE opening window (9:15 IST + window_minutes).

    Nippon's official NAV is struck the prior evening off COMEX/London
    prices. Overnight moves in gold/silver + USDINR mean the ETF often
    opens away from fair value and takes a few minutes to converge as
    market makers catch up - this is the window this mode is built for.

    Caveat: Yahoo's free feed is ~1-minute resolution, so polling faster
    than ~10s mostly re-reads the same bar rather than getting fresher
    data. If you've enabled a real broker feed (Kite/Upstox/Dhan) this
    matters far less - that's exactly the case this window benefits from.
    """
    open_time = next_market_open(now_ist(), window_minutes=window_minutes)
    window_end = open_time + dt.timedelta(minutes=window_minutes)
    poll_start = open_time - dt.timedelta(seconds=lead_seconds)

    if now_ist() < poll_start:
        _wait_until(poll_start)

    amfi_cache = AmfiNavCache(ttl_seconds=3600)
    anchor_cache: Dict[str, ChainAnchor] = {}
    alerter = build_alerter(alert_config)
    cooldown = CooldownGate(cooldown_seconds=min(alert_config.cooldown_seconds, interval))
    logger = SnapshotLogger(log_csv) if log_csv else None
    # connect right before the window, not hours ahead
    feed, resolver, feed_name = build_active_feed(app_config, configs)
    print(f"=== Opening watch: ETF quote source={feed_name}, polling every {interval}s until {window_end:%H:%M:%S IST} ===")
    try:
        while now_ist() < window_end:
            tick_start = time.monotonic()
            run_tick(configs, threshold_bps, interval, amfi_cache, anchor_cache, logger, alerter, cooldown, feed, resolver)
            elapsed = time.monotonic() - tick_start
            time.sleep(max(interval - elapsed, 0))
    finally:
        if logger:
            logger.close()
        if feed:
            feed.close()
    print("=== Opening window complete ===")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Monitor Nippon Gold/Silver ETF arbitrage opportunities")
    parser.add_argument("--config", type=str, default=None, help="Path to JSON config overriding scheme calibration/alerts")
    subparsers = parser.add_subparsers(dest="command", required=True)

    monitor_p = subparsers.add_parser("monitor", help="Poll live prices and print/alert on signals")
    monitor_p.add_argument("--interval", type=int, default=30, help="Polling interval in seconds")
    monitor_p.add_argument("--threshold-bps", type=float, default=40.0, help="Signal threshold in basis points")
    monitor_p.add_argument("--symbols", nargs="*", default=["NIPPOGOLD.NS", "NIPPOSILVR.NS"])
    monitor_p.add_argument("--dry-run-once", action="store_true", help="Run one snapshot then exit")
    monitor_p.add_argument("--log-csv", type=str, default=None, help="Append each snapshot to this CSV file")

    open_p = subparsers.add_parser(
        "open-watch", help="Fast-poll the NSE opening window (9:15 IST) when spreads tend to be widest"
    )
    open_p.add_argument("--symbols", nargs="*", default=["NIPPOGOLD.NS", "NIPPOSILVR.NS"])
    open_p.add_argument("--threshold-bps", type=float, default=40.0)
    open_p.add_argument("--window-minutes", type=int, default=10, help="How long after 9:15 to keep polling")
    open_p.add_argument("--interval", type=int, default=10, help="Polling interval in seconds during the window")
    open_p.add_argument(
        "--lead-seconds", type=int, default=120, help="Start polling this many seconds before 9:15"
    )
    open_p.add_argument("--log-csv", type=str, default=None, help="Append each snapshot to this CSV file")

    backtest_p = subparsers.add_parser("backtest", help="Replay historical daily bars through the signal logic")
    backtest_p.add_argument("--symbols", nargs="*", default=["NIPPOGOLD.NS", "NIPPOSILVR.NS"])
    backtest_p.add_argument("--period", type=str, default="6mo", help="yfinance history period, e.g. 3mo/6mo/1y")
    backtest_p.add_argument("--threshold-bps", type=float, default=40.0)
    backtest_p.add_argument("--cost-bps", type=float, default=20.0, help="Assumed round-trip cost in bps")
    backtest_p.add_argument("--holding-days", type=int, default=1)

    kite_login_p = subparsers.add_parser(
        "kite-login", help="Generate a Kite Connect access_token (optional feature, requires a paid Kite Connect app)"
    )
    kite_login_p.add_argument("--api-key", type=str, default=None, help="Defaults to $KITE_API_KEY")
    kite_login_p.add_argument("--api-secret", type=str, default=None, help="Defaults to $KITE_API_SECRET")

    upstox_login_p = subparsers.add_parser(
        "upstox-login", help="Generate an Upstox access_token (optional feature, free Upstox account required)"
    )
    upstox_login_p.add_argument("--client-id", type=str, default=None, help="Defaults to $UPSTOX_CLIENT_ID")
    upstox_login_p.add_argument("--client-secret", type=str, default=None, help="Defaults to $UPSTOX_CLIENT_SECRET")
    upstox_login_p.add_argument("--redirect-uri", type=str, default=None, help="Defaults to $UPSTOX_REDIRECT_URI")

    return parser


def run_kite_login(api_key: Optional[str], api_secret: Optional[str]) -> None:
    """Interactive helper: opens the Kite login flow and exchanges the resulting
    request_token for an access_token. You complete the login yourself in your
    own browser - this never sees your Zerodha password."""
    import os

    api_key = api_key or os.environ.get("KITE_API_KEY")
    api_secret = api_secret or os.environ.get("KITE_API_SECRET")
    if not api_key or not api_secret:
        raise SystemExit("Provide --api-key/--api-secret or set $KITE_API_KEY/$KITE_API_SECRET")

    from kiteconnect import KiteConnect

    kite = KiteConnect(api_key=api_key)
    print(f"1. Open this URL in your browser and log in with your Zerodha credentials:\n\n   {kite.login_url()}\n")
    print("2. After login, Kite redirects to your app's redirect URL with a 'request_token' query param.")
    request_token = input("3. Paste the request_token here: ").strip()

    session = kite.generate_session(request_token, api_secret=api_secret)
    access_token = session["access_token"]
    print(f"\nAccess token (expires ~end of trading day, regenerate tomorrow):\n\n   {access_token}\n")
    print('Put it in your config.json under "kite": {"enabled": true, "api_key": "...", "access_token": "..."}')
    print("Don't commit that file - config.json is already gitignored.")


def run_upstox_login(client_id: Optional[str], client_secret: Optional[str], redirect_uri: Optional[str]) -> None:
    """Interactive helper: opens the Upstox OAuth login flow and exchanges the
    resulting authorization code for an access_token. You complete the login
    yourself in your own browser - this never sees your Upstox password."""
    import os

    import requests

    client_id = client_id or os.environ.get("UPSTOX_CLIENT_ID")
    client_secret = client_secret or os.environ.get("UPSTOX_CLIENT_SECRET")
    redirect_uri = redirect_uri or os.environ.get("UPSTOX_REDIRECT_URI")
    if not client_id or not client_secret or not redirect_uri:
        raise SystemExit(
            "Provide --client-id/--client-secret/--redirect-uri or set "
            "$UPSTOX_CLIENT_ID/$UPSTOX_CLIENT_SECRET/$UPSTOX_REDIRECT_URI "
            "(redirect_uri must match what's registered in your Upstox developer app)"
        )

    login_url = (
        "https://api.upstox.com/v2/login/authorization/dialog"
        f"?response_type=code&client_id={client_id}&redirect_uri={redirect_uri}"
    )
    print(f"1. Open this URL in your browser and log in with your Upstox credentials:\n\n   {login_url}\n")
    print("2. After login, Upstox redirects to your redirect_uri with a 'code' query param.")
    code = input("3. Paste the code here: ").strip()

    resp = requests.post(
        "https://api.upstox.com/v2/login/authorization/token",
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        headers={"accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
        timeout=15,
    )
    resp.raise_for_status()
    access_token = resp.json()["access_token"]
    print(f"\nAccess token (expires ~3:30am tomorrow):\n\n   {access_token}\n")
    print('Put it in your config.json under "upstox": {"enabled": true, "access_token": "..."}')
    print("Don't commit that file - config.json is already gitignored.")


def resolve_configs(app_config: AppConfig, symbols: list[str]) -> list[SchemeConfig]:
    configs = []
    for symbol in symbols:
        if symbol not in app_config.schemes:
            raise ValueError(f"Unsupported symbol {symbol}. Add it to your config file's 'schemes' section.")
        configs.append(app_config.schemes[symbol])
    return configs


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    if args.command == "kite-login":
        run_kite_login(args.api_key, args.api_secret)
        return
    if args.command == "upstox-login":
        run_upstox_login(args.client_id, args.client_secret, args.redirect_uri)
        return

    app_config = load_config(args.config)
    configs = resolve_configs(app_config, args.symbols)

    uncalibrated = [c.symbol for c in configs if not c.calibrated]
    if uncalibrated:
        print(
            f"[WARN] Uncalibrated scheme data for: {', '.join(uncalibrated)}. "
            "ounces_per_unit/domestic_premium_bps are rough estimates - verify against the "
            "AMC factsheet before trusting basket-mode iNAV. Chained mode (default) is more robust."
        )

    if args.command == "monitor":
        run_monitor(
            configs,
            threshold_bps=args.threshold_bps,
            interval=args.interval,
            dry_run_once=args.dry_run_once,
            alert_config=app_config.alerts,
            app_config=app_config,
            log_csv=args.log_csv,
        )
    elif args.command == "open-watch":
        run_open_watch(
            configs,
            threshold_bps=args.threshold_bps,
            window_minutes=args.window_minutes,
            interval=args.interval,
            lead_seconds=args.lead_seconds,
            alert_config=app_config.alerts,
            app_config=app_config,
            log_csv=args.log_csv,
        )
    elif args.command == "backtest":
        for cfg in configs:
            result = run_backtest(
                cfg,
                period=args.period,
                threshold_bps=args.threshold_bps,
                cost_bps=args.cost_bps,
                holding_days=args.holding_days,
            )
            print_backtest_result(result)


if __name__ == "__main__":
    main()
