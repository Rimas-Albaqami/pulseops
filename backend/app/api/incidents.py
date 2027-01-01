import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import Incident, IncidentEvent, Monitor, User
from app.schemas import IncidentDetail, IncidentOut, NoteIn
from app.services.incidents import add_event

router = APIRouter(prefix="/incidents", tags=["incidents"])


def _query(user: User):
    return (
        select(Incident, Monitor.name)
        .join(Monitor, Monitor.id == Incident.monitor_id)
        .where(Monitor.owner_id == user.id)
        .order_by(Incident.started_at.desc())
    )


def _out(incident: Incident, name: str) -> dict:
    fields = {c.key: getattr(incident, c.key) for c in Incident.__table__.columns}
    return {**fields, "monitor_name": name}


def owned_incident(
    incident_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Incident:
    row = db.execute(_query(user).where(Incident.id == incident_id)).first()
    if row is None:
        raise HTTPException(404, "Incident not found")
    return row[0]


def _detail(db: Session, incident: Incident) -> dict:
    events = db.scalars(
        select(IncidentEvent)
        .where(IncidentEvent.incident_id == incident.id)
        .order_by(IncidentEvent.at, IncidentEvent.id)
    ).all()
    return {**_out(incident, db.get(Monitor, incident.monitor_id).name), "events": events}


@router.get("", response_model=list[IncidentOut])
def list_incidents(
    state: Literal["active", "resolved", "all"] = "all",
    monitor_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _query(user)
    if state != "all":
        active = Incident.resolved_at.is_(None)
        query = query.where(active if state == "active" else ~active)
    if monitor_id:
        query = query.where(Incident.monitor_id == monitor_id)
    return [_out(*row) for row in db.execute(query.limit(limit).offset(offset))]


def _safe(text: str) -> str:
    """Spreadsheets run cells that start with these characters as formulas."""
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@router.get("/export")
def export_incidents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """CSV report: what failed, when, and when it recovered."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["service", "kind", "cause", "started_utc", "acknowledged_utc", "recovered_utc", "minutes"]
    )

    def moment(value: datetime | None) -> str:
        return f"{value.astimezone(UTC):%Y-%m-%d %H:%M:%S}" if value else ""

    for incident, name in db.execute(_query(user).limit(10_000)):
        end = incident.resolved_at
        minutes = round((end - incident.started_at).total_seconds() / 60, 1) if end else ""
        writer.writerow(
            [
                _safe(name),
                incident.kind,
                _safe(incident.cause),
                moment(incident.started_at),
                moment(incident.acknowledged_at),
                moment(end),
                minutes,
            ]
        )
    return Response(
        out.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="pulseops-incidents.csv"'},
    )


@router.get("/{incident_id}", response_model=IncidentDetail)
def get_incident(incident: Incident = Depends(owned_incident), db: Session = Depends(get_db)):
    return _detail(db, incident)


@router.post("/{incident_id}/acknowledge", response_model=IncidentDetail)
def acknowledge(incident: Incident = Depends(owned_incident), db: Session = Depends(get_db)):
    """ "I have seen this and I am on it." Only recovery resolves an incident."""
    db.refresh(incident, with_for_update=True)
    if incident.resolved_at:
        raise HTTPException(409, "already_resolved")
    if incident.acknowledged_at is None:
        incident.acknowledged_at = datetime.now(UTC)
        add_event(db, incident, "acknowledged")
        db.commit()
    return _detail(db, incident)


@router.post("/{incident_id}/notes", response_model=IncidentDetail, status_code=201)
def add_note(
    body: NoteIn, incident: Incident = Depends(owned_incident), db: Session = Depends(get_db)
):
    add_event(db, incident, "note", body.text)
    db.commit()
    return _detail(db, incident)
