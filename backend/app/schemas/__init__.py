"""Request and response shapes (the API contract)."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
)

FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]


def _strong(value: str) -> str:
    if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("Password needs at least one letter and one number")
    return value


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: FullName
    password: Password

    _check = field_validator("password")(_strong)


class LoginRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class VerifyRequest(BaseModel):
    token: Annotated[str, StringConstraints(min_length=1, max_length=2000)]


class ProfileUpdate(BaseModel):
    full_name: FullName


class PasswordChange(BaseModel):
    current_password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    new_password: Password

    _check = field_validator("new_password")(_strong)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    email_verified_at: datetime | None
    chat: str | None  # "Slack" or "Discord". The address itself is secret.
    status_slug: str | None
    status_title: str | None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ChatIn(BaseModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class StatusPageIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    slug: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True)]

    @field_validator("slug")
    @classmethod
    def _check_slug(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,38}[a-z0-9]", value):
            raise ValueError("Use 3 to 40 English letters, numbers and dashes")
        return value


# --- monitors ------------------------------------------------------------------------

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Keyword = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _web_address(value: str) -> str:
    value = value.strip()
    try:
        parts = urlsplit(value)
        _ = parts.port  # raises when it is not a number
    except ValueError as exc:
        raise ValueError("Not a valid address") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Use a full address that starts with http:// or https://")
    if parts.username or parts.password:
        raise ValueError("Do not put a user name or password in the address")
    return value


class Target(BaseModel):
    """What a check requests and what counts as healthy."""

    url: Annotated[str, StringConstraints(max_length=2000)]
    method: Literal["GET", "HEAD"] = "GET"
    expected_status: Annotated[int, Field(ge=100, le=599)] = 200
    keyword: Keyword | None = None
    timeout_seconds: Annotated[int, Field(ge=1, le=30)] = 10
    slow_ms: Annotated[int, Field(ge=50, le=30_000)] | None = None

    _check_url = field_validator("url")(_web_address)


class MonitorIn(Target):
    name: Name
    interval_seconds: Annotated[int, Field(ge=1, le=86_400)] = 60
    failure_threshold: Annotated[int, Field(ge=1, le=10)] = 2
    recovery_threshold: Annotated[int, Field(ge=1, le=10)] = 2
    email_alerts: bool = True
    chat_alerts: bool = True
    on_status_page: bool = False


class EnabledUpdate(BaseModel):
    enabled: bool


State = Literal["pending", "up", "slow", "down", "paused"]


class Bucket(BaseModel):
    """One step of a chart. Everything is null or zero when no check ran."""

    at: datetime
    checks: int
    failed: int
    slow: int
    median_ms: int | None
    p95_ms: int | None


class MonitorOut(MonitorIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    enabled: bool
    state: State
    last_checked_at: datetime | None
    active_incident_id: uuid.UUID | None


class MonitorSummary(MonitorOut):
    uptime_24h: float | None
    median_ms_24h: int | None
    strip: list[Bucket]


class CheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    checked_at: datetime
    ok: bool
    slow: bool
    status_code: int | None
    response_ms: int | None
    error: str | None


class Stats(BaseModel):
    checks: int
    failed: int
    uptime: float | None
    median_ms: int | None
    p95_ms: int | None
    incidents: int
    downtime_seconds: int
    mean_recovery_seconds: int | None
    series: list[Bucket]


# --- incidents -----------------------------------------------------------------------


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    at: datetime
    kind: str
    text: str


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    monitor_id: uuid.UUID
    monitor_name: str
    kind: Literal["down", "slow"]
    cause: str
    started_at: datetime
    detected_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None

    @computed_field
    @property
    def status(self) -> Literal["open", "acknowledged", "resolved"]:
        if self.resolved_at:
            return "resolved"
        return "acknowledged" if self.acknowledged_at else "open"


class IncidentDetail(IncidentOut):
    events: list[EventOut]


class NoteIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


# --- public status page ---------------------------------------------------------------
# Visible to everyone. Adding a field here publishes it, so there is no address, no cause,
# no ID and no email below.


class Day(BaseModel):
    at: datetime
    checks: int
    failed: int


class PublicService(BaseModel):
    name: str
    state: State
    uptime: float | None
    days: list[Day]


class PublicIncident(BaseModel):
    service: str
    kind: Literal["down", "slow"]
    being_handled: bool
    started_at: datetime
    resolved_at: datetime | None


class PublicStatus(BaseModel):
    title: str
    checking: bool  # false when the worker has stopped, so the states may be out of date
    services: list[PublicService]
    incidents: list[PublicIncident]
