"""Uptime and response times. PostgreSQL does the calculations, next to the data."""

import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import Check, Incident

WINDOWS = {  # window -> (length, step of the chart)
    "24h": (timedelta(hours=24), timedelta(minutes=15)),
    "7d": (timedelta(days=7), timedelta(hours=2)),
    "30d": (timedelta(days=30), timedelta(hours=8)),
    "90d": (timedelta(days=90), timedelta(days=1)),
}
PUBLIC_DAYS = 90
STRIP = (timedelta(hours=24), timedelta(minutes=30))
_EPOCH = datetime(2000, 1, 1, tzinfo=UTC)


def _numbers():
    def percentile(p: float):
        # Failed requests are left out: an instant "connection refused" is not fast service.
        return func.percentile_cont(p).within_group(Check.response_ms).filter(Check.ok)

    return (
        func.count().label("checks"),
        func.sum(case((Check.ok, 0), else_=1)).label("failed"),
        func.sum(case((Check.slow, 1), else_=0)).label("slow"),
        percentile(0.5).label("median"),
        percentile(0.95).label("p95"),
    )


def _rounded(value) -> int | None:
    return None if value is None else round(value)


def _uptime(checks: int, failed: int | None) -> float | None:
    return None if not checks else 1 - (failed or 0) / checks


def _floor(at: datetime, step: timedelta) -> datetime:
    return at - (at - _EPOCH) % step


def series(
    db: Session, monitor_ids: list[uuid.UUID], length: timedelta, step: timedelta, now: datetime
) -> dict[uuid.UUID, list[dict]]:
    """Equal steps for each monitor. Steps without checks are included as gaps."""
    first = _floor(now - length, step) + step
    bucket = func.date_bin(step, Check.checked_at, _EPOCH).label("bucket")
    rows = db.execute(
        select(Check.monitor_id, bucket, *_numbers())
        .where(Check.monitor_id.in_(monitor_ids), Check.checked_at >= first)
        .group_by(Check.monitor_id, bucket)
    )
    found = {(row.monitor_id, row.bucket.astimezone(UTC)): row for row in rows}
    times = [first + step * i for i in range(round(length / step))]
    result = {}
    for monitor_id in monitor_ids:
        result[monitor_id] = [
            {
                "at": at,
                "checks": row.checks if row else 0,
                "failed": row.failed if row else 0,
                "slow": row.slow if row else 0,
                "median_ms": _rounded(row.median) if row else None,
                "p95_ms": _rounded(row.p95) if row else None,
            }
            for at in times
            for row in [found.get((monitor_id, at))]
        ]
    return result


def last_day(db: Session, monitor_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    rows = db.execute(
        select(Check.monitor_id, *_numbers())
        .where(
            Check.monitor_id.in_(monitor_ids),
            Check.checked_at >= datetime.now(UTC) - timedelta(hours=24),
        )
        .group_by(Check.monitor_id)
    )
    return {
        row.monitor_id: {
            "uptime_24h": _uptime(row.checks, row.failed),
            "median_ms_24h": _rounded(row.median),
        }
        for row in rows
    }


def stats(db: Session, monitor_id: uuid.UUID, window: str) -> dict:
    length, step = WINDOWS[window]
    now = datetime.now(UTC)
    start = now - length
    total = db.execute(
        select(*_numbers()).where(Check.monitor_id == monitor_id, Check.checked_at >= start)
    ).one()
    incidents = db.scalars(
        select(Incident).where(
            Incident.monitor_id == monitor_id,
            func.coalesce(Incident.resolved_at, now) > start,
        )
    ).all()
    down = [i for i in incidents if i.kind == "down"]
    # Only the part of an outage that lies inside the window counts.
    downtime = sum(
        ((i.resolved_at or now) - max(i.started_at, start)).total_seconds() for i in down
    )
    repairs = [(i.resolved_at - i.started_at).total_seconds() for i in down if i.resolved_at]
    return {
        "checks": total.checks,
        "failed": total.failed or 0,
        "uptime": _uptime(total.checks, total.failed),
        "median_ms": _rounded(total.median),
        "p95_ms": _rounded(total.p95),
        "incidents": len(incidents),
        "downtime_seconds": round(downtime),
        "mean_recovery_seconds": round(sum(repairs) / len(repairs)) if repairs else None,
        "series": series(db, [monitor_id], length, step, now)[monitor_id],
    }


# Anyone can open a status page, so its heavy query runs at most once a minute per monitor.
# Only history is kept here. Which monitors are public is asked again for every visit.
_daily: dict[uuid.UUID, tuple[float, dict]] = {}


def daily(db: Session, monitor_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """Checks per day (UTC) and uptime over the last 90 days."""
    clock = time.monotonic()
    for key in [k for k, (expires, _) in list(_daily.items()) if expires < clock]:
        _daily.pop(key, None)
    result = {i: _daily[i][1] for i in monitor_ids if i in _daily}
    missing = [i for i in monitor_ids if i not in result]
    if not missing:
        return result
    step = timedelta(days=1)
    first = _floor(datetime.now(UTC), step) - step * (PUBLIC_DAYS - 1)
    day = func.date_bin(step, Check.checked_at, _EPOCH).label("day")
    rows = db.execute(
        select(
            Check.monitor_id,
            day,
            func.count().label("checks"),
            func.sum(case((Check.ok, 0), else_=1)).label("failed"),
        )
        .where(Check.monitor_id.in_(missing), Check.checked_at >= first)
        .group_by(Check.monitor_id, day)
    )
    found = {(r.monitor_id, r.day.astimezone(UTC)): (r.checks, r.failed) for r in rows}
    for monitor_id in missing:
        days = []
        for i in range(PUBLIC_DAYS):
            checks, failed = found.get((monitor_id, first + step * i), (0, 0))
            days.append({"at": first + step * i, "checks": checks, "failed": failed})
        uptime = _uptime(sum(d["checks"] for d in days), sum(d["failed"] for d in days))
        result[monitor_id] = {"uptime": uptime, "days": days}
        _daily[monitor_id] = (clock + 60, result[monitor_id])
    return result
