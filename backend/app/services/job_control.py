"""PostgreSQL advisory leases and heartbeats for long-lived local jobs."""
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from hashlib import sha256
import threading
from sqlalchemy import text, update
from app.core.database import get_sync_session_factory
from app.models import Job


class JobStopped(Exception):
    pass


def check_job(job_id):
    with get_sync_session_factory()() as session:
        job = session.get(Job, job_id)
        if not job or job.state in {"paused", "cancelled"}:
            raise JobStopped()


def progress(job_id, stage, value):
    check_job(job_id)
    with get_sync_session_factory()() as session:
        session.execute(update(Job).where(Job.id == job_id).values(stage=stage, progress=value, updated_at=datetime.now(timezone.utc)))
        session.commit()


@contextmanager
def lease(job_id, resource=None, claim=True, factory=None):
    factory = factory or get_sync_session_factory()
    stop = threading.Event()
    keys = [int.from_bytes(sha256(key.encode()).digest()[:8], "big", signed=True) for key in [job_id, *([resource] if resource else [])]]
    binding = factory.kw["bind"]
    with (binding.connect() if hasattr(binding, "connect") else nullcontext(binding)) as connection:
        acquired = []
        try:
            for key in keys:
                if not connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": key}):
                    yield False
                    return
                acquired.append(key)
            with factory() as session:
                job = session.get(Job, job_id)
                if not job or job.state != "queued":
                    yield False
                    return
                if claim:
                    job.state, job.error, job.updated_at = "running", None, datetime.now(timezone.utc)
                session.commit()
            def heartbeat():
                while not stop.wait(20):
                    try:
                        with factory() as session:
                            session.execute(update(Job).where(Job.id == job_id, Job.state == "running").values(updated_at=datetime.now(timezone.utc)))
                            session.commit()
                    except Exception:
                        # The main operation still has its DB advisory lock; stale dispatch cannot take it.
                        pass
            thread = threading.Thread(target=heartbeat, daemon=True)
            thread.start()
            try:
                yield True
            finally:
                stop.set()
                thread.join(timeout=2)
        finally:
            for key in reversed(acquired):
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
