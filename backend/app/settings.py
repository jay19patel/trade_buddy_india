"""Runtime settings, stored in the database and edited on the Settings page.

Few on purpose: every field is a decision the owner can make well. Secrets are never returned:
`public()` masks them, and a blank secret in an update means "keep".
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.db import kv_get, kv_set
from app.errors import SettingsError

SECRET_FIELDS = ("email_smtp_pass", "fyers_secret")
EMAIL = re.compile(r"^[^@\s,]+@[^@\s,]+\.[^@\s,]+$")


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    notify_email: bool = False
    email_to: str = Field("", max_length=500)
    email_smtp_host: str = Field("", max_length=253)
    email_smtp_port: int = Field(587, ge=1, le=65535)
    email_smtp_user: str = Field("", max_length=200)
    email_smtp_pass: str = Field("", max_length=200)
    daily_report: bool = True  # sent once a day's data is in and the research has run on it

    fyers_app_id: str = Field("", max_length=60)
    fyers_secret: str = Field("", max_length=200)
    # Where FYERS sends the browser after a login: what the app was created with there, to the letter.
    fyers_redirect: str = Field("https://trade.fyers.in/api-login/redirect-uri/index.html", max_length=300, pattern=r"^https?://\S+$")

    @field_validator("fyers_app_id", "fyers_redirect", mode="before")
    @classmethod
    def _trim(cls, v: str) -> str:
        return str(v).strip()

    @field_validator("email_to")
    @classmethod
    def _emails(cls, v: str) -> str:
        v = v.strip()
        if v and not all(EMAIL.match(a.strip()) for a in v.split(",") if a.strip()):
            raise ValueError("must be email addresses separated by commas")
        return v

    @property
    def email_recipients(self) -> list[str]:
        return [a.strip() for a in self.email_to.split(",") if a.strip()]

    def public(self) -> dict[str, Any]:
        return self.model_dump() | {name: "set" if getattr(self, name) else "" for name in SECRET_FIELDS}


def _message(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err["loc"]) or "settings"
        parts.append(f"{where}: {err['msg'].removeprefix('Value error, ')}")
    return "; ".join(parts)


def apply_changes(current: Settings, changes: dict[str, Any]) -> Settings:
    unknown = set(changes) - set(Settings.model_fields)
    if unknown:
        raise SettingsError(f"unknown setting(s): {', '.join(sorted(unknown))}")
    kept = {k: v for k, v in changes.items() if k not in SECRET_FIELDS or str(v or "").strip()}
    try:
        return Settings.model_validate(current.model_dump() | kept)
    except ValidationError as exc:
        raise SettingsError(_message(exc)) from exc


def from_stored(values: dict[str, Any]) -> Settings:
    """Stored values are filtered field by field: one that no longer validates falls back to its default."""
    kept: dict[str, Any] = {}
    for name, value in values.items():
        if name not in Settings.model_fields:
            continue
        try:
            Settings.model_validate({name: value})
        except ValidationError:
            continue
        kept[name] = value
    return Settings.model_validate(kept)


def load() -> Settings:
    return from_stored(kv_get("settings") or {})


def save(settings: Settings) -> None:
    kv_set("settings", settings.model_dump())


def changed_fields(before: Settings, after: Settings) -> list[str]:
    return [f for f in Settings.model_fields if getattr(before, f) != getattr(after, f)]
