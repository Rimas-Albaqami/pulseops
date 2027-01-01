"""Tests run against a real PostgreSQL database, built by the real migrations."""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

# Must be set before the app is imported. TEST_DATABASE_URL is wiped by the tests.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://pulseops:pulseops@localhost:5432/pulseops_test"
)
# Settings on the developer's machine or in CI must not change what the tests check.
os.environ |= {
    "JWT_SECRET": "test-only-secret-that-is-long-enough-123456",
    "COOKIE_SECURE": "false",
    "LOGIN_ATTEMPTS_PER_MINUTE": "10",
    "REGISTRATION_OPEN": "true",
    "MIN_INTERVAL_SECONDS": "30",
    "MAX_MONITORS_PER_USER": "20",
    "ALLOWED_PRIVATE_HOSTS": '["localhost"]',
    "SMTP_HOST": "",
}

from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text, update  # noqa: E402

from alembic import command  # noqa: E402
from app.api.monitors import test_limiter as check_limiter  # noqa: E402
from app.api.settings import chat_limiter  # noqa: E402
from app.api.status import visitor_limiter  # noqa: E402
from app.core.rate_limit import auth_limiter  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.services import analytics  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    if not engine.url.database.endswith("_test"):
        raise RuntimeError("Refusing to wipe a database whose name does not end in _test")
    config = Config("alembic.ini")
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    command.check(config)  # fails if models and migrations have drifted apart


@pytest.fixture(autouse=True)
def clean_state():
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE users, heartbeats CASCADE"))
    for limiter in (auth_limiter, check_limiter, chat_limiter, visitor_limiter):
        limiter.reset()
    analytics._daily.clear()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def sign_in(client, db):
    """Creates a user with a confirmed address and returns the request headers."""

    def _sign_in(email="owner@example.com"):
        body = {"email": email, "full_name": "Owner", "password": "Str0ngPassw0rd"}
        token = client.post("/api/v1/auth/register", json=body).json()["access_token"]
        db.execute(text("DELETE FROM emails"))
        db.execute(update(User).values(email_verified_at=text("now()")))
        db.commit()
        return {"Authorization": f"Bearer {token}"}

    return _sign_in


class Service:
    """A real web server whose behaviour a test can change."""

    status, delay, body, location = 200, 0.0, b"all good", None
    requests = 0
    received = None


@pytest.fixture
def service():
    state = Service()
    state.received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state.requests += 1
            time.sleep(state.delay)
            self.send_response(state.status)
            if state.location:
                self.send_header("Location", state.location)
            self.send_header("Content-Length", str(len(state.body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(state.body)

        do_HEAD = do_GET

        def do_POST(self):
            size = int(self.headers["Content-Length"])
            state.received.append(json.loads(self.rfile.read(size)))
            self.do_GET()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state.url = f"http://localhost:{server.server_port}/health"
    yield state
    server.shutdown()
