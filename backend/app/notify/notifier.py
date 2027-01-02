"""Notifications by email. A failed send is logged, never retried in a loop and never turned
into another notification."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.core.db import kv_get, kv_set
from app.settings import Settings

log = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs every address asked for

SMTP_TIMEOUT = 20


class NotifyError(Exception):
    """Safe to show: never carries a password."""


def enabled(s: Settings) -> list[str]:
    return ["email"] if s.notify_email and s.email_smtp_host and s.email_recipients else []


def _to(s: Settings) -> list[str]:
    return [s.email_smtp_host, *s.email_recipients]


def tested(s: Settings) -> bool:
    """Whether it is on, and a message went out to these very addresses."""
    return bool(enabled(s)) and kv_get("notify:worked") == _to(s)


def send(s: Settings, subject: str, text: str) -> dict[str, str]:
    """By every channel that is on and complete. Returns channel -> "ok" or the error."""
    results = {}
    for channel in enabled(s):
        try:
            _email(s, f"TradeBuddy · {subject}", text)
            results[channel] = "ok"
            if not tested(s):
                kv_set("notify:worked", _to(s))
        except NotifyError as exc:
            log.warning("notify_failed channel=%s error=%s", channel, exc)
            results[channel] = str(exc)
    return results


def email_pdf(s: Settings, subject: str, text: str, name: str, pdf: bytes) -> None:
    """A report the owner asked for: it goes even while the automatic emails are off. Raises `NotifyError`."""
    if not (s.email_smtp_host and s.email_recipients):
        raise NotifyError("email is not set up: fill in To and the SMTP fields under Settings, Notifications")
    _email(s, f"TradeBuddy · {subject}", text, (name, pdf))


def _email(s: Settings, subject: str, text: str, pdf: tuple[str, bytes] | None = None) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = s.email_smtp_user or f"tradebuddy@{s.email_smtp_host}"
    msg["To"] = ", ".join(s.email_recipients)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="tradebuddy")
    msg.set_content(text)
    if pdf:
        msg.add_attachment(pdf[1], maintype="application", subtype="pdf", filename=pdf[0])
    try:
        if s.email_smtp_port == 465:
            with smtplib.SMTP_SSL(s.email_smtp_host, s.email_smtp_port, timeout=SMTP_TIMEOUT, context=ssl.create_default_context()) as smtp:
                if s.email_smtp_user:
                    smtp.login(s.email_smtp_user, s.email_smtp_pass)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(s.email_smtp_host, s.email_smtp_port, timeout=SMTP_TIMEOUT) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                if s.email_smtp_user:
                    smtp.login(s.email_smtp_user, s.email_smtp_pass)
                smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        # The exception text can echo the login; keep only its type and the server's code.
        code = getattr(exc, "smtp_code", "")
        raise NotifyError(f"email failed: {type(exc).__name__} {code}".strip()) from exc
