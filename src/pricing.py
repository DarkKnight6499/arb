from __future__ import annotations

import datetime as dt

from src.config import SchemeConfig


def apply_fee_drag(value: float, annual_fee_bps: float, elapsed_seconds: float) -> float:
    """Shrink value by the expense ratio accrued over elapsed_seconds."""
    per_second_bps = annual_fee_bps / (365 * 24 * 3600)
    elapsed_bps = per_second_bps * elapsed_seconds
    return value * (1 - elapsed_bps / 10_000)


def indicative_nav_chained(
    prior_nav: float,
    prior_metal_price: float,
    current_metal_price: float,
    annual_fee_bps: float,
    elapsed_seconds: float,
) -> float:
    """Project today's iNAV from the AMC's last published NAV.

    This is the preferred method: it anchors to a real, audited NAV
    figure and only needs the *ratio* of metal price movement to be
    accurate, sidestepping the need to know exact import duty / GST /
    local premium assumptions (they're already baked into prior_nav).
    """
    if prior_metal_price <= 0:
        raise ValueError("prior_metal_price must be positive")

    move_ratio = current_metal_price / prior_metal_price
    projected = prior_nav * move_ratio
    return apply_fee_drag(projected, annual_fee_bps=annual_fee_bps, elapsed_seconds=elapsed_seconds)


def indicative_nav_basket(
    config: SchemeConfig,
    metal_oz_inr: float,
    interval_seconds: float,
) -> float:
    """Reconstruct iNAV from first principles (COMEX + FX + assumed premium).

    Less reliable than the chained method since ounces_per_unit and
    domestic_premium_bps are approximations unless calibrated against
    the factsheet. Kept as a fallback for when AMFI NAV is unavailable,
    and used by the backtester where a daily NAV anchor isn't fetched.
    """
    gross = metal_oz_inr * config.ounces_per_unit
    gross *= 1 + config.domestic_premium_bps / 10_000
    return apply_fee_drag(gross, annual_fee_bps=config.annual_fee_bps, elapsed_seconds=interval_seconds)


def spread_bps(market_price: float, fair_value: float) -> float:
    return (market_price - fair_value) / fair_value * 10_000


def classify_signal(spread_bps_value: float, threshold_bps: float) -> str:
    if spread_bps_value > threshold_bps:
        return "SELL_ETF_BUY_BASKET"
    if spread_bps_value < -threshold_bps:
        return "BUY_ETF_SELL_BASKET"
    return "NO_ACTION"


def seconds_since(reference: dt.datetime, now: dt.datetime) -> float:
    return max((now - reference).total_seconds(), 0.0)
