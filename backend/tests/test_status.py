from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.models import Check, Incident, IncidentEvent, Monitor
from tests.test_api import MONITORS, SHOP, add_checks

PAGE = "/api/v1/users/me/status-page"
PUBLIC = "/api/v1/status/my-shop"


@pytest.fixture
def auth(sign_in):
    return sign_in()


@pytest.fixture
def page(client, auth):
    """A page with one public service and one private service."""
    client.put(PAGE, json={"title": "My shop", "slug": "My-Shop"}, headers=auth)
    shown = SHOP | {"name": "Checkout", "on_status_page": True}
    client.post(MONITORS, json=SHOP | {"name": "Secret admin"}, headers=auth)
    return client.post(MONITORS, json=shown, headers=auth).json()


def test_page_shows_only_what_was_chosen(client, page, db):
    add_checks(db, page["id"], [(True, 50)] * 3 + [(False, 1)])
    now = datetime.now(UTC)
    for monitor_id in db.scalars(select(Monitor.id)).all():
        item = Incident(
            monitor_id=monitor_id,
            kind="down",
            cause="Status 503 instead of 200",
            started_at=now - timedelta(minutes=5),
            detected_at=now,
        )
        db.add(item)
        db.flush()
        db.add(IncidentEvent(incident_id=item.id, kind="note", text="DB password leaked", at=now))
    db.commit()
    answer = client.get(PUBLIC)  # no sign-in
    body = answer.json()
    assert body["title"] == "My shop" and body["checking"] is False
    (service,) = body["services"]
    assert (service["name"], service["state"], service["uptime"]) == ("Checkout", "down", 0.75)
    assert len(service["days"]) == 90 and sum(d["checks"] for d in service["days"]) == 4
    (incident,) = body["incidents"]
    assert incident["service"] == "Checkout" and incident["resolved_at"] is None
    for private in ("Secret admin", "shop.example", "503", "password", "owner@", page["id"]):
        assert private not in answer.text, private


def test_hiding_a_service_works_at_once(client, auth, page):
    assert len(client.get(PUBLIC).json()["services"]) == 1
    hidden = SHOP | {"name": "Checkout", "on_status_page": False}
    client.put(f"{MONITORS}/{page['id']}", json=hidden, headers=auth)
    assert client.get(PUBLIC).json()["services"] == []
    assert client.delete(PAGE, headers=auth).json()["status_slug"] is None
    assert client.get(PUBLIC).status_code == 404


def test_history_is_not_calculated_for_every_visit(client, page, db):
    client.get(PUBLIC)
    add_checks(db, page["id"], [(True, 50)])
    assert client.get(PUBLIC).json()["services"][0]["uptime"] is None


def test_old_incidents_are_left_out(client, page, db):
    now = datetime.now(UTC)
    for days in (20, 2):
        at = now - timedelta(days=days)
        fields = {"kind": "down", "cause": "x", "started_at": at, "detected_at": at}
        db.add(Incident(monitor_id=page["id"], resolved_at=at + timedelta(minutes=3), **fields))
    db.commit()
    assert len(client.get(PUBLIC).json()["incidents"]) == 1


def test_days_are_counted_in_the_right_place(client, page, db):
    now = datetime.now(UTC)
    for days in (0, 89, 91):
        at = now - timedelta(days=days)
        db.add(Check(monitor_id=page["id"], checked_at=at, ok=True, slow=False))
    db.execute(text("INSERT INTO heartbeats VALUES ('worker', now())"))
    db.commit()
    body = client.get(PUBLIC).json()
    days = body["services"][0]["days"]
    assert [i for i, d in enumerate(days) if d["checks"]] == [0, 89] and body["checking"]


def test_address_rules(client, auth, page, sign_in):
    for slug in ("ab", "-shop", "shop-", "my shop", "متجر", "../admin", "a" * 41):
        body = {"title": "x", "slug": slug}
        assert client.put(PAGE, json=body, headers=auth).status_code == 422, slug
    other = sign_in("other@example.com")
    taken = client.put(PAGE, json={"title": "x", "slug": "my-shop"}, headers=other)
    assert (taken.status_code, taken.json()["detail"]) == (409, "status_address_taken")
    assert client.get("/api/v1/users/me", headers=other).json()["status_slug"] is None
    assert client.get(PUBLIC).json()["title"] == "My shop"
    assert client.put(PAGE, json={"title": "x", "slug": "abc"}).status_code == 401


def test_visitors_are_limited(client, page):
    codes = [client.get(PUBLIC).status_code for _ in range(121)]
    assert codes[:120] == [200] * 120 and codes[-1] == 429
