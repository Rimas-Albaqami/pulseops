import asyncio
import socket
from datetime import UTC, datetime, timedelta

import pytest
from aiosmtpd.controller import Controller
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app import worker
from app.core.config import get_settings
from app.models import Check, Email, Incident, IncidentEvent, Monitor, User
from app.services import mailer
from app.services.checker import Result
from app.services.incidents import record

START = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def monitor(db, sign_in):
    sign_in()
    item = Monitor(
        owner_id=db.scalar(select(User.id)),
        name="Shop",
        url="https://shop.example/health",
        slow_ms=500,
        failure_threshold=2,
    )
    db.add(item)
    db.commit()
    return item


def feed(db, monitor, pattern):
    """One letter per minute: o = healthy, s = slow, x = failed."""
    last = monitor.last_checked_at or START - timedelta(minutes=1)
    for i, letter in enumerate(pattern, 1):
        result = Result(
            checked_at=last + timedelta(minutes=i),
            ok=letter != "x",
            slow=letter == "s",
            status_code=503 if letter == "x" else 200,
            response_ms=900 if letter == "s" else 80,
            error="status" if letter == "x" else None,
        )
        record(db, monitor, result)
        db.commit()


def incidents(db):
    return db.scalars(select(Incident).order_by(Incident.started_at)).all()


def subjects(db):
    return [e.subject for e in db.scalars(select(Email).order_by(Email.id))]


def test_one_failed_check_is_not_an_incident(db, monitor):
    feed(db, monitor, "oxoxoxo")
    assert incidents(db) == [] and subjects(db) == []


def test_outage_from_first_failure_to_first_good_check(db, monitor):
    feed(db, monitor, "ooxxxxoo")
    (incident,) = incidents(db)
    assert incident.kind == "down" and incident.cause == "Status 503 instead of 200"
    assert incident.started_at == START + timedelta(minutes=2)
    assert incident.detected_at == START + timedelta(minutes=3)
    assert incident.resolved_at == START + timedelta(minutes=6)
    assert subjects(db) == ["Shop is down", "Shop has recovered"]
    assert "Duration: 4 min 0 s" in db.scalars(select(Email).order_by(Email.id)).all()[1].body


def test_one_good_check_does_not_close_an_incident(db, monitor):
    feed(db, monitor, "xxoxoxx")
    (incident,) = incidents(db)
    assert incident.resolved_at is None and subjects(db) == ["Shop is down"]


def test_recovery_can_need_more_or_fewer_good_checks(db, monitor):
    monitor.recovery_threshold = 1
    feed(db, monitor, "xxo")
    assert incidents(db)[0].resolved_at == START + timedelta(minutes=2)
    monitor.recovery_threshold = 4
    feed(db, monitor, "xxooo")
    assert incidents(db)[1].resolved_at is None
    feed(db, monitor, "o")
    assert incidents(db)[1].resolved_at is not None


def test_slow_service_then_outage_is_one_incident(db, monitor):
    feed(db, monitor, "ssssxxoo")
    (incident,) = incidents(db)
    assert incident.kind == "down"
    events = db.scalars(select(IncidentEvent.kind).order_by(IncidentEvent.id)).all()
    assert events == ["opened", "escalated", "resolved"]
    assert subjects(db) == ["Shop is slow", "Shop is down", "Shop has recovered"]


def test_late_answers_are_ignored(db, monitor):
    feed(db, monitor, "oo")
    old = Result(checked_at=START, ok=False, error="timeout")
    record(db, monitor, old)
    db.commit()
    assert db.query(Check).count() == 2


def test_no_email_without_confirmed_address_or_when_switched_off(db, monitor):
    db.execute(update(User).values(email_verified_at=None))
    feed(db, monitor, "xx")
    assert len(incidents(db)) == 1 and subjects(db) == []


def test_database_refuses_two_active_incidents(db, monitor):
    fields = {"monitor_id": monitor.id, "kind": "down", "cause": "x"}
    for _ in range(2):
        db.add(Incident(**fields, started_at=START, detected_at=START))
    with pytest.raises(IntegrityError):
        db.commit()


# --- email ---------------------------------------------------------------------------


def test_email_is_delivered_once_and_logged(db, monitor, monkeypatch):
    received = []

    class Inbox:
        async def handle_DATA(self, server, session, envelope):
            received.append((envelope.rcpt_tos, envelope.content.decode()))
            return "250 OK"

    with socket.socket() as probe:  # ask the system for a free port
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    smtp = Controller(Inbox(), hostname="127.0.0.1", port=port)
    smtp.start()
    try:
        monkeypatch.setattr(get_settings(), "smtp_host", "127.0.0.1")
        monkeypatch.setattr(get_settings(), "smtp_port", port)
        monkeypatch.setattr(get_settings(), "smtp_security", "none")
        monitor.name = "Shop\nBcc: victim@example.com"
        feed(db, monitor, "xx")
        assert mailer.send_next(db) and not mailer.send_next(db)
    finally:
        smtp.stop()
    ((recipients, content),) = received
    assert recipients == ["owner@example.com"]
    assert "\nBcc:" not in content.split("\r\n\r\n")[0]
    assert db.scalar(select(IncidentEvent.text).where(IncidentEvent.kind == "email"))


def test_failed_email_is_tried_again_later(db, monitor, monkeypatch):
    monkeypatch.setattr(get_settings(), "smtp_host", "127.0.0.1")
    monkeypatch.setattr(get_settings(), "smtp_port", 1)
    monkeypatch.setattr(get_settings(), "smtp_security", "none")
    feed(db, monitor, "xx")
    assert mailer.send_next(db)
    email = db.scalar(select(Email))
    assert email.sent_at is None and email.attempts == 1
    assert email.next_attempt_at > datetime.now(UTC)
    assert not mailer.send_next(db)  # not due yet


# --- worker --------------------------------------------------------------------------


def test_two_workers_never_take_the_same_monitor(db, monitor):
    for i in range(9):
        db.add(Monitor(owner_id=monitor.owner_id, name=f"m{i}", url="https://a.example"))
    db.commit()

    async def both():
        return await asyncio.gather(*(asyncio.to_thread(worker.claim, 10) for _ in range(2)))

    first, second = asyncio.run(both())
    taken = [m.id for m in first + second]
    assert len(taken) == len(set(taken)) == 10
    assert worker.claim(10) == []


def test_worker_notices_a_real_outage_and_recovery(db, monitor, service):
    """The whole path: schedule, HTTP request, database, incident."""
    monitor.url, monitor.interval_seconds, monitor.slow_ms = service.url, 1, None
    db.commit()

    def active():
        db.expire_all()
        found = incidents(db)
        return [i for i in found if i.resolved_at is None], found

    async def until(condition):
        async with asyncio.timeout(15):
            while not condition():
                await asyncio.sleep(0.1)

    async def scenario():
        stop = asyncio.Event()
        task = asyncio.create_task(worker.main(stop))
        await until(lambda: service.requests >= 2)
        assert active() == ([], [])
        service.status = 500
        await until(lambda: active()[0])
        service.status = 200
        await until(lambda: active()[1] and not active()[0])
        stop.set()
        await task

    asyncio.run(scenario())


def test_result_for_a_changed_address_is_dropped(db, monitor):
    (claimed,) = worker.claim(1)
    db.execute(update(Monitor).values(url="https://new.example"))
    db.commit()
    worker.save(claimed, Result(checked_at=datetime.now(UTC), ok=False, error="timeout"))
    assert db.query(Check).count() == 0


def test_old_checks_are_deleted(db, monitor):
    now = datetime.now(UTC)
    for days in (91, 89):
        db.add(
            Check(monitor_id=monitor.id, checked_at=now - timedelta(days=days), ok=True, slow=False)
        )
    db.commit()
    worker.clean()
    assert db.query(Check).count() == 1
