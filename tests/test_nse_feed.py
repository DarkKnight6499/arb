import pytest

from src.nse_feed import NseLiveFeed


def _feed_without_network():
    # Bypass __init__ (which does a real HTTP call to prime cookies).
    return object.__new__(NseLiveFeed)


def test_get_ltp_parses_last_price(monkeypatch):
    feed = _feed_without_network()
    monkeypatch.setattr(feed, "_get_quote", lambda symbol: {"priceInfo": {"lastPrice": 117.79}})
    assert feed.get_ltp("NIPPONGOLD") == 117.79


def test_get_ltp_raises_on_unexpected_payload(monkeypatch):
    feed = _feed_without_network()
    monkeypatch.setattr(feed, "_get_quote", lambda symbol: {"unexpected": "shape"})
    with pytest.raises(RuntimeError):
        feed.get_ltp("NIPPONGOLD")
