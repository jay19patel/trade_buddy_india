"""Runtime settings, stored in the database and edited on the Settings page.

Few on purpose: every field is a decision the owner can make well. Secrets are never returned:
`public()` masks them, and a blank secret in an update means "keep".
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.db import kv_get, kv_set
from app.errors import SettingsError

SECRET_FIELDS = ("email_smtp_pass", "fyers_secret", "ai_key", "ai_key_2", "ai_key_3")
TIMES = ("market_opens", "fno_closes", "market_closes", "auction_ends")  # in the order they come
HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"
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

    # The trade plan: what may be risked, and how.
    mode: Literal["paper", "semi", "live"] = "paper"  # changed only through `risk.set_mode`
    capital: float = Field(100_000, ge=1_000, le=100_000_000)
    trade_risk_pct: float = Field(1.0, ge=0.1, le=5)
    day_loss_pct: float = Field(2.0, ge=0.1, le=10)
    max_positions: int = Field(5, ge=1, le=20)
    max_per_sector: int = Field(2, ge=1, le=20)
    min_turnover_cr: float = Field(10, ge=1, le=1000)
    intraday_exit: str = Field("15:00", pattern=HHMM)
    trail: bool = False  # at the first target move the stop to the entry and go on to the second

    # The cash market's day. Stocks traded in F&O stop earlier, for a closing auction.
    market_opens: str = Field("09:15", pattern=HHMM)
    fno_closes: str = Field("15:15", pattern=HHMM)
    market_closes: str = Field("15:30", pattern=HHMM)
    auction_ends: str = Field("15:35", pattern=HHMM)

    fyers_app_id: str = Field("", max_length=60)
    fyers_secret: str = Field("", max_length=200)
    # Where FYERS sends the browser after a login: what the app was created with there, to the letter.
    fyers_redirect: str = Field("https://trade.fyers.in/api-login/redirect-uri/index.html", max_length=300, pattern=r"^https?://\S+$")

    # The AI agents. A model is named as LiteLLM names it, "provider/model"; the second and third are asked when the one before fails.
    ai_enabled: bool = False
    ai_auto: bool = False  # approve, and manage what they approved, on paper only; else they advise
    ai_model: str = Field("anthropic/claude-opus-5-6", max_length=120)
    ai_key: str = Field("", max_length=400)
    ai_model_2: str = Field("", max_length=120)
    ai_key_2: str = Field("", max_length=400)
    ai_model_3: str = Field("", max_length=120)
    ai_key_3: str = Field("", max_length=400)
    ai_day_usd: float = Field(2.0, ge=0, le=100)
    ai_day_calls: int = Field(60, ge=0, le=1000)  # also holds a model whose price is not known

    @field_validator("fyers_app_id", "fyers_redirect", "ai_model", "ai_model_2", "ai_model_3", mode="before")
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
    if "mode" in changes:
        raise SettingsError("mode: it is changed on the Live Monitor page, with its own checks")
    unknown = set(changes) - set(Settings.model_fields)
    if unknown:
        raise SettingsError(f"unknown setting(s): {', '.join(sorted(unknown))}")
    kept = {k: v for k, v in changes.items() if k not in SECRET_FIELDS or str(v or "").strip()}
    try:
        new = Settings.model_validate(current.model_dump() | kept)
    except ValidationError as exc:
        raise SettingsError(_message(exc)) from exc
    times = [getattr(new, name) for name in TIMES]
    if times != sorted(times):
        raise SettingsError("market times: they must run from the opening, through the F&O stocks' close and the market's close, to the auction's end")
    return new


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
