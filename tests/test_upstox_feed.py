import pytest
import requests

import src.market_data as market_data
from src.upstox_feed import UpstoxLiveFeed


class _FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._payload


def _feed_without_network():
    feed = object.__new__(UpstoxLiveFeed)
    feed._exchange_segment = "NSE_EQ"
    feed._session = requests.Session()
    feed._symbol_to_key = {"GOLDBEES": "NSE_EQ|INE117A01022"}
    return feed


def test_get_ltp_parses_last_price(monkeypatch):
    feed = _feed_without_network()
    monkeypatch.setattr(
        feed._session, "get", lambda *a, **kw: _FakeResponse({"data": {"NSE_EQ:GOLDBEES": {"last_price": 80.5}}})
    )
    assert feed.get_ltp("GOLDBEES") == 80.5


def test_get_ltp_raises_on_empty_data(monkeypatch):
    monkeypatch.setattr(market_data.time, "sleep", lambda s: None)
    feed = _feed_without_network()
    monkeypatch.setattr(feed._session, "get", lambda *a, **kw: _FakeResponse({"data": {}}))
    with pytest.raises(RuntimeError):
        feed.get_ltp("GOLDBEES")


def test_get_ltp_raises_on_unexpected_shape(monkeypatch):
    monkeypatch.setattr(market_data.time, "sleep", lambda s: None)
    feed = _feed_without_network()
    monkeypatch.setattr(feed._session, "get", lambda *a, **kw: _FakeResponse({"data": {"x": {"unexpected": 1}}}))
    with pytest.raises(RuntimeError):
        feed.get_ltp("GOLDBEES")
