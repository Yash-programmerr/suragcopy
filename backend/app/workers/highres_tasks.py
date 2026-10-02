"""Run the isolated RGB building-change model without changing V1's Python environment."""

from datetime import datetime, timezone
import json
import subprocess
from uuid import uuid4

from app.api.v1.highres import _digest
from app.core.database import get_sync_session_factory
from app.core.storage import storage_root
from app.models import HighResPair, Job
from app.workers.celery_app import celery_app


@celery_app.task(name="surag.highres_detect")
def highres_detect(job_id: str):
    factory = get_sync_session_factory()
    with factory() as session:
        job = session.get(Job, job_id)
        if not job or job.state != "queued":
            return
        pair = session.get(HighResPair, job.target_id)
        job.state, job.stage, job.updated_at = "running", "validating", datetime.now(timezone.utc)
        pair.status = "running"
        session.commit()
        pair_id = pair.id

    try:
        root = storage_root()
        repo = root.parent.parent
        with factory() as session:
            pair = session.get(HighResPair, pair_id)
            before = (root / pair.before_path).resolve()
            after = (root / pair.after_path).resolve()
            folder = (root / "highres" / pair.investigation_id / pair.name).resolve()
            if not before.is_relative_to(folder) or not after.is_relative_to(folder):
                raise ValueError("Pair files are outside the V1 directory")
            if _digest(before) != pair.before_sha256 or _digest(after) != pair.after_sha256:
                raise ValueError("Images changed after registration; use a new pair name")
            job = session.get(Job, job_id)
            job.stage, job.progress = "model_inference", 0.2
            session.commit()
        python = repo / ".runtime-v1" / "mbctd-venv" / "Scripts" / "python.exe"
        script = repo / "backend" / "scripts" / "highres_infer.py"
        checkpoint = root / "models" / "mbctd" / "model.pth"
        source = repo / ".runtime-v1" / "mbctd-src"
        if not all(path.is_file() for path in (python, script, checkpoint)) or not source.is_dir():
            raise RuntimeError("MBCTD model setup is incomplete; see README.native-v1.md")
        if _digest(checkpoint) != "b6e53c6c7aced3cf25a4109e4788c48933a160591ea116eb286e992f1e0c8fbb":
            raise RuntimeError("MBCTD checkpoint checksum mismatch")
        try:
            completed = subprocess.run(
                [str(python), str(script), str(before), str(after), str(folder / "overlay.png"), str(checkpoint), str(source)],
                capture_output=True, text=True, timeout=1200, check=True,
            )
        except subprocess.CalledProcessError as exc:
            reason = (exc.stderr or "").strip().splitlines()
            raise RuntimeError(reason[-1] if reason else "Model inference failed") from exc
        payload = json.loads(completed.stdout)
        results = [{"id": str(uuid4()), "bbox": box, "review_status": "unreviewed", "reviewer_id": None}
                   for box in payload["boxes"]]
        with factory() as session:
            pair = session.get(HighResPair, pair_id)
            job = session.get(Job, job_id)
            pair.results, pair.status, pair.model_version = results, "completed", payload["model_version"]
            job.state, job.stage, job.progress, job.updated_at = "completed", "completed", 1.0, datetime.now(timezone.utc)
            session.commit()
    except Exception as exc:
        with factory() as session:
            pair = session.get(HighResPair, pair_id)
            job = session.get(Job, job_id)
            pair.status, pair.error = "failed", str(exc)[-1000:]
            job.state, job.stage, job.error, job.updated_at = "failed", "failed", str(exc)[-1000:], datetime.now(timezone.utc)
            session.commit()
