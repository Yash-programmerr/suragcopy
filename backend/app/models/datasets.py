"""Acquisition and training records. JSON documents are replaced, never mutated in place."""
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base
from app.models.domain import new_id


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(String(30), default="planning")
    request: Mapped[dict] = mapped_column(JSON)
    plan: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    manifest: Mapped[dict] = mapped_column(JSON)
    checksum: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("dataset_id", "checksum"),)


class DatasetScene(Base):
    __tablename__ = "dataset_scenes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[str] = mapped_column(String(300))
    scene_id: Mapped[str | None] = mapped_column(ForeignKey("scenes.id"), nullable=True)
    observation_key: Mapped[str] = mapped_column(String(250), index=True)
    state: Mapped[str] = mapped_column(String(30), default="inventoried")
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON)
    __table_args__ = (UniqueConstraint("dataset_id", "asset_id"),)


class Observation(Base):
    __tablename__ = "dataset_observations"
    id: Mapped[str] = mapped_column(ForeignKey("scenes.id"), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(250))
    __table_args__ = (UniqueConstraint("dataset_id", "key"),)


class DownloadUnit(Base):
    __tablename__ = "download_units"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("dataset_scenes.id", ondelete="CASCADE"), index=True)
    state: Mapped[str] = mapped_column(String(30), default="pending")
    details: Mapped[dict] = mapped_column(JSON)


class DatasetPatch(Base):
    __tablename__ = "dataset_patches"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    split: Mapped[str] = mapped_column(String(20))
    details: Mapped[dict] = mapped_column(JSON)


class PatchObservation(Base):
    __tablename__ = "patch_observations"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    patch_id: Mapped[str] = mapped_column(ForeignKey("dataset_patches.id", ondelete="CASCADE"), index=True)
    observation_id: Mapped[str] = mapped_column(ForeignKey("dataset_observations.id"), index=True)
    details: Mapped[dict] = mapped_column(JSON)


class TemporalPair(Base):
    __tablename__ = "temporal_pairs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    patch_id: Mapped[str] = mapped_column(ForeignKey("dataset_patches.id"), index=True)
    before_id: Mapped[str] = mapped_column(ForeignKey("scenes.id"))
    after_id: Mapped[str] = mapped_column(ForeignKey("scenes.id"))
    details: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (UniqueConstraint("patch_id", "before_id", "after_id"),)


class AnnotationDraft(Base):
    __tablename__ = "annotation_drafts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"), index=True)
    pair_id: Mapped[str] = mapped_column(ForeignKey("temporal_pairs.id"))
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    state: Mapped[str] = mapped_column(String(20), default="draft")
    revision: Mapped[int] = mapped_column(Integer, default=0)
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    history: Mapped[list] = mapped_column(JSON, default=list)
    reference_id: Mapped[str | None] = mapped_column(ForeignKey("reference_sets.id"), nullable=True)


class ProjectReviewer(Base):
    __tablename__ = "project_reviewers"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class TrainingRun(Base):
    __tablename__ = "training_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    state: Mapped[str] = mapped_column(String(30), default="queued")
    specification: Mapped[dict] = mapped_column(JSON)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AnalysisBatch(Base):
    __tablename__ = "analysis_batches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"), index=True)
    state: Mapped[str] = mapped_column(String(30), default="queued")
    specification: Mapped[dict] = mapped_column(JSON)
    results: Mapped[dict] = mapped_column(JSON, default=dict)
