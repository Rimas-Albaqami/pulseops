"""The public status page. The only data that is served without signing in."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import worker_running
from app.api.monitors import state_of
from app.core.rate_limit import RateLimiter
from app.db.session import get_db
from app.models import Incident, Monitor, User
from app.schemas import PublicStatus
from app.services import analytics

router = APIRouter(prefix="/status", tags=["public status page"])
visitor_limiter = RateLimiter()


@router.get("/{slug}", response_model=PublicStatus)
def public_status(slug: str, request: Request, db: Session = Depends(get_db)):
    visitor_limiter.check(request.client.host if request.client else "unknown", 120)
    owner = db.scalar(select(User).where(User.status_slug == slug.lower()))
    if owner is None:
        raise HTTPException(404, "Status page not found")
    shown = (Monitor.owner_id == owner.id) & Monitor.on_status_page
    monitors = db.execute(
        select(Monitor, Incident)
        .outerjoin(Incident, (Incident.monitor_id == Monitor.id) & Incident.resolved_at.is_(None))
        .where(shown)
        .order_by(Monitor.created_at)
    ).all()
    recent = db.execute(
        select(Incident, Monitor.name)
        .join(Monitor, Monitor.id == Incident.monitor_id)
        .where(
            shown,
            or_(
                Incident.resolved_at.is_(None),
                Incident.started_at > datetime.now(UTC) - timedelta(days=14),
            ),
        )
        .order_by(Incident.resolved_at.is_(None).desc(), Incident.started_at.desc())
        .limit(50)
    )
    history = analytics.daily(db, [monitor.id for monitor, _ in monitors])
    return {
        "title": owner.status_title,
        "checking": worker_running(db),
        "services": [
            {"name": m.name, "state": state_of(m, incident), **history[m.id]}
            for m, incident in monitors
        ],
        "incidents": [
            {
                "service": name,
                "kind": i.kind,
                "being_handled": bool(i.acknowledged_at),
                "started_at": i.started_at,
                "resolved_at": i.resolved_at,
            }
            for i, name in recent
        ],
    }
