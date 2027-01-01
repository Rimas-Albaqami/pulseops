"""The background process that runs the checks:  python -m app.worker

It is separate from the API, so a busy dashboard cannot delay checks and a crash in one does
not stop the other. Several workers can run at once: FOR UPDATE SKIP LOCKED makes each due
monitor go to exactly one of them, with PostgreSQL as the queue.
"""

import asyncio
import logging
import signal
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.models import Check, Heartbeat, Monitor
from app.services import mailer
from app.services.checker import Result, check
from app.services.incidents import record

logger = logging.getLogger("pulseops")
CLEAN_EVERY = timedelta(hours=1)


def claim(limit: int) -> list[Monitor]:
    """Takes due monitors and books their next check at once, so nobody else takes them."""
    with SessionLocal() as db:
        now = datetime.now(UTC)
        due = db.scalars(
            select(Monitor)
            .where(Monitor.enabled, Monitor.next_check_at <= now)
            .order_by(Monitor.next_check_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        for monitor in due:
            monitor.next_check_at = now + timedelta(seconds=monitor.interval_seconds)
        db.commit()
        return list(due)


def save(claimed: Monitor, result: Result) -> None:
    with SessionLocal() as db:
        monitor = db.get(Monitor, claimed.id, with_for_update=True)
        # It may have been deleted, paused or pointed elsewhere while the check ran.
        if monitor is None or not monitor.enabled or monitor.url != claimed.url:
            return
        record(db, monitor, result)
        db.commit()


def beat() -> None:
    with SessionLocal() as db:
        row = insert(Heartbeat).values(name="worker", at=func.now())
        db.execute(row.on_conflict_do_update(index_elements=["name"], set_={"at": func.now()}))
        db.commit()


def clean() -> None:
    with SessionLocal() as db:
        limit = datetime.now(UTC) - timedelta(days=get_settings().retention_days)
        db.execute(delete(Check).where(Check.checked_at < limit))
        db.commit()


def send_emails() -> None:
    with SessionLocal() as db:
        for _ in range(20):
            if not mailer.send_next(db):
                return


async def run_one(monitor: Monitor) -> None:
    try:
        result = await check(monitor)
        await asyncio.to_thread(save, monitor, result)
    except Exception:  # one broken monitor must not stop the others
        logger.exception("check_failed")


async def repeat(action, seconds: float, stop: asyncio.Event) -> None:
    """Runs a blocking action in a thread, again and again, and survives its errors."""
    while not stop.is_set():
        try:
            await asyncio.to_thread(action)
        except Exception:
            logger.exception("worker_task_failed")
        try:
            await asyncio.wait_for(stop.wait(), seconds)
        except TimeoutError:
            pass


async def main(stop: asyncio.Event | None = None) -> None:
    stop = stop or asyncio.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(name, stop.set)
    logger.info("worker_started")
    helpers = [
        asyncio.create_task(repeat(beat, 10, stop)),
        asyncio.create_task(repeat(send_emails, 2, stop)),
        asyncio.create_task(repeat(clean, CLEAN_EVERY.total_seconds(), stop)),
    ]
    running: set[asyncio.Task] = set()
    while not stop.is_set():
        free = get_settings().worker_concurrency - len(running)
        try:
            due = await asyncio.to_thread(claim, free) if free else []
        except Exception:  # for example, the database restarts
            logger.exception("claim_failed")
            due = []
            await asyncio.sleep(3)
        for monitor in due:
            task = asyncio.create_task(run_one(monitor))
            running.add(task)
            task.add_done_callback(running.discard)
        await asyncio.sleep(0.5)
    await asyncio.gather(*running, *helpers)  # finish what has started before leaving
    logger.info("worker_stopped")


if __name__ == "__main__":
    configure_logging()
    asyncio.run(main())
