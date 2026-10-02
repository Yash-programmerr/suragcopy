"""
Base repository.

Repositories are the only layer allowed to talk to the database
session directly. This phase only defines the pattern; concrete
repositories (AnalysisRepository, CandidateRepository,
ReviewRepository, ProvenanceRepository, ...) arrive with the
production schema in a later phase.
"""

from typing import Generic, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

ModelType = TypeVar("ModelType")


class BaseRepository(Generic[ModelType]):
    """Generic repository skeleton future repositories will extend."""

    def __init__(self, session: AsyncSession):
        self._session = session
