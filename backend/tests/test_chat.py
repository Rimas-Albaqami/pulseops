import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.models import Email, IncidentEvent, Monitor, User
from app.services import chat, mailer
from tests.test_incidents import feed, monitor  # noqa: F401

CHAT = "/api/v1/users/me/chat"


@pytest.mark.parametrize(
    ("url", "name"),
    [
        ("https://hooks.slack.com/services/T0/B0/x", "Slack"),
        ("https://discord.com/api/webhooks/1/x", "Discord"),
        ("http://hooks.slack.com/services/T0/B0/x", None),  # the secret would be readable
        ("https://hooks.slack.com:8443/services/x", None),
        ("https://discord.com/login", None),
        ("https://hooks.slack.com.evil.example/services/x", None),
        ("https://hooks.slack.com@evil.example/services/x", None),
        ("http://100.100.100.200/services/x", None),
        ("https://hooks.slack.com:x/services/x", None),
        ("not an address", None),
    ],
)
def test_only_slack_and_discord_are_called(url, name):
    assert chat.service_name(url) == name


def test_test_chat_is_refused_in_production(monkeypatch, service):
    monkeypatch.setattr(get_settings(), "allowed_private_hosts", [])
    with pytest.raises(chat.ChatError):
        chat.send(service.url, "x")
    assert service.received == []


def test_connect_checks_the_webhook_and_hides_it(client, sign_in, service, db):
    headers = sign_in()
    wrong = client.put(CHAT, json={"url": "https://evil.example/x"}, headers=headers)
    assert wrong.json()["detail"] == "chat_address_invalid"
    service.status = 404
    failed = client.put(CHAT, json={"url": service.url}, headers=headers)
    assert failed.json()["detail"] == "chat_failed"
    assert db.scalar(select(User.chat_webhook)) is None
    service.status = 200
    done = client.put(CHAT, json={"url": service.url}, headers=headers)
    assert done.json()["chat"] == "Test chat" and service.url not in done.text
    assert service.url not in client.get("/api/v1/users/me", headers=headers).text
    assert client.delete(CHAT, headers=headers).json()["chat"] is None
    assert client.put(CHAT, json={"url": service.url}).status_code == 401


@pytest.fixture
def connected(db, service):
    def _connect():
        db.execute(update(User).values(chat_webhook=service.url))
        db.commit()

    return _connect


def test_alert_reaches_the_chat_without_a_mail_server(db, monitor, service, connected):  # noqa: F811
    connected()
    monitor.name = "<!channel> Shop"
    feed(db, monitor, "xxoo")
    while mailer.send_next(db):
        pass
    down, recovered = [m["text"] for m in service.received]
    assert down.startswith("&lt;!channel&gt; Shop is down.")
    assert "has recovered" in recovered
    events = db.scalars(select(IncidentEvent.text).where(IncidentEvent.kind == "chat")).all()
    assert events[0] == "Sent to Test chat: <!channel> Shop is down"
    waiting = db.scalars(select(Email.channel).where(Email.sent_at.is_(None))).all()
    assert waiting == ["email", "email"]  # there is no mail server in this test


def test_chat_can_be_switched_off_per_service(db, monitor, connected):  # noqa: F811
    connected()
    monitor.chat_alerts = False
    feed(db, monitor, "xx")
    assert db.scalars(select(Email.channel)).all() == ["email"]


def test_busy_chat_is_tried_again_and_a_removed_one_is_not(
    db,
    monitor,  # noqa: F811
    service,
    connected,
):
    connected()
    monitor.email_alerts = False
    service.status = 503
    feed(db, monitor, "xx")
    assert mailer.send_next(db)
    item = db.scalar(select(Email))
    assert item.sent_at is None and item.next_attempt_at is not None
    service.status = 404
    db.execute(update(Email).values(next_attempt_at=monitor.created_at))
    db.commit()
    assert mailer.send_next(db)
    db.expire_all()
    assert item.sent_at is None and item.next_attempt_at is None
    text = db.scalar(select(IncidentEvent.text).where(IncidentEvent.kind == "chat"))
    assert text == "Chat message could not be sent"


def test_discord_message_cannot_mention_everyone(monkeypatch):
    sent = {}

    class Client:
        def __init__(self, **_): ...
        def __enter__(self):
            return self

        def __exit__(self, *_): ...
        def post(self, url, json):
            sent.update(json)
            return type("Response", (), {"status_code": 204})

    monkeypatch.setattr(chat.httpx, "Client", Client)
    chat.send("https://discord.com/api/webhooks/1/x", "@everyone " + "a" * 5000)
    assert sent["allowed_mentions"] == {"parse": []} and len(sent["content"]) <= 2000


def test_new_monitors_use_chat_by_default(db, monitor):  # noqa: F811
    assert db.scalar(select(Monitor.chat_alerts)) is True
