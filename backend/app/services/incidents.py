"""The incident state machine. Called with every check, inside the same transaction.

    healthy --(N bad checks in a row)--> incident --(M good checks in a row)--> healthy

Waiting for several checks avoids an alert for every lost packet. The incident still
starts at the FIRST bad check, so the recorded outage is not shorter than the real one.
N and M are settings of each monitor.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Check, Email, Incident, IncidentEvent, Monitor, User
from app.services.checker import Result, describe


def active_incident(db: Session, monitor: Monitor) -> Incident | None:
    return db.scalar(
        select(Incident).where(Incident.monitor_id == monitor.id, Incident.resolved_at.is_(None))
    )


def add_event(db: Session, incident: Incident, kind: str, text: str = "", at=None) -> None:
    db.add(IncidentEvent(incident_id=incident.id, kind=kind, text=text, at=at or datetime.now(UTC)))


def record(db: Session, monitor: Monitor, result: Result) -> None:
    """Saves a check and opens, escalates or resolves an incident. The caller commits."""
    at = result.checked_at
    if monitor.last_checked_at and at <= monitor.last_checked_at:
        return  # a late answer must not overwrite newer state
    db.add(
        Check(
            monitor_id=monitor.id,
            checked_at=at,
            ok=result.ok,
            slow=result.slow,
            status_code=result.status_code,
            response_ms=result.response_ms,
            error=result.error,
        )
    )
    monitor.last_checked_at = at
    if result.ok and not result.slow:
        monitor.good_since = monitor.good_since or at
        monitor.good_streak += 1
        monitor.down_streak = monitor.bad_streak = 0
        monitor.bad_since = None
    else:
        monitor.bad_since = monitor.bad_since or at
        monitor.bad_streak += 1
        monitor.down_streak = 0 if result.ok else monitor.down_streak + 1
        monitor.good_streak = 0
        monitor.good_since = None

    incident = active_incident(db, monitor)
    limit = monitor.failure_threshold
    cause = "" if result.ok and not result.slow else describe(result, monitor)
    if incident is None:
        if monitor.bad_streak >= limit:
            kind = "down" if monitor.down_streak >= limit else "slow"
            if kind == "slow" and not result.ok:
                return  # bad checks of mixed kinds: wait for the next one to decide
            incident = Incident(
                monitor_id=monitor.id,
                kind=kind,
                cause=cause,
                started_at=monitor.bad_since,
                detected_at=at,
            )
            db.add(incident)
            db.flush()
            add_event(db, incident, "opened", cause, at)
            _alert(db, monitor, incident, "is down" if kind == "down" else "is slow")
    elif monitor.good_streak >= monitor.recovery_threshold:
        incident.resolved_at = monitor.good_since
        add_event(db, incident, "resolved", "The service is healthy again", at)
        _alert(db, monitor, incident, "has recovered")
    elif incident.kind == "slow" and monitor.down_streak >= limit:
        incident.kind, incident.cause = "down", cause
        add_event(db, incident, "escalated", cause, at)
        _alert(db, monitor, incident, "is down")


def pause(db: Session, monitor: Monitor) -> None:
    monitor.enabled = False
    monitor.down_streak = monitor.bad_streak = monitor.good_streak = 0
    monitor.bad_since = monitor.good_since = None
    if incident := active_incident(db, monitor):
        incident.resolved_at = datetime.now(UTC)
        add_event(db, incident, "paused", "Closed because monitoring was paused")


def _alert(db: Session, monitor: Monitor, incident: Incident, what: str) -> None:
    user = db.get(User, monitor.owner_id)
    channels = []
    if monitor.email_alerts and user.email_verified_at:
        channels.append("email")
    if monitor.chat_alerts and user.chat_webhook:
        channels.append("chat")

    def moment(value: datetime) -> str:
        return f"{value.astimezone(UTC):%d %b %Y, %H:%M:%S} UTC"

    lines = [f"{monitor.name} {what}.", "", f"Address: {monitor.url}", f"Cause: {incident.cause}"]
    lines.append(f"Started: {moment(incident.started_at)}")
    if incident.resolved_at:
        lines.append(f"Recovered: {moment(incident.resolved_at)}")
        lines.append(f"Duration: {duration(incident.resolved_at - incident.started_at)}")
    lines += ["", f"Details: {get_settings().public_url}/incidents/{incident.id}"]
    for channel in channels:
        db.add(
            Email(
                user_id=user.id,
                incident_id=incident.id,
                channel=channel,
                subject=f"{monitor.name} {what}",
                body="\n".join(lines),
            )
        )


def duration(value: timedelta) -> str:
    seconds = max(int(value.total_seconds()), 0)
    hours, minutes = seconds // 3600, seconds % 3600 // 60
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min {seconds % 60} s" if minutes else f"{seconds} s"
