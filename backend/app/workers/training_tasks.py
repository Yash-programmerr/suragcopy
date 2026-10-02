"""Training and calibration tasks run on the isolated ML worker."""
from datetime import datetime, timezone
from sqlalchemy import select
from app.core.database import get_sync_session_factory
from app.core.storage import storage_root
from app.models import TrainingRun, Job, ModelArtifact, ReferenceSet, User
from app.services.job_control import lease, progress, JobStopped
from app.workers.celery_app import celery_app


@celery_app.task(name="surag.holdout")
def holdout_run(job_id):
    with lease(job_id, "training", factory=get_sync_session_factory()) as acquired:
        if not acquired:
            return
        try:
            from app.api.v1.projects import create_investigation, InvestigationInput
            from app.api.v1.analysis import create_analysis, AnalysisInput
            from app.workers.analysis_tasks import analyze
            from app.models import AnalysisRun, Investigation, Candidate, CandidatePrediction, ReferenceSite
            from app.services.evaluation import CLASSES, _wilson_interval, evaluate_sites
            from geoalchemy2.shape import to_shape
            from pyproj import Transformer
            from shapely.ops import transform
            with get_sync_session_factory()() as session:
                job = session.get(Job, job_id)
                run = session.get(TrainingRun, job.target_id)
                user = session.get(User, job.requested_by)
                request = run.metrics["holdout_request"]
                if request["policy_version"] != run.metrics.get("frozen_policy"):
                    raise ValueError("Frozen policy changed after holdout request")
                counts = {name: {"tp": 0, "fp": 0, "fn": 0} for name in CLASSES}
                reports = []
                coverage_area = 0.0
                for position, rid in enumerate(request["reference_ids"]):
                    progress(job_id, "holdout_inference", position / len(request["reference_ids"]) * .9)
                    reference = session.get(ReferenceSet, rid)
                    if not reference or reference.project_id != run.project_id or reference.split != "holdout" or reference.checksum_sha256 != request["reference_checksums"][rid]:
                        raise ValueError("Untouched holdout reference snapshot changed")
                    from app.services.reference_snapshot import label_checksums
                    if label_checksums(session, [reference])[rid] != request["label_checksums"][rid]:
                        raise ValueError("Untouched holdout labels changed")
                    existing = session.scalars(select(AnalysisRun).join(Investigation).where(Investigation.aoi_id == reference.aoi_id, AnalysisRun.before_scene_id == reference.before_scene_id, AnalysisRun.after_scene_id == reference.after_scene_id)).all()
                    analysis = next((row for row in existing if row.parameters.get("policy_version") == request["policy_version"] and row.status == "completed"), None)
                    if analysis is None:
                        investigation = create_investigation(run.project_id, InvestigationInput(name=f"Holdout {rid[:8]}", aoi_id=reference.aoi_id), user, session)
                        created = create_analysis(AnalysisInput(investigation_id=investigation["id"], before_scene_id=reference.before_scene_id, after_scene_id=reference.after_scene_id, policy_version=request["policy_version"]), user, session)
                        analyze.run(created["job_id"])
                        session.expire_all()
                        analysis = session.get(AnalysisRun, created["analysis_id"])
                        if analysis.status != "completed":
                            raise RuntimeError("Holdout inference has not completed; retry with the original request")
                    projection = Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True).transform
                    candidates = session.execute(select(CandidatePrediction, Candidate).join(Candidate, CandidatePrediction.candidate_id == Candidate.id).where(Candidate.run_id == analysis.id, CandidatePrediction.policy_version == request["policy_version"])).all()
                    predictions = [{"geometry": transform(projection, to_shape(c.geometry)), "predicted_type": p.predicted_type, "decision_bucket": p.decision_bucket} for p, c in candidates]
                    sites = session.scalars(select(ReferenceSite).where(ReferenceSite.reference_set_id == rid)).all()
                    truth = [{"site_id": site.site_id, "geometry": transform(projection, to_shape(site.geometry)), "change_type": site.change_type} for site in sites]
                    report = evaluate_sites(predictions, truth, transform(projection, to_shape(reference.coverage)))
                    reports.append({"reference_id": rid, "reference_checksum": reference.checksum_sha256, "analysis_id": analysis.id, "report": report})
                    coverage_area += report["evaluated_coverage_km2"]
                    for name in CLASSES:
                        for metric in ("tp", "fp", "fn"):
                            counts[name][metric] += report["classes"][name][metric]
                summary = {}
                for name, values in counts.items():
                    predicted, truth = values["tp"] + values["fp"], values["tp"] + values["fn"]
                    interval = _wilson_interval(values["tp"], predicted)
                    precision = values["tp"] / predicted if predicted else None
                    summary[name] = values | {"predicted_sites": predicted, "reference_sites": truth, "precision": precision, "recall": values["tp"] / truth if truth else None,
                                              "precision_wilson_lower_95": interval[0] if interval else None, "precision_wilson_upper_95": interval[1] if interval else None,
                                              "passed": predicted >= 50 and precision is not None and precision >= .9}
                result = {"policy_version": request["policy_version"], "references": reports, "classes": summary, "coverage_km2": coverage_area,
                          "false_alarms_per_km2": sum(v["fp"] for v in counts.values()) / coverage_area if coverage_area else None,
                          "release_gate_passed": all(row["passed"] for row in summary.values()), "scientific_status": "holdout_evaluated_experimental"}
                run.metrics = run.metrics | {"holdout_report": result}
                job.state, job.stage, job.progress = "completed", "holdout_evaluated", 1
                session.commit()
        except Exception as exc:
            with get_sync_session_factory()() as session:
                job = session.get(Job, job_id)
                job.state, job.error = "failed", str(exc)[:1500]
                session.commit()


@celery_app.task(name="surag.train")
def train_run(job_id):
    with lease(job_id, "training", factory=get_sync_session_factory()) as acquired:
        if not acquired: return
        with get_sync_session_factory()() as session:
            run = session.get(TrainingRun, session.get(Job, job_id).target_id)
            run.state = "running"
            run_id, spec = run.id, run.specification
            session.commit()
        try:
            from app.services.training import train
            version = f"city-{run_id}"
            def report(stage, fraction, metrics):
                progress(job_id, stage, fraction)
                with get_sync_session_factory()() as session:
                    row = session.get(TrainingRun, run_id)
                    row.metrics = row.metrics | {"progress": metrics}
                    session.commit()
            with get_sync_session_factory()() as session:
                artifact = session.get(ModelArtifact, f"{version}-change_detector")
                metadata = artifact.metadata_json if artifact else None
            if metadata is None:
                metadata = train(version, spec["epochs"], spec["device"], spec["seed"], project_id=spec["project_id"], reference_ids=spec["reference_ids"], frozen_checksums=spec["reference_checksums"], frozen_labels=spec["label_checksums"], frozen_datasets=spec["dataset_checksums"], checkpoint_path=storage_root() / "training" / run_id / "checkpoint.pt", progress=report)
            with get_sync_session_factory()() as session:
                run, job = session.get(TrainingRun, run_id), session.get(Job, job_id)
                run.state = "completed"
                run.metrics = run.metrics | {"model": metadata, "provisional_policy": f"{version}-provisional", "evaluation_pending": True}
                job.state, job.stage, job.progress = "completed", "model_registered", 1
                session.commit()
        except JobStopped:
            return
        except Exception as exc:
            with get_sync_session_factory()() as session:
                run, job = session.get(TrainingRun, run_id), session.get(Job, job_id)
                run.state, job.state, job.error = "failed", "failed", str(exc)[:1500]
                session.commit()


@celery_app.task(name="surag.calibrate")
def calibrate_run(job_id):
    with lease(job_id, "training", factory=get_sync_session_factory()) as acquired:
        if not acquired: return
        try:
            from app.api.v1.projects import create_investigation, InvestigationInput
            from app.api.v1.analysis import create_analysis, AnalysisInput
            from app.workers.analysis_tasks import analyze
            from scripts.calibrate_policy import calibrate
            from app.models import AnalysisRun, Investigation
            with get_sync_session_factory()() as session:
                job = session.get(Job, job_id)
                run = session.get(TrainingRun, job.target_id)
                user = session.get(User, job.requested_by)
                request = run.metrics["calibration_request"]
                policy = run.metrics["provisional_policy"]
                for pos, rid in enumerate(request["reference_ids"]):
                    progress(job_id, "calibration_inference", pos / len(request["reference_ids"]) * .8)
                    reference = session.get(ReferenceSet, rid)
                    if reference.project_id != run.project_id or reference.split != "calibration" or reference.checksum_sha256 != request["reference_checksums"][rid]:
                        raise ValueError("Calibration reference snapshot changed")
                    from app.services.reference_snapshot import label_checksums
                    if label_checksums(session, [reference])[rid] != request["label_checksums"][rid]:
                        raise ValueError("Calibration labels changed after the request")
                    existing = session.scalars(select(AnalysisRun).join(Investigation).where(Investigation.aoi_id == reference.aoi_id, AnalysisRun.status == "completed", AnalysisRun.before_scene_id == reference.before_scene_id, AnalysisRun.after_scene_id == reference.after_scene_id)).all()
                    if any(r.parameters.get("policy_version") == policy for r in existing): continue
                    inv = create_investigation(run.project_id, InvestigationInput(name=f"Calibration {rid[:8]}", aoi_id=reference.aoi_id), user, session)
                    created = create_analysis(AnalysisInput(investigation_id=inv["id"], before_scene_id=reference.before_scene_id, after_scene_id=reference.after_scene_id, policy_version=policy), user, session)
                    analyze.run(created["job_id"])
                version = f"city-{run.id}-cal-{job.id[:8]}"
                result = calibrate(policy, version, project_id=run.project_id, reference_ids=request["reference_ids"])
                run.metrics = run.metrics | {"calibration": result, "frozen_policy": version}
                job.state, job.stage, job.progress = "completed", "policy_frozen", 1
                session.commit()
        except Exception as exc:
            with get_sync_session_factory()() as session:
                job = session.get(Job, job_id)
                job.state, job.error = "failed", str(exc)[:1500]
                session.commit()
