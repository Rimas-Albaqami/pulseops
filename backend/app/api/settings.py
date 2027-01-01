"""What one user switches on for the whole account: chat alerts and the public status page."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.rate_limit import RateLimiter
from app.db.session import get_db
from app.models import User
from app.schemas import ChatIn, StatusPageIn, UserOut
from app.services import chat

router = APIRouter(prefix="/users/me", tags=["settings"])
chat_limiter = RateLimiter()


@router.put("/chat", response_model=UserOut)
def connect_chat(
    body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Saves a webhook only after a first message really arrived."""
    chat_limiter.check(str(user.id), 10)
    if chat.service_name(body.url) is None:
        raise HTTPException(422, "chat_address_invalid")
    try:
        chat.send(body.url, "PulseOps is connected. Alerts will arrive here.")
    except chat.ChatError as exc:
        raise HTTPException(422, "chat_failed") from exc
    user.chat_webhook = body.url
    db.commit()
    return user


@router.delete("/chat", response_model=UserOut)
def disconnect_chat(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.chat_webhook = None
    db.commit()
    return user


@router.put("/status-page", response_model=UserOut)
def save_status_page(
    body: StatusPageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    user.status_slug, user.status_title = body.slug, body.title
    try:
        db.commit()
    except IntegrityError as exc:  # the database decides, so two users cannot both win
        db.rollback()
        raise HTTPException(409, "status_address_taken") from exc
    return user


@router.delete("/status-page", response_model=UserOut)
def remove_status_page(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.status_slug = user.status_title = None
    db.commit()
    return user
