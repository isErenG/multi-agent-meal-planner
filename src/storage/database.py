"""Database connection and session management - PostgreSQL only, asynchronous."""

import logging
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import declarative_base

from src.utils.config import get_settings

logger = logging.getLogger(__name__)

# Base class for all models
Base = declarative_base()

# Global engine and session factory
_engine = None
_session_factory = None


def get_database_url() -> str:
    """Get PostgreSQL database URL, ensuring it uses asyncpg driver."""
    settings = get_settings()
    db_url = settings.database_url

    # Ensure PostgreSQL with asyncpg driver
    if db_url.startswith("postgresql+psycopg2://"):
        db_url = db_url.replace("postgresql+psycopg2://", "postgresql+asyncpg://", 1)
    elif db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif db_url.startswith("postgresql://") and "+asyncpg" not in db_url:
        db_url = db_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    
    # Validate it's PostgreSQL
    if not db_url.startswith("postgresql"):
        raise ValueError(
            f"Only PostgreSQL is supported. Got: {db_url.split('://')[0] if '://' in db_url else db_url}. "
            "Set DATABASE_URL to a PostgreSQL connection string like: postgresql+asyncpg://user:pass@host:5432/dbname"
        )

    return db_url


async def init_database():
    """Initialize PostgreSQL database engine and session factory (async)."""
    global _engine, _session_factory

    if _engine is not None:
        return

    db_url = get_database_url()
    logger.info(f"Initializing PostgreSQL connection: {db_url.split('@')[-1] if '@' in db_url else 'local'}")

    _engine = create_async_engine(
        db_url,
        echo=False,  # Set to True for SQL query logging
        pool_pre_ping=True,  # Verify connections before using
        pool_size=10,
        max_overflow=20,
    )

    _session_factory = async_sessionmaker(
        _engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    logger.info("PostgreSQL database engine initialized (async)")


async def close_database():
    """Close database connections (async)."""
    global _engine, _session_factory

    if _engine:
        await _engine.dispose()
        _engine = None
        _session_factory = None
        logger.info("Database connections closed")


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Get database session for dependency injection (async)."""
    if _session_factory is None:
        await init_database()

    async with _session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_session_factory() -> async_sessionmaker:
    """Get the session factory (for use outside of FastAPI dependency injection)."""
    if _session_factory is None:
        await init_database()
    return _session_factory
