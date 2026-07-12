from __future__ import annotations

import time
from typing import Optional, Protocol

from src.config import AlertConfig


class Alerter(Protocol):
    def notify(self, message: str) -> None: ...


class ConsoleAlerter:
    def notify(self, message: str) -> None:
        print(f"[ALERT] {message}")


class TelegramAlerter:
    def __init__(self, bot_token: str, chat_id: str) -> None:
        self._bot_token = bot_token
        self._chat_id = chat_id

    def notify(self, message: str) -> None:
        import requests

        url = f"https://api.telegram.org/bot{self._bot_token}/sendMessage"
        resp = requests.post(url, json={"chat_id": self._chat_id, "text": message}, timeout=10)
        resp.raise_for_status()


class CompositeAlerter:
    def __init__(self, alerters: list[Alerter]) -> None:
        self._alerters = alerters

    def notify(self, message: str) -> None:
        for alerter in self._alerters:
            alerter.notify(message)


def build_alerter(config: AlertConfig) -> Alerter:
    alerters: list[Alerter] = [ConsoleAlerter()]
    if config.telegram_bot_token and config.telegram_chat_id:
        alerters.append(TelegramAlerter(config.telegram_bot_token, config.telegram_chat_id))
    return CompositeAlerter(alerters)


class CooldownGate:
    """Suppresses repeat alerts for the same (symbol, signal) within cooldown_seconds.

    Without this, a monitor polling every 30s would spam an alert on
    every single poll while a real opportunity persists for minutes.
    """

    def __init__(self, cooldown_seconds: int) -> None:
        self._cooldown = cooldown_seconds
        self._last_fired: dict[tuple[str, str], float] = {}

    def should_fire(self, symbol: str, signal_name: str, now: Optional[float] = None) -> bool:
        if signal_name == "NO_ACTION":
            return False
        key = (symbol, signal_name)
        now = now if now is not None else time.time()
        last = self._last_fired.get(key)
        if last is not None and (now - last) < self._cooldown:
            return False
        self._last_fired[key] = now
        return True
