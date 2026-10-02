"""Background image indexing and text-image search."""

from datetime import datetime, timezone

from celery.utils.log import get_task_logger
from fastapi.encoders import jsonable_encoder

from app.core.database import get_sync_session_factory
from app.models import AreaOfInterest, Investigation, Job, SearchRun
from app.services.embedding_index import index_scene
from app.services.retrieval import search_tiles
from app.services.semantic import get_encoder
from app.workers.celery_app import celery_app

logger = get_task_logger(__name__)


@celery_app.task(name="surag.embed")
def embed(job_id: str):
    factory = get_sync_session_factory()
    with factory() as session:
        job = session.get(Job, job_id)
        if not job or job.state != "queued":
            return
        job.state, job.stage = "running", "loading_model"
        job.updated_at = datetime.now(timezone.utc)
        session.commit()
        scene_id = job.target_id
    try:
        encoder = get_encoder()
        with factory() as session:
            job = session.get(Job, job_id)
            job.stage, job.progress = "embedding", 0.2
            session.commit()
            count = index_scene(session, scene_id, encoder)
            job = session.get(Job, job_id)
            job.state, job.stage, job.progress = "completed", "completed", 1.0
            job.updated_at = datetime.now(timezone.utc)
            session.commit()
            logger.info("Indexed %s new tiles for scene %s", count, scene_id)
    except Exception as exc:
        logger.exception("Embedding failed for job %s", job_id)
        with factory() as session:
            job = session.get(Job, job_id)
            job.state, job.stage, job.error = "failed", "failed", str(exc)[:2000]
            job.updated_at = datetime.now(timezone.utc)
            session.commit()


@celery_app.task(name="surag.search")
def search(job_id: str):
    factory = get_sync_session_factory()
    with factory() as session:
        job = session.get(Job, job_id)
        if not job or job.state != "queued":
            return
        run = session.get(SearchRun, job.target_id)
        job.state, job.stage = "running", "encoding_text"
        run.status = "running"
        job.updated_at = datetime.now(timezone.utc)
        session.commit()
        run_id = run.id
    try:
        encoder = get_encoder()
        with factory() as session:
            run = session.get(SearchRun, run_id)
            investigation = session.get(Investigation, run.investigation_id)
            aoi = session.get(AreaOfInterest, investigation.aoi_id)
            vector = encoder.encode_text(run.query)
            job = session.get(Job, job_id)
            job.stage, job.progress = "vector_search", 0.5
            session.commit()
            filters = run.filters
            results = search_tiles(
                session,
                aoi=aoi,
                vector=vector,
                model_version=run.model_version,
                start_time=datetime.fromisoformat(filters["start_time"]) if filters.get("start_time") else None,
                end_time=datetime.fromisoformat(filters["end_time"]) if filters.get("end_time") else None,
                minimum_quality=filters["minimum_quality"],
                limit=filters["limit"],
            )
            run.results, run.status, run.completed_at = jsonable_encoder(results), "completed", datetime.now(timezone.utc)
            job = session.get(Job, job_id)
            job.state, job.stage, job.progress = "completed", "completed", 1.0
            job.updated_at = datetime.now(timezone.utc)
            session.commit()
    except Exception as exc:
        logger.exception("Search failed for job %s", job_id)
        with factory() as session:
            run = session.get(SearchRun, run_id)
            job = session.get(Job, job_id)
            run.status = "failed"
            job.state, job.stage, job.error = "failed", "failed", str(exc)[:2000]
            job.updated_at = datetime.now(timezone.utc)
            session.commit()
