"""Email: sent when it is set up and on, and its password never in an error or a log."""

from __future__ import annotations

import smtplib

import pytest

from app.notify import notifier
from app.settings import Settings

ON = Settings(notify_email=True, email_to="a@b.in", email_smtp_host="smtp.test", email_smtp_user="me", email_smtp_pass="very-secret")


def test_it_is_off_until_it_is_switched_on_and_complete() -> None:
    assert notifier.enabled(ON) == ["email"]
    for missing in ({"notify_email": False}, {"email_to": ""}, {"email_smtp_host": ""}):
        assert notifier.enabled(ON.model_copy(update=missing)) == []


def test_a_failure_never_says_the_password(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise smtplib.SMTPAuthenticationError(535, b"bad login me very-secret")
    monkeypatch.setattr(notifier.smtplib, "SMTP", refuse)
    result = notifier.send(ON, "Test", "x")["email"]
    assert result == "email failed: SMTPAuthenticationError 535" and "very-secret" not in result + caplog.text
