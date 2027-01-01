import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.rate_limit import RateLimiter
from app.db.session import get_db
from app.models import Check, Incident, Monitor, User
from app.schemas import (
    CheckOut,
    EnabledUpdate,
    MonitorIn,
    MonitorOut,
    MonitorSummary,
    Stats,
    Target,
)
from app.services import analytics, incidents
from app.services.checker import check

router = APIRouter(prefix="/monitors", tags=["monitors"])
test_limiter = RateLimiter()


def owned_monitor(
    monitor_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Monitor:
    monitor = db.scalar(
        select(Monitor).where(Monitor.id == monitor_id, Monitor.owner_id == user.id)
    )
    if monitor is None:  # 404, not 403: do not reveal that someone else's ID exists
        raise HTTPException(404, "Monitor not found")
    return monitor


def state_of(monitor: Monitor, incident: Incident | None) -> str:
    if not monitor.enabled:
        return "paused"
    if incident:
        return incident.kind
    return "up" if monitor.last_checked_at else "pending"


def _out(monitor: Monitor, incident: Incident | None) -> dict:
    fields = {name: getattr(monitor, name) for name in MonitorIn.model_fields}
    return {
        **fields,
        "id": monitor.id,
        "enabled": monitor.enabled,
        "state": state_of(monitor, incident),
        "last_checked_at": monitor.last_checked_at,
        "active_incident_id": incident.id if incident else None,
    }


def _check_interval(body: MonitorIn) -> None:
    if body.interval_seconds < get_settings().min_interval_seconds:
        raise HTTPException(422, "interval_too_short")
    if body.timeout_seconds > body.interval_seconds:
        raise HTTPException(422, "timeout_too_long")


@router.get("", response_model=list[MonitorSummary])
def list_monitors(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Monitor, Incident)
        .outerjoin(Incident, (Incident.monitor_id == Monitor.id) & Incident.resolved_at.is_(None))
        .where(Monitor.owner_id == user.id)
        .order_by(Monitor.created_at)
    ).all()
    ids = [monitor.id for monitor, _ in rows]
    strips = analytics.series(db, ids, *analytics.STRIP, datetime.now(UTC))
    day = analytics.last_day(db, ids)
    empty = {"uptime_24h": None, "median_ms_24h": None}
    return [
        {**_out(monitor, incident), **day.get(monitor.id, empty), "strip": strips[monitor.id]}
        for monitor, incident in rows
    ]


@router.post("", response_model=MonitorOut, status_code=201)
def create_monitor(
    body: MonitorIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    _check_interval(body)
    # Locking the user row stops two simultaneous requests from both passing the limit.
    db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    count = db.scalar(select(func.count()).select_from(Monitor).where(Monitor.owner_id == user.id))
    if count >= get_settings().max_monitors_per_user:
        raise HTTPException(409, "too_many_monitors")
    monitor = Monitor(owner_id=user.id, **body.model_dump())
    db.add(monitor)
    db.commit()
    return _out(monitor, None)


@router.post("/test", response_model=CheckOut)
async def test_target(body: Target, user: User = Depends(get_current_user)):
    """Runs one check without saving anything, to try settings before using them."""
    test_limiter.check(str(user.id), 20)
    return await check(body)


@router.get("/{monitor_id}", response_model=MonitorOut)
def get_monitor(monitor: Monitor = Depends(owned_monitor), db: Session = Depends(get_db)):
    return _out(monitor, incidents.active_incident(db, monitor))


@router.put("/{monitor_id}", response_model=MonitorOut)
def update_monitor(
    body: MonitorIn, monitor: Monitor = Depends(owned_monitor), db: Session = Depends(get_db)
):
    _check_interval(body)
    for name, value in body.model_dump().items():
        setattr(monitor, name, value)
    monitor.next_check_at = datetime.now(UTC)  # show the effect of the change soon
    db.commit()
    return _out(monitor, incidents.active_incident(db, monitor))


@router.patch("/{monitor_id}", response_model=MonitorOut)
def pause_or_resume(
    body: EnabledUpdate, monitor: Monitor = Depends(owned_monitor), db: Session = Depends(get_db)
):
    db.refresh(monitor, with_for_update=True)  # the worker may be saving a check right now
    if body.enabled:
        monitor.enabled, monitor.next_check_at = True, datetime.now(UTC)
    else:
        incidents.pause(db, monitor)
    db.commit()
    return _out(monitor, incidents.active_incident(db, monitor))


@router.delete("/{monitor_id}", status_code=204)
def delete_monitor(monitor: Monitor = Depends(owned_monitor), db: Session = Depends(get_db)):
    db.delete(monitor)
    db.commit()


@router.get("/{monitor_id}/stats", response_model=Stats)
def get_stats(
    window: Literal["24h", "7d", "30d", "90d"] = "24h",
    monitor: Monitor = Depends(owned_monitor),
    db: Session = Depends(get_db),
):
    return analytics.stats(db, monitor.id, window)


@router.get("/{monitor_id}/checks", response_model=list[CheckOut])
def get_checks(monitor: Monitor = Depends(owned_monitor), db: Session = Depends(get_db)):
    """The newest 50 checks."""
    query = select(Check).where(Check.monitor_id == monitor.id)
    return db.scalars(query.order_by(Check.checked_at.desc()).limit(50)).all()
