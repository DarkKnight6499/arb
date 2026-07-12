import pytest

from src.kite_feed import LtpCache


def test_get_raises_before_any_tick():
    cache = LtpCache(token_to_symbol={123: "GOLDBEES"})
    assert cache.has("GOLDBEES") is False
    with pytest.raises(RuntimeError):
        cache.get("GOLDBEES")


def test_update_stores_latest_price_by_symbol():
    cache = LtpCache(token_to_symbol={123: "GOLDBEES", 456: "SILVERBEES"})
    cache.update([{"instrument_token": 123, "last_price": 80.5}])
    assert cache.get("GOLDBEES") == 80.5
    assert cache.has("SILVERBEES") is False


def test_update_overwrites_with_newer_tick():
    cache = LtpCache(token_to_symbol={123: "GOLDBEES"})
    cache.update([{"instrument_token": 123, "last_price": 80.5}])
    cache.update([{"instrument_token": 123, "last_price": 81.0}])
    assert cache.get("GOLDBEES") == 81.0


def test_update_ignores_unknown_tokens():
    cache = LtpCache(token_to_symbol={123: "GOLDBEES"})
    cache.update([{"instrument_token": 999, "last_price": 12.3}])
    assert cache.has("GOLDBEES") is False
