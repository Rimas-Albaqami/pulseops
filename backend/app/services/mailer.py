"""Sends what is waiting in the outbox. Failed emails are tried again, later each time."""

import logging
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Email, Incident, User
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


def send_next(db: Session) -> bool:
    """Sends one email. Returns False when nothing is due."""
    if not get_settings().smtp_host:
        return False
    email = db.scalar(
        select(Email)
        .where(Email.sent_at.is_(None), Email.next_attempt_at <= datetime.now(UTC))
        .order_by(Email.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if email is None:
        return False
    user = db.get(User, email.user_id)
    message = EmailMessage()
    message["From"] = get_settings().smtp_from
    message["To"] = user.email
    message["Subject"] = " ".join(email.subject.split())  # a name may not add mail headers
    message.set_content(email.body)
    email.attempts += 1
    try:
        with _connect() as server:
            server.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        logger.warning("email_failed: %s", type(error).__name__)
        wait = timedelta(seconds=30 * 4 ** (email.attempts - 1))  # 30 s, 2 min, 8 min...
        give_up = email.attempts >= MAX_ATTEMPTS
        email.next_attempt_at = None if give_up else datetime.now(UTC) + wait
        if give_up and email.incident_id:
            add_event(db, db.get(Incident, email.incident_id), "email", "Email could not be sent")
    else:
        email.sent_at = datetime.now(UTC)
        if email.incident_id:
            incident = db.get(Incident, email.incident_id)
            add_event(db, incident, "email", f"Emailed {user.email}: {email.subject}")
    db.commit()
    return True
