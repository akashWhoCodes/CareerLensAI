# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Tests for source lifecycle rules without making HTTP requests."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.auth import Principal
from app.errors import SourceConflictError, SourceNotFoundError
from app.models import Base, DocumentVersion, Source, Workspace
from app.pdf_validation import PdfInspection
from app.services.sources import create_source_version, get_source_for_owner

ALICE = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
BOB = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")


@pytest.fixture
async def service_session(tmp_path: Path) -> AsyncIterator[AsyncSession]:
    """Provide an isolated SQLite session for source service tests."""
    database_path = tmp_path / "source-service.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{database_path}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as session:
            yield session
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_service_lookup_hides_a_foreign_owners_source(
    service_session: AsyncSession,
) -> None:
    """The service returns not-found when another owner requests a source version."""
    workspace = Workspace(owner_user_id=BOB)
    service_session.add(workspace)
    await service_session.flush()
    source = Source(
        workspace_id=workspace.id,
        kind="resume",
        display_name="resume.pdf",
    )
    service_session.add(source)
    await service_session.flush()
    version = DocumentVersion(
        source_id=source.id,
        version=1,
        filename="resume.pdf",
        status="ready",
        object_key=f"{workspace.id}/{source.id}/version.pdf",
        sha256="0" * 64,
        byte_size=1,
        page_count=1,
        is_active=True,
    )
    service_session.add(version)
    await service_session.commit()

    with pytest.raises(SourceNotFoundError):
        await get_source_for_owner(
            service_session, version.id, Principal(user_id=ALICE)
        )


@pytest.mark.asyncio
async def test_service_requires_confirmation_before_replacing_active_resume(
    service_session: AsyncSession,
) -> None:
    """Keep the active resume in place until replacement is explicitly confirmed."""
    workspace = Workspace(owner_user_id=ALICE)
    service_session.add(workspace)
    await service_session.flush()
    source = Source(
        workspace_id=workspace.id,
        kind="resume",
        display_name="active.pdf",
    )
    service_session.add(source)
    await service_session.flush()
    active_version = DocumentVersion(
        source_id=source.id,
        version=1,
        filename="active.pdf",
        status="ready",
        object_key=f"{workspace.id}/{source.id}/active.pdf",
        sha256="0" * 64,
        byte_size=1,
        page_count=1,
        is_active=True,
    )
    service_session.add(active_version)
    await service_session.commit()

    with pytest.raises(SourceConflictError) as error:
        await create_source_version(
            service_session,
            Principal(user_id=ALICE),
            kind="resume",
            filename="replacement.pdf",
            inspection=PdfInspection(page_count=1, sha256="1" * 64, byte_size=1),
            replace_active_resume=False,
        )

    assert error.value.code == "resume_replacement_required"
