"""Process durable clone requests without blocking reviews or API calls."""

import asyncio
import logging
import signal
import sys
from pathlib import Path
from time import monotonic

from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError

from app.db.models import GitCheckout
from app.db.session import Session
from app.services.github import DesktopError
from app.services.local_git import clone

log = logging.getLogger(__name__)
WORKER_LOCK = -328_667_125


def progress(repo_id: int, status: str, message: str, percent: int | None = None):
    with Session.begin() as db:
        db.execute(
            update(GitCheckout)
            .where(GitCheckout.id == repo_id)
            .values(
                status=status,
                message=message,
                percent=percent,
            )
        )


async def process_one() -> bool:
    # A separate connection keeps the PostgreSQL lock through the download.
    # A stopped worker releases the lock. Its successor picks up the unfinished row.
    with Session.begin() as lock:
        if not lock.scalar(select(func.pg_try_advisory_xact_lock(WORKER_LOCK))):
            return False
        job = lock.scalar(
            select(GitCheckout)
            .where(GitCheckout.status.in_(["queued", "cloning"]))
            .order_by(GitCheckout.created_at, GitCheckout.id)
            .limit(1)
        )
        if job is None:
            return False
        repo_id = job.id
        last_time, last_message = 0.0, ""

        def report(message: str, percent: int | None):
            nonlocal last_time, last_message
            now = monotonic()
            if message != last_message or now - last_time > 0.5:
                progress(repo_id, "cloning", message, percent)
                last_time, last_message = now, message

        try:
            report("正在连接 GitHub", None)
            await clone(job.full_name, Path(job.directory), report)
            progress(repo_id, "ready", "已克隆到本机", 100)
        except DesktopError as exc:
            progress(repo_id, "failed", str(exc))
        except OSError:
            progress(repo_id, "failed", "无法写入本地目录，请检查磁盘空间和目录权限。")
        return True


async def serve():
    task = asyncio.current_task()
    loop = asyncio.get_running_loop()
    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, task.cancel)
    while True:
        try:
            if not await process_one():
                await asyncio.sleep(1)
        except OperationalError:
            log.exception("Checkout database unavailable")
            await asyncio.sleep(3)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        asyncio.run(serve())
    except asyncio.CancelledError:
        pass
