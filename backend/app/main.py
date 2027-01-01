import logging
import time
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api import auth, incidents, monitors
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_db
from app.models import Heartbeat

configure_logging()
logger = logging.getLogger("pulseops")
MAX_BODY = 64 * 1024

app = FastAPI(
    title="PulseOps API",
    version="1.0.0",
    description="API monitoring and incident management. Sign in with /auth/login, then press "
    "Authorize and paste the access token.",
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    request_id = uuid.uuid4().hex
    start = time.perf_counter()
    length = request.headers.get("content-length", "0")
    try:
        if not length.isdigit() or int(length) > MAX_BODY:
            response = JSONResponse({"detail": "Request too large"}, status_code=413)
        else:
            response = await call_next(request)
    except Exception:
        logger.exception("unhandled_error", extra={"request_id": request_id})
        response = JSONResponse({"detail": "Internal server error"}, status_code=500)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    logger.info(
        "request",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": round((time.perf_counter() - start) * 1000, 1),
        },
    )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    # The default handler echoes the input back, which would include passwords.
    errors = [
        {"field": str(e["loc"][-1]), "message": e["msg"].removeprefix("Value error, ")}
        for e in exc.errors()
    ]
    return JSONResponse({"detail": "Invalid input", "errors": errors}, status_code=422)


@app.get("/api/v1/health", tags=["system"])
def health(db: Session = Depends(get_db)):
    """Answers only if the database works, and says whether checks are running."""
    beat = db.get(Heartbeat, "worker")
    fresh = beat is not None and datetime.now(UTC) - beat.at < timedelta(seconds=45)
    settings = get_settings()
    return {
        "status": "ok",
        "worker": "ok" if fresh else "stopped",
        "email": bool(settings.smtp_host),
        "registration_open": settings.registration_open,
        "min_interval_seconds": settings.min_interval_seconds,
    }


for module in (auth, monitors, incidents):
    app.include_router(module.router, prefix="/api/v1")
