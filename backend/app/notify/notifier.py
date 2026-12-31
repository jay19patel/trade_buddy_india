"""Notifications by email. A failed send is logged, never retried in a loop and never turned
into another notification."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.settings import Settings

log = logging.getLogger(__name__)

SMTP_TIMEOUT = 20


class NotifyError(Exception):
    """Safe to show: never carries a token or a password."""


def enabled(s: Settings) -> list[str]:
    return ["email"] if s.notify_email and s.email_smtp_host and s.email_recipients else []


def send(s: Settings, subject: str, text: str) -> dict[str, str]:
    """By email, when it is on and complete. Returns channel -> "ok" or the error."""
    if not enabled(s):
        return {}
    try:
        _email(s, f"TradeBuddy · {subject}", text)
    except NotifyError as exc:
        log.warning("notify_failed channel=email error=%s", exc)
        return {"email": str(exc)}
    return {"email": "ok"}


def _email(s: Settings, subject: str, text: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = s.email_smtp_user or f"tradebuddy@{s.email_smtp_host}"
    msg["To"] = ", ".join(s.email_recipients)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="tradebuddy")
    msg.set_content(text)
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
