from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class SchemeConfig:
    """Static, slow-moving facts about one ETF scheme.

    ounces_per_unit and premium_bps are approximations. Calibrate them
    against the AMC factsheet / actual NAV history before trusting this
    for real capital. See README "Calibration" section.
    """

    symbol: str
    metal: str  # "gold" or "silver"
    amfi_name_hint: str  # substring to match this scheme in AMFI's NAVAll.txt
    ounces_per_unit: float
    annual_fee_bps: float
    domestic_premium_bps: float  # import duty + GST + local bullion premium over COMEX-parity
    calibrated: bool = False  # flip to True once you've checked these against real data
    kite_tradingsymbol: Optional[str] = None  # NSE tradingsymbol per Kite's instrument dump, if different from symbol
    nse_symbol: Optional[str] = None  # symbol as NSE's own quote-equity API expects it, if different from symbol


DEFAULT_SCHEMES: dict[str, SchemeConfig] = {
    "NIPPOGOLD.NS": SchemeConfig(
        symbol="NIPPOGOLD.NS",
        metal="gold",
        amfi_name_hint="Nippon India ETF Gold BeES",
        ounces_per_unit=0.000275,  # ~1/100 gram of gold; NEEDS_CALIBRATION against factsheet
        annual_fee_bps=82.0,
        domestic_premium_bps=1200.0,  # rough duty+GST+premium guess; NEEDS_CALIBRATION
        calibrated=False,
    ),
    "NIPPOSILVR.NS": SchemeConfig(
        symbol="NIPPOSILVR.NS",
        metal="silver",
        amfi_name_hint="Nippon India Silver ETF",
        ounces_per_unit=0.034,  # NEEDS_CALIBRATION against factsheet
        annual_fee_bps=71.0,
        domestic_premium_bps=1000.0,  # NEEDS_CALIBRATION
        calibrated=False,
    ),
}


@dataclass(frozen=True)
class AlertConfig:
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    cooldown_seconds: int = 900  # don't re-alert on the same symbol/direction more often than this


@dataclass(frozen=True)
class KiteConfig:
    """Optional: replace Yahoo's delayed ETF quote with Kite's real-time tick feed.

    Off by default and has zero effect on the rest of the tool when
    disabled - kiteconnect isn't even imported unless enabled=True. Needs
    a paid Kite Connect developer subscription and a fresh access_token
    each trading day; see README "Optional: Kite live feed".
    """

    enabled: bool = False
    api_key: Optional[str] = None
    access_token: Optional[str] = None


@dataclass(frozen=True)
class NseConfig:
    """Optional: replace Yahoo's delayed ETF quote with NSE's own (unofficial) live quote.

    Free, no account needed. Off by default. See README "Optional: NSE
    live-quote fallback" for the reliability caveats - this scrapes an
    unofficial endpoint, not a supported API, and as tested is currently
    blocked by Akamai bot protection.
    """

    enabled: bool = False
    cookie_refresh_seconds: int = 300


@dataclass(frozen=True)
class UpstoxConfig:
    """Optional: replace Yahoo's delayed ETF quote with Upstox's REST LTP feed.

    Free (no data subscription, unlike Kite Connect) - just needs a free
    Upstox trading account. Off by default; nothing extra to install,
    this uses plain `requests`. access_token expires daily (~3:30am next
    day); regenerate via `upstox-login`. Unverified against a real account
    (no Upstox credentials available while building this) - test with
    --dry-run-once before trusting it. See README "Optional: Upstox live feed".
    """

    enabled: bool = False
    access_token: Optional[str] = None


@dataclass(frozen=True)
class DhanConfig:
    """Optional: replace Yahoo's delayed ETF quote with Dhan's REST LTP feed.

    Free (no data subscription) - just needs a free Dhan trading account.
    Off by default; nothing extra to install, this uses plain `requests`.
    No login flow needed: generate client_id/access_token yourself from
    Dhan's web platform (DhanHQ > API access) and paste them into config.
    Unverified against a real account (no Dhan credentials available while
    building this) - test with --dry-run-once before trusting it. See
    README "Optional: Dhan live feed".
    """

    enabled: bool = False
    client_id: Optional[str] = None
    access_token: Optional[str] = None


@dataclass(frozen=True)
class AppConfig:
    schemes: dict[str, SchemeConfig] = field(default_factory=lambda: dict(DEFAULT_SCHEMES))
    alerts: AlertConfig = field(default_factory=AlertConfig)
    kite: KiteConfig = field(default_factory=KiteConfig)
    nse: NseConfig = field(default_factory=NseConfig)
    upstox: UpstoxConfig = field(default_factory=UpstoxConfig)
    dhan: DhanConfig = field(default_factory=DhanConfig)


def load_config(path: Optional[str]) -> AppConfig:
    if path is None:
        return AppConfig()

    data = json.loads(Path(path).read_text())
    schemes = dict(DEFAULT_SCHEMES)
    for symbol, override in data.get("schemes", {}).items():
        base = schemes.get(symbol)
        if base is None:
            schemes[symbol] = SchemeConfig(symbol=symbol, **override)
        else:
            merged = {**base.__dict__, **override}
            schemes[symbol] = SchemeConfig(**merged)

    alert_data = data.get("alerts", {})
    alerts = AlertConfig(**alert_data)

    kite_data = data.get("kite", {})
    kite = KiteConfig(**kite_data)

    nse_data = data.get("nse", {})
    nse = NseConfig(**nse_data)

    upstox_data = data.get("upstox", {})
    upstox = UpstoxConfig(**upstox_data)

    dhan_data = data.get("dhan", {})
    dhan = DhanConfig(**dhan_data)

    return AppConfig(schemes=schemes, alerts=alerts, kite=kite, nse=nse, upstox=upstox, dhan=dhan)
