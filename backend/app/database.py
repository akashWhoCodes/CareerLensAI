# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Shared SQLAlchemy async engine and session-factory construction."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.models import Base
from app.settings import Settings

__all__ = ["Base", "create_engine", "create_session_factory"]


def create_engine(settings: Settings) -> AsyncEngine:
    """Create the process-wide async engine with SQLAlchemy-managed pooling.

    Args:
        settings: Database connection configuration.

    Returns:
        An engine owned and disposed by the application lifespan.
    """
    return create_async_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        hide_parameters=True,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create a factory that yields independent request-scoped sessions.

    Args:
        engine: Shared process-wide async engine.

    Returns:
        A session factory with explicit commits and stable loaded attributes.
    """
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
