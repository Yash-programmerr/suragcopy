"""Run checkpoint-gated GeoTIFF inference in the separate native Windows ML venv."""

from datetime import datetime, timezone
from pathlib import Path
import subprocess
import tempfile
import time

from app.core.database import get_sync_session_factory
from app.core.storage import storage_root
from app.models import Job
from app.workers.celery_app import celery_app


def _stage(factory, job_id: str, stage: str, progress: float) -> None:
    with factory() as session:
        job = session.get(Job, job_id)
        job.state, job.stage, job.progress, job.updated_at = "running", stage, progress, datetime.now(timezone.utc)
        session.commit()


def _run_command(factory, job_id: str, python: Path, backend: Path, command: str, timeout_seconds: int) -> None:
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as log:
        process = subprocess.Popen([str(python), "-m", "app.services.paired_change.cli", command],
                                   cwd=backend, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        started = time.monotonic()
        while process.poll() is None:
            if time.monotonic() - started > timeout_seconds:
                process.kill()
                process.wait()
                raise TimeoutError(f"Paired-change {command} exceeded {timeout_seconds} seconds")
            time.sleep(10)
            _stage(factory, job_id, command, .2 if command == "infer" else .85)
        if process.returncode:
            log.seek(0)
            tail = log.read()[-1500:]
            raise RuntimeError(f"Paired-change {command} failed: {tail}")


@celery_app.task(name="surag.paired_change_infer")
def paired_change_infer(job_id: str) -> None:
    factory = get_sync_session_factory()
    with factory() as session:
        job = session.get(Job, job_id)
        if not job or job.state != "queued" or job.kind != "paired_change_infer":
            return
        job.state, job.stage, job.updated_at = "running", "checking_checkpoint", datetime.now(timezone.utc)
        session.commit()
    try:
        root = storage_root() / "paired-change"
        repo = storage_root().parent.parent
        backend = repo / "backend"
        python = backend / ".venv-ml" / "Scripts" / "python.exe"
        if not python.is_file() or not (root / "manifest.csv").is_file() or not (root / "checkpoints" / "best.pt").is_file():
            raise RuntimeError("Separate ML environment, manifest, or validated checkpoint is missing")
        if (root / "inference" / "inference.json").exists() or (root / "outputs" / "candidates.geojson").exists():
            raise RuntimeError("Existing inference output must be preserved; use a new output directory")
        _run_command(factory, job_id, python, backend, "infer", 14400)
        _run_command(factory, job_id, python, backend, "postprocess", 3600)
        with factory() as session:
            job = session.get(Job, job_id)
            job.state, job.stage, job.progress, job.updated_at = "completed", "completed", 1.0, datetime.now(timezone.utc)
            session.commit()
    except Exception as exc:
        with factory() as session:
            job = session.get(Job, job_id)
            job.state, job.stage, job.error, job.updated_at = "failed", "failed", str(exc)[-2000:], datetime.now(timezone.utc)
            session.commit()
