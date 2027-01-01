"""Process bootstrap: only what is needed before the database opens. Everything else is a runtime
setting stored in the database and edited on the Settings page (`app.settings`)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
ENV_FILES = (BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env")  # later files win
DEFAULT_AUTH_PIN = "242425"


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILES, extra="ignore")

    # The database; the raw NSE files are kept beside it, in `nse/`.
    db_path: str = str(BACKEND_DIR / "data" / "tradebuddy.db")
    # Celery's broker. Database 3, so another project on the same Redis is left alone.
    redis_url: str = "redis://127.0.0.1:6379/3"
    log_level: str = "INFO"
    log_json: bool = False  # one JSON object per log line, for production
    # The dashboard PIN until it is changed from the Settings page (then it is an Argon2 hash in the
    # database and this value stops mattering).
    auth_pin: str = DEFAULT_AUTH_PIN
    # Telegram alerts: the bot's token from @BotFather, and the chat it writes to.
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    # Real orders, semi-automatic or automatic, are impossible while this is false.
    live_trading: bool = False
    session_days: int = 7
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    @property
    def raw_dir(self) -> Path:
        return Path(self.db_path).parent / "nse"


@lru_cache
def get_config() -> Config:
    return Config()
