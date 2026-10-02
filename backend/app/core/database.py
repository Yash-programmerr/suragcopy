"""
Database connection architecture.

This phase only establishes *how* the app will talk to PostgreSQL
(async SQLAlchemy engine + session factory). It intentionally does not
define the production schema — models/ currently holds only a Base
declarative class for future ORM models to inherit from.

Future phases will layer on:
- PostGIS (geometry columns, spatial indexes) for AOI storage
- pgvector (embedding columns) for AI similarity search
- Alembic migrations for schema evolution
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Shared declarative base for all future ORM models."""


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_sync_engine = None
_sync_session_factory: sessionmaker[Session] | None = None


def get_engine() -> AsyncEngine:
    """Lazily create (and cache) the async SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(settings.database_url, echo=settings.debug, future=True)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Lazily create (and cache) the async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(), expire_on_commit=False, class_=AsyncSession
        )
    return _session_factory


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding a database session.

    Not wired into any endpoint yet in this phase — provided so later
    phases can `Depends(get_db_session)` without touching this file.
    """
    session_factory = get_session_factory()
    async with session_factory() as session:
        yield session


def get_sync_session_factory() -> sessionmaker[Session]:
    """Shared session factory for request repositories and CLI operations."""
    global _sync_engine, _sync_session_factory
    if _sync_session_factory is None:
        _sync_engine = create_engine(get_settings().database_sync_url, pool_pre_ping=True)
        _sync_session_factory = sessionmaker(_sync_engine, expire_on_commit=False)
    return _sync_session_factory


def get_sync_db_session():
    with get_sync_session_factory()() as session:
        yield session
