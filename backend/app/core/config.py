"""Application settings, read from environment variables (or a local .env file)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    # No default on purpose: the app must not start with a guessable signing key.
    jwt_secret: str = Field(min_length=32)
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cookie_secure: bool = False  # set to true when served over HTTPS
    login_attempts_per_minute: int = 10
    registration_open: bool = True
    public_url: str = "http://localhost:5173"  # used for links in emails

    max_monitors_per_user: int = 20
    min_interval_seconds: int = 30
    retention_days: int = 90
    worker_concurrency: int = 50
    # Exact host names that may resolve to private addresses, for your own test services.
    # Leave empty in production: see app/services/checker.py for what this protects.
    allowed_private_hosts: list[str] = []

    smtp_host: str = ""  # empty: alerts are recorded in the app but not emailed
    smtp_port: int = 465
    smtp_security: Literal["ssl", "starttls", "none"] = "ssl"
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "PulseOps <alerts@localhost>"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
