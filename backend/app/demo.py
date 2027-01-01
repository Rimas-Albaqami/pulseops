"""Adds three example services with SIMULATED history to one account. Development only.

    docker compose exec api python -m app.demo you@example.com

The services are the ones in demo/target.py, so new checks are real. Only the past is made up,
and the names say so.
"""

import math
import random
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import insert, select

from app.db.session import SessionLocal
from app.models import Check, Incident, IncidentEvent, Monitor, User

STEP = timedelta(minutes=5)
DAYS = 90
# name, path, typical milliseconds, outages as (hours ago, minutes, kind)
SERVICES = [
    ("Shop", "shop", 90, [(7.5, 50, "down"), (400, 25, "down"), (1300, 95, "down")]),
    ("Payments", "payments", 180, [(30, 130, "slow"), (720, 15, "down")]),
    ("Search", "search", 60, []),
]


def main(email: str, host: str = "demo") -> None:
    rng = random.Random(7)
    now = datetime.now(UTC)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email.lower()))
        if user is None:
            sys.exit(f"No account with the email {email}. Create it in the app first.")
        for name, path, typical, outages in SERVICES:
            monitor = Monitor(
                owner_id=user.id,
                name=f"{name} (simulated history)",
                url=f"http://{host}:9000/{path}",
                keyword="database: ok",
                interval_seconds=30,
                slow_ms=1000,
                on_status_page=True,
            )
            db.add(monitor)
            db.flush()
            spans = [
                (now - timedelta(hours=ago), timedelta(minutes=length), kind)
                for ago, length, kind in outages
            ]
            rows = []
            at = now - timedelta(days=DAYS)
            while at < now - STEP:
                kind = next((k for start, length, k in spans if start <= at < start + length), None)
                daily = 1 + 0.35 * math.sin((at.hour + at.minute / 60 - 9) / 24 * 2 * math.pi)
                answer = round(typical * daily * rng.lognormvariate(0, 0.18))
                rows.append(
                    {
                        "monitor_id": monitor.id,
                        "checked_at": at,
                        "ok": kind != "down",
                        "slow": kind == "slow",
                        "status_code": 503 if kind == "down" else 200,
                        "response_ms": answer + 1400 if kind == "slow" else answer,
                        "error": "status" if kind == "down" else None,
                    }
                )
                at += STEP
            db.execute(insert(Check), rows)
            for start, length, kind in spans:
                cause = (
                    "Status 503 instead of 200"
                    if kind == "down"
                    else "Answered in 1,580 ms, above the limit of 1,000 ms"
                )
                incident = Incident(
                    monitor_id=monitor.id,
                    kind=kind,
                    cause=cause,
                    started_at=start,
                    detected_at=start + STEP,
                    acknowledged_at=start + 2 * STEP,
                    resolved_at=start + length,
                )
                db.add(incident)
                db.flush()
                for moment, event, text in (
                    (start + STEP, "opened", cause),
                    (start + 2 * STEP, "acknowledged", ""),
                    (start + length, "resolved", "The service is healthy again"),
                ):
                    db.add(IncidentEvent(incident_id=incident.id, at=moment, kind=event, text=text))
        db.commit()
    print("Added three example services with simulated history.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(*sys.argv[1:3])
