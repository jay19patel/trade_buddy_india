"""Telegram: sent when it is set up, and its token never in an error or a log."""

from __future__ import annotations

import logging

import httpx
import pytest

from app.config import get_config
from app.notify import notifier
from app.settings import Settings

TOKEN = "123:very-secret"
ON = Settings(notify_telegram=True)


@pytest.fixture
def telegram(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    get_config.cache_clear()


def test_it_is_off_without_its_token_or_its_switch(telegram: None, monkeypatch: pytest.MonkeyPatch) -> None:
    assert notifier.enabled(ON) == ["telegram"] and notifier.enabled(Settings()) == []
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    get_config.cache_clear()
    assert notifier.enabled(ON) == []


def test_a_message_goes_to_the_chat_and_is_cut_to_what_telegram_takes(telegram: None, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict] = []
    monkeypatch.setattr(notifier.httpx, "post", lambda url, json, timeout: sent.append(json) or httpx.Response(200))
    assert notifier.send(ON, "Test", "x" * 5000) == {"telegram": "ok"}
    assert sent[0]["chat_id"] == "42" and len(sent[0]["text"]) == notifier.TELEGRAM_MAX


def test_a_failure_never_says_the_token(telegram: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def down(url: str, **_: object) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {url}")
    for answer in (down, lambda *_, **__: httpx.Response(401)):
        monkeypatch.setattr(notifier.httpx, "post", answer)
        result = notifier.send(ON, "Test", "x")["telegram"]
        assert result.startswith("telegram") and TOKEN not in result + caplog.text
    assert logging.getLogger("httpx").level == logging.WARNING  # at INFO it would log the address
