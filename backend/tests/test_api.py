from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select, text

from app.core import security
from app.core.config import get_settings
from app.models import Check, Email, Incident, IncidentEvent, User

MONITORS = "/api/v1/monitors"
SHOP = {"name": "Shop", "url": "https://shop.example/health"}


@pytest.fixture
def auth(sign_in):
    return sign_in()


@pytest.fixture
def shop(client, auth):
    return client.post(MONITORS, json=SHOP, headers=auth).json()


def add_checks(db, monitor_id, results, gap=60):
    """Newest last. Each result is (ok, milliseconds)."""
    now = datetime.now(UTC) - timedelta(seconds=5)
    for i, (ok, ms) in enumerate(reversed(results)):
        at = now - timedelta(seconds=gap * i)
        db.add(Check(monitor_id=monitor_id, checked_at=at, ok=ok, slow=False, response_ms=ms))
    db.commit()


def test_create_list_change_pause_delete(client, auth, shop):
    assert shop["state"] == "pending" and shop["interval_seconds"] == 60
    one = f"{MONITORS}/{shop['id']}"
    changed = client.put(one, json=SHOP | {"name": "Shop 2", "slow_ms": 800}, headers=auth)
    assert (changed.json()["name"], changed.json()["slow_ms"]) == ("Shop 2", 800)
    paused = client.patch(one, json={"enabled": False}, headers=auth)
    assert paused.json()["state"] == "paused"
    listed = client.get(MONITORS, headers=auth).json()
    assert len(listed) == 1 and len(listed[0]["strip"]) == 48
    assert client.delete(one, headers=auth).status_code == 204
    assert client.get(MONITORS, headers=auth).json() == []


@pytest.mark.parametrize(
    "change",
    [
        {"url": "ftp://shop.example"},
        {"url": "shop.example"},
        {"url": "https://user:secret@shop.example"},
        {"url": "http://shop.example:notaport"},
        {"method": "DELETE"},
        {"interval_seconds": 5},
        {"interval_seconds": 30, "timeout_seconds": 31},
        {"name": "   "},
    ],
)
def test_bad_settings_are_refused(client, auth, change):
    assert client.post(MONITORS, json=SHOP | change, headers=auth).status_code == 422


def test_monitor_limit(client, auth, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_monitors_per_user", 1)
    assert client.post(MONITORS, json=SHOP, headers=auth).status_code == 201
    assert client.post(MONITORS, json=SHOP, headers=auth).json()["detail"] == "too_many_monitors"


def test_try_settings_without_saving(client, auth, service):
    url = f"{MONITORS}/test"
    assert client.post(url, json={"url": service.url}, headers=auth).json()["ok"]
    hidden = client.post(url, json={"url": "http://100.100.100.200/latest"}, headers=auth)
    assert hidden.json()["error"] == "private_address"
    assert client.get(MONITORS, headers=auth).json() == []


def test_statistics(client, auth, shop, db):
    # 20 checks: 19 good ones with 10, 20 ... 190 ms and one instant failure.
    add_checks(db, shop["id"], [(True, 10 * i) for i in range(1, 20)] + [(False, 1)])
    now = datetime.now(UTC)
    for start, end in ((30, 20), (25 * 60, 23 * 60)):  # minutes ago
        db.add(
            Incident(
                monitor_id=shop["id"],
                kind="down",
                cause="x",
                started_at=now - timedelta(minutes=start),
                detected_at=now - timedelta(minutes=start),
                resolved_at=now - timedelta(minutes=end),
            )
        )
    db.commit()
    stats = client.get(f"{MONITORS}/{shop['id']}/stats?window=24h", headers=auth).json()
    assert (stats["checks"], stats["failed"], stats["uptime"]) == (20, 1, 0.95)
    assert stats["median_ms"] == 100  # the failure does not make the service look fast
    assert stats["p95_ms"] == 181
    # 10 minutes, plus only the last hour of the outage that began before the window.
    assert stats["downtime_seconds"] == pytest.approx(70 * 60, abs=2)
    assert stats["mean_recovery_seconds"] == pytest.approx(65 * 60, abs=2)
    assert sum(b["checks"] for b in stats["series"]) == 20 and len(stats["series"]) == 96
    for window, steps in (("7d", 84), ("30d", 90), ("90d", 90)):
        body = client.get(f"{MONITORS}/{shop['id']}/stats?window={window}", headers=auth).json()
        assert len(body["series"]) == steps and body["checks"] == 20
        assert sum(b["checks"] for b in body["series"]) == 20


@pytest.fixture
def incident(db, shop):
    now = datetime.now(UTC)
    item = Incident(
        monitor_id=shop["id"],
        kind="down",
        cause="No answer in time",
        started_at=now - timedelta(minutes=5),
        detected_at=now,
    )
    db.add(item)
    db.flush()
    db.add(IncidentEvent(incident_id=item.id, kind="opened", at=now))
    db.commit()
    return f"/api/v1/incidents/{item.id}"


def test_incident_life(client, auth, shop, incident):
    assert client.get(MONITORS, headers=auth).json()[0]["state"] == "down"
    for _ in range(2):  # pressing twice does nothing more
        body = client.post(f"{incident}/acknowledge", headers=auth).json()
    assert body["status"] == "acknowledged"
    client.post(f"{incident}/notes", json={"text": "Restarted the database"}, headers=auth)
    client.patch(f"{MONITORS}/{shop['id']}", json={"enabled": False}, headers=auth)
    body = client.get(incident, headers=auth).json()
    assert body["status"] == "resolved"
    assert [e["kind"] for e in body["events"]] == ["opened", "acknowledged", "note", "paused"]
    assert client.post(f"{incident}/acknowledge", headers=auth).status_code == 409
    active = client.get("/api/v1/incidents?state=active", headers=auth).json()
    done = client.get("/api/v1/incidents?state=resolved", headers=auth).json()
    assert active == [] and len(done) == 1


def test_export_neutralises_formulas(client, auth, shop, incident):
    client.put(f"{MONITORS}/{shop['id']}", json=SHOP | {"name": "=HYPERLINK(1)"}, headers=auth)
    content = client.get("/api/v1/incidents/export", headers=auth).content.decode("utf-8-sig")
    assert content.splitlines()[1].startswith("'=HYPERLINK(1),down,No answer in time,")


def test_everything_is_private(client, auth, shop, incident, sign_in):
    other = sign_in("other@example.com")
    one = f"{MONITORS}/{shop['id']}"
    calls = [
        ("GET", one, None),
        ("PUT", one, SHOP),
        ("PATCH", one, {"enabled": False}),
        ("DELETE", one, None),
        ("GET", f"{one}/stats", None),
        ("GET", f"{one}/checks", None),
        ("GET", incident, None),
        ("POST", f"{incident}/acknowledge", None),
        ("POST", f"{incident}/notes", {"text": "x"}),
    ]
    for method, path, body in calls:
        assert client.request(method, path, json=body, headers=other).status_code == 404, path
        assert client.request(method, path, json=body).status_code == 401, path
    assert client.get(MONITORS, headers=other).json() == []
    assert client.get("/api/v1/incidents", headers=other).json() == []
    assert len(client.get("/api/v1/incidents/export", headers=other).text.splitlines()) == 1


def test_email_confirmation(client, db):
    body = {"email": "new@example.com", "full_name": "New", "password": "Str0ngPassw0rd"}
    access = client.post("/api/v1/auth/register", json=body).json()["access_token"]
    sent = db.scalar(select(Email)).body
    token = sent.split("/confirm#")[1].split()[0]
    url = "/api/v1/auth/confirm-email"
    assert client.post(url, json={"token": access}).status_code == 400
    # A confirmation link must not work as a way to sign in.
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/users/me", headers=headers).status_code == 401
    assert client.post(url, json={"token": token}).status_code == 204
    assert db.scalar(select(User)).email_verified_at


def test_closed_registration(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "registration_open", False)
    body = {"email": "new@example.com", "full_name": "New", "password": "Str0ngPassw0rd"}
    assert client.post("/api/v1/auth/register", json=body).status_code == 403


def test_health_reports_a_stopped_worker(client, db):
    assert client.get("/api/v1/health").json()["worker"] == "stopped"
    db.execute(text("INSERT INTO heartbeats VALUES ('worker', now())"))
    db.commit()
    assert client.get("/api/v1/health").json()["worker"] == "ok"


def test_unused_token_kinds_do_not_mix(client, auth, db):
    user = db.scalar(select(User))
    token = security.create_access_token(user.id, user.token_version)
    with pytest.raises(jwt.InvalidTokenError):
        security.decode_email_token(token)
