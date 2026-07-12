from src.config import SchemeConfig
from src.pricing import (
    apply_fee_drag,
    classify_signal,
    indicative_nav_basket,
    indicative_nav_chained,
    spread_bps,
)


def test_apply_fee_drag_reduces_value():
    value = 100.0
    out = apply_fee_drag(value, annual_fee_bps=100.0, elapsed_seconds=3600)
    assert out < value


def test_indicative_nav_basket_for_gold_and_silver():
    gold_cfg = SchemeConfig(
        symbol="NIPPOGOLD.NS",
        metal="gold",
        amfi_name_hint="Nippon India ETF Gold BeES",
        ounces_per_unit=0.001,
        annual_fee_bps=0.0,
        domestic_premium_bps=0.0,
    )
    silver_cfg = SchemeConfig(
        symbol="NIPPOSILVR.NS",
        metal="silver",
        amfi_name_hint="Nippon India ETF Silver BeES",
        ounces_per_unit=0.1,
        annual_fee_bps=0.0,
        domestic_premium_bps=0.0,
    )

    gold_nav = indicative_nav_basket(gold_cfg, metal_oz_inr=200_000.0, interval_seconds=30)
    silver_nav = indicative_nav_basket(silver_cfg, metal_oz_inr=2_500.0, interval_seconds=30)

    assert gold_nav == 200.0
    assert silver_nav == 250.0


def test_indicative_nav_basket_applies_domestic_premium():
    cfg = SchemeConfig(
        symbol="NIPPOGOLD.NS",
        metal="gold",
        amfi_name_hint="Nippon India ETF Gold BeES",
        ounces_per_unit=0.001,
        annual_fee_bps=0.0,
        domestic_premium_bps=1000.0,  # +10%
    )
    nav = indicative_nav_basket(cfg, metal_oz_inr=200_000.0, interval_seconds=0)
    assert round(nav, 6) == 220.0


def test_indicative_nav_chained_scales_with_metal_move():
    # metal price doubled since the anchor NAV -> iNAV should roughly double.
    nav = indicative_nav_chained(
        prior_nav=100.0,
        prior_metal_price=200_000.0,
        current_metal_price=400_000.0,
        annual_fee_bps=0.0,
        elapsed_seconds=0,
    )
    assert nav == 200.0


def test_indicative_nav_chained_rejects_nonpositive_prior_price():
    try:
        indicative_nav_chained(
            prior_nav=100.0,
            prior_metal_price=0.0,
            current_metal_price=100.0,
            annual_fee_bps=0.0,
            elapsed_seconds=0,
        )
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for non-positive prior_metal_price")


def test_spread_bps_and_signal():
    bps = spread_bps(market_price=102, fair_value=100)
    assert round(bps, 2) == 200.0
    assert classify_signal(bps, threshold_bps=50) == "SELL_ETF_BUY_BASKET"
    assert classify_signal(-bps, threshold_bps=50) == "BUY_ETF_SELL_BASKET"
    assert classify_signal(10, threshold_bps=50) == "NO_ACTION"
