"""Database tables."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.services.chat import service_name


class Base(DeclarativeBase):
    pass


def _key() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _key()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    full_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    # Bumping this number invalidates every access token issued before.
    token_version: Mapped[int] = mapped_column(default=0, server_default="0")
    # Alerts only go to a confirmed address, so nobody can sign a stranger up for them.
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Slack or Discord address for alerts. It works like a password, so the API never returns it.
    chat_webhook: Mapped[str | None] = mapped_column(String(500))
    # The public page lives at /status/<slug>. Without a slug there is no page.
    status_slug: Mapped[str | None] = mapped_column(String(40), unique=True)
    status_title: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = _now()

    @property
    def chat(self) -> str | None:
        return service_name(self.chat_webhook) if self.chat_webhook else None


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = _key()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # True when it was replaced by a newer token, rather than ended by signing out.
    rotated: Mapped[bool] = mapped_column(default=False, server_default="false")


class Monitor(Base):
    """One address that is checked on a schedule."""

    __tablename__ = "monitors"
    __table_args__ = (
        # The worker asks "what is due?" every second, so that question gets its own index.
        Index("ix_monitors_due", "next_check_at", postgresql_where=text("enabled")),
    )

    id: Mapped[uuid.UUID] = _key()
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(String(2000))
    method: Mapped[str] = mapped_column(String(4), default="GET")
    expected_status: Mapped[int] = mapped_column(default=200)
    keyword: Mapped[str | None] = mapped_column(String(200))
    interval_seconds: Mapped[int] = mapped_column(default=60)
    timeout_seconds: Mapped[int] = mapped_column(default=10)
    slow_ms: Mapped[int | None]
    failure_threshold: Mapped[int] = mapped_column(default=2)
    recovery_threshold: Mapped[int] = mapped_column(default=2, server_default="2")
    email_alerts: Mapped[bool] = mapped_column(default=True)
    chat_alerts: Mapped[bool] = mapped_column(default=True, server_default="true")
    on_status_page: Mapped[bool] = mapped_column(default=False, server_default="false")
    enabled: Mapped[bool] = mapped_column(default=True)

    # Live state, written by the worker together with each check.
    next_check_at: Mapped[datetime] = _now()
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    down_streak: Mapped[int] = mapped_column(default=0)
    bad_streak: Mapped[int] = mapped_column(default=0)
    good_streak: Mapped[int] = mapped_column(default=0)
    bad_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    good_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class Check(Base):
    """The result of one request. By far the largest table, so it stays narrow."""

    __tablename__ = "checks"
    __table_args__ = (Index("ix_checks_monitor_time", "monitor_id", "checked_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    monitor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("monitors.id", ondelete="CASCADE"))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool]
    slow: Mapped[bool]
    status_code: Mapped[int | None]
    response_ms: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(String(40))


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        # The database itself guarantees one active incident per monitor, even if two
        # workers ever process the same monitor at once.
        Index(
            "uq_incident_active",
            "monitor_id",
            unique=True,
            postgresql_where=text("resolved_at IS NULL"),
        ),
        Index("ix_incidents_monitor_started", "monitor_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = _key()
    monitor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("monitors.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10))  # "down" or "slow"
    cause: Mapped[str] = mapped_column(String(200))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # first bad check
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # threshold reached
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IncidentEvent(Base):
    """The timeline of an incident. Rows are only ever added."""

    __tablename__ = "incident_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), index=True
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # opened, escalated, acknowledged, note, resolved, paused, email, chat
    kind: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text, default="")


class Email(Base):
    """Outbox. Written in the same transaction as the incident, sent afterwards, so an
    alert is neither lost when the mail server is down nor sent for a rolled-back change.
    Chat messages wait in the same queue, with their own channel."""

    __tablename__ = "emails"
    __table_args__ = (
        Index("ix_emails_due", "next_attempt_at", postgresql_where=text("sent_at IS NULL")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    incident_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE")
    )
    channel: Mapped[str] = mapped_column(String(10), default="email", server_default="email")
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Heartbeat(Base):
    """Who watches the watcher: the worker signs in here, and the API reports if it stops."""

    __tablename__ = "heartbeats"

    name: Mapped[str] = mapped_column(String(50), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
