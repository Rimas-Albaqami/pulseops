"""Sends what is waiting in the outbox. Failed messages are tried again, later each time."""

import logging
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Email, Incident, User
from app.services import chat
from app.services.incidents import add_event

logger = logging.getLogger("pulseops")
MAX_ATTEMPTS = 6


def _connect() -> smtplib.SMTP:
    settings = get_settings()
    context = ssl.create_default_context()
    if settings.smtp_security == "ssl":
        server = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=15, context=context
        )
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
        if settings.smtp_security == "starttls":
            server.starttls(context=context)
    if settings.smtp_user:
        server.login(settings.smtp_user, settings.smtp_password)
    return server


def _send_email(item: Email, user: User) -> str:
    message = EmailMessage()
    message["From"] = get_settings().smtp_from
    message["To"] = user.email
    message["Subject"] = " ".join(item.subject.split())  # a name may not add mail headers
    message.set_content(item.body)
    with _connect() as server:
        server.send_message(message)
    return f"Emailed {user.email}: {item.subject}"


def _send_chat(item: Email, user: User) -> str:
    if not user.chat_webhook:  # disconnected after this was written
        raise chat.ChatError(final=True)
    chat.send(user.chat_webhook, item.body)
    return f"Sent to {user.chat}: {item.subject}"


def send_next(db: Session) -> bool:
    """Sends one message. Returns False when nothing is due."""
    channels = ["chat", "email"] if get_settings().smtp_host else ["chat"]
    item = db.scalar(
        select(Email)
        .where(
            Email.sent_at.is_(None),
            Email.next_attempt_at <= datetime.now(UTC),
            Email.channel.in_(channels),
        )
        .order_by(Email.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if item is None:
        return False
    user = db.get(User, item.user_id)
    item.attempts += 1
    done = None
    try:
        done = (_send_chat if item.channel == "chat" else _send_email)(item, user)
    except (OSError, smtplib.SMTPException, chat.ChatError) as error:
        logger.warning("%s_failed: %s", item.channel, type(error).__name__)
        wait = timedelta(seconds=30 * 4 ** (item.attempts - 1))  # 30 s, 2 min, 8 min...
        give_up = item.attempts >= MAX_ATTEMPTS or getattr(error, "final", False)
        item.next_attempt_at = None if give_up else datetime.now(UTC) + wait
        if give_up:
            done = f"{'Chat message' if item.channel == 'chat' else 'Email'} could not be sent"
    else:
        item.sent_at = datetime.now(UTC)
    if done and item.incident_id:
        add_event(db, db.get(Incident, item.incident_id), item.channel, done)
    db.commit()
    return True
